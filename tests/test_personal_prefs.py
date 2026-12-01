"""个人设置: what a person chooses for their own pages is kept on their
account, so it follows them to every browser and never reaches anyone else.
For now that is 外观: a theme and palette of their own, or following the team."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from server import Store, Problem, THEMES


class PersonalPrefsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'prefs.sqlite3'
        self.store = Store(self.path, seed=False)
        for name in ('superadmin', 'test001', 'test002'):
            self.store.create_user(name, 'password-long', name == 'superadmin')
        self.admin, self.one, self.two = (self.store.user(n) for n in ('superadmin', 'test001', 'test002'))

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_an_account_that_never_chose_has_no_appearance_of_its_own(self):
        self.assertEqual(self.store.snapshot(self.one)['prefs'], {})
        self.assertEqual(self.store.snapshot(self.admin)['prefs'], {})

    def test_anyone_chooses_their_own_look_and_only_they_receive_it(self):
        result = self.store.action(self.one, 'profile.prefs', {'appearance': {'theme': 'tempo', 'palette': 'amber'}})
        self.assertEqual(result, {'appearance': {'theme': 'tempo', 'palette': 'amber'}})
        self.assertEqual(self.store.snapshot(self.one)['prefs'], {'appearance': {'theme': 'tempo', 'palette': 'amber'}})
        self.assertEqual(self.store.snapshot(self.two)['prefs'], {}, 'another account is not affected')
        self.assertEqual(self.store.snapshot(self.admin)['prefs'], {})
        self.assertEqual(self.store.appearance(), {'theme': 'anthropic', 'palette': 'default'}, 'nor is the team default')
        # What others can read about an account does not carry its preferences.
        for viewer in (self.two, self.admin):
            listed = next(u for u in self.store.snapshot(viewer)['users'] if u['id'] == 'test001')
            self.assertNotIn('prefs', listed)
        # Admins choose for themselves the same way, apart from the team default.
        self.store.action(self.admin, 'profile.prefs', {'appearance': {'theme': 'anthropic', 'palette': 'dusk'}})
        self.assertEqual(self.store.snapshot(self.admin)['prefs'], {'appearance': {'theme': 'anthropic', 'palette': 'dusk'}})
        self.assertEqual(self.store.snapshot(self.one)['prefs'], {'appearance': {'theme': 'tempo', 'palette': 'amber'}})

    def test_following_the_team_is_a_choice_that_is_kept(self):
        self.store.action(self.one, 'profile.prefs', {'appearance': {'theme': 'tempo', 'palette': 'paper'}})
        self.assertEqual(self.store.action(self.one, 'profile.prefs', {'appearance': None}), {'appearance': None})
        self.assertEqual(self.store.snapshot(self.one)['prefs'], {'appearance': None})

    def test_only_known_themes_and_their_own_palettes_are_accepted(self):
        self.store.action(self.one, 'profile.prefs', {'appearance': {'theme': 'tempo', 'palette': 'phosphor'}})
        for data in ({}, {'theme': 'tempo', 'palette': 'paper'}, {'appearance': 'tempo'}, {'appearance': {}},
                     {'appearance': {'theme': 'neon', 'palette': 'default'}},
                     {'appearance': {'theme': 'anthropic', 'palette': 'phosphor'}},
                     {'appearance': {'theme': ['tempo'], 'palette': 'paper'}}, {'appearance': {'theme': 'tempo'}}):
            with self.assertRaises(Problem, msg=data) as caught:
                self.store.action(self.one, 'profile.prefs', data)
            self.assertEqual(caught.exception.status, 400)
        self.assertEqual(self.store.snapshot(self.one)['prefs'], {'appearance': {'theme': 'tempo', 'palette': 'phosphor'}})
        for theme, palettes in THEMES.items():
            for palette in palettes:
                self.assertEqual(self.store.action(self.one, 'profile.prefs', {'appearance': {'theme': theme, 'palette': palette}}),
                                 {'appearance': {'theme': theme, 'palette': palette}})

    def test_a_stored_value_the_page_no_longer_knows_follows_the_team(self):
        for stored in ('{"appearance": {"theme": "tempo", "palette": "retired"}}', '{"appearance": "tempo"}'):
            self.store.db.execute('UPDATE users SET prefs=? WHERE id=?', (stored, 'test001'))
            self.assertEqual(self.store.prefs('test001'), {'appearance': None})
        for stored in ('{nope', '[]', '', None):
            self.store.db.execute('UPDATE users SET prefs=? WHERE id=?', (stored, 'test001'))
            self.assertEqual(self.store.prefs('test001'), {})

    def test_the_choice_survives_a_restart_and_an_older_database_gains_the_column(self):
        self.store.action(self.one, 'profile.prefs', {'appearance': {'theme': 'anthropic', 'palette': 'plum'}})
        self.store.close()
        # A database from before 个人设置 has no such column: opening it adds one, and nobody has chosen yet.
        db = sqlite3.connect(self.path)
        db.execute('ALTER TABLE users DROP COLUMN prefs')
        db.commit()
        db.close()
        self.store = Store(self.path, seed=False)
        self.assertEqual(self.store.snapshot(self.store.user('test001'))['prefs'], {})
        self.store.action(self.store.user('test001'), 'profile.prefs', {'appearance': {'theme': 'anthropic', 'palette': 'plum'}})
        self.store.close()
        self.store = Store(self.path, seed=False)
        self.assertEqual(self.store.snapshot(self.store.user('test001'))['prefs'], {'appearance': {'theme': 'anthropic', 'palette': 'plum'}})


if __name__ == '__main__':
    unittest.main()
