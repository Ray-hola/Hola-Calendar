"""Editing a fixed-task rule: everything set when publishing can be changed
afterwards, and what the rule already put on the calendar follows the edit as
long as nobody has touched it.  Pausing takes the untouched occurrences off
from tomorrow; resuming puts them back."""
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

from server import Store, Problem, now


class RepeatEditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / 'repeat-edit.sqlite3', seed=False)
        for uid in ('superadmin', 'test001', 'test002', 'test003'):
            self.store.create_user(uid, 'password-long', uid == 'superadmin')
        self.admin = self.store.user('superadmin')
        self.today = now().date()
        self.day = lambda n: (self.today + timedelta(days=n)).isoformat()
        self.rule = self.store.action(self.admin, 'repeat.create', {
            'name': '晨会', 'assignees': ['test001', 'test002'], 'start': self.day(0), 'end': self.day(6),
            'frequency': 'daily', 'time': '09:30', 'duration': 15})

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def occurrences(self, user=None, rule=None):
        rid = (rule or self.rule)['id']
        return sorted((t for t in self.store.all('tasks') if t.get('repeatId') == rid and (user is None or t['assignee'] == user)),
                      key=lambda t: (t['date'], t['assignee']))

    def notices(self, user):
        return [n['body'] for n in self.store.all('notifications') if n['to'] == user and n['title'] == '固定安排调整']

    def test_editing_cannot_add_an_admin_to_a_rule_outside_a_project(self):
        with self.assertRaises(Problem) as caught:
            self.store.action(self.admin, 'repeat.update', {'id': self.rule['id'], 'assignees': ['test001', 'superadmin']})
        self.assertIn('管理员账号不执行任务', caught.exception.message)
        self.assertEqual(self.store.get('repeats', self.rule['id'])['assignees'], ['test001', 'test002'])

    def test_name_time_length_and_priority_reach_the_untouched_occurrences(self):
        self.assertEqual(len(self.occurrences('test001')), 7)
        self.store.action(self.admin, 'repeat.update', {
            'id': self.rule['id'], 'name': '站会', 'desc': '带上昨天的进展', 'time': '10:15', 'duration': 45, 'priority': 'P0'})
        stored = self.store.get('repeats', self.rule['id'])
        self.assertEqual((stored['name'], stored['desc'], stored['time'], stored['duration'], stored['priority']),
                         ('站会', '带上昨天的进展', '10:15', 45, 'P0'))
        for task in self.occurrences():
            self.assertEqual((task['name'], task['desc'], task['time'], task['duration'], task['priority']),
                             ('站会', '带上昨天的进展', '10:15', 45, 'P0'), task['id'])
        self.assertEqual(len(self.occurrences('test001')), 7, 'nothing is added or lost')
        self.assertTrue(any('尚未开始的部分按新的安排执行' in body for body in self.notices('test001')))

    def test_what_someone_started_finished_or_deferred_stays_as_it_was(self):
        mine = self.occurrences('test001')
        member = self.store.user('test001')
        self.store.action(member, 'task.start', {'id': mine[0]['id']})
        self.store.action(member, 'task.complete', {'id': mine[1]['id'], 'summary': '开完了', 'actual': 10, 'feeling': '顺利'})
        self.store.action(self.admin, 'repeat.update', {'id': self.rule['id'], 'name': '站会', 'time': '11:00',
                                                        'frequency': 'dates', 'dates': [self.day(5)]})
        after = {t['id']: t for t in self.occurrences('test001')}
        self.assertEqual((after[mine[0]['id']]['name'], after[mine[0]['id']]['time'], after[mine[0]['id']]['status']), ('晨会', '09:30', 'doing'))
        self.assertEqual((after[mine[1]['id']]['name'], after[mine[1]['id']]['status']), ('晨会', 'done'))
        # Untouched ones the new rule does not cover are gone; the one it covers took the new name and time.
        left = [t for t in after.values() if t['status'] == 'todo']
        self.assertEqual([(t['date'], t['name'], t['time']) for t in left], [(self.day(5), '站会', '11:00')])

    def test_who_receives_it_can_be_changed(self):
        self.store.action(self.admin, 'repeat.update', {'id': self.rule['id'], 'assignees': ['test002', 'test003', 'test003']})
        self.assertEqual(self.store.get('repeats', self.rule['id'])['assignees'], ['test002', 'test003'])
        # Today's occurrence stays with whoever had it; from tomorrow the calendar is the new list's.
        self.assertEqual([t['date'] for t in self.occurrences('test001')], [self.day(0)])
        self.assertEqual(len(self.occurrences('test002')), 7)
        self.assertEqual(len(self.occurrences('test003')), 7)
        self.assertTrue(any('不再安排给你' in body for body in self.notices('test001')))
        self.assertFalse(any('不再安排给你' in body for body in self.notices('test002')))
        for people in ([], 'test001', ['nobody-here']):
            with self.assertRaises(Problem, msg=people):
                self.store.action(self.admin, 'repeat.update', {'id': self.rule['id'], 'assignees': people})
        self.assertEqual(self.store.get('repeats', self.rule['id'])['assignees'], ['test002', 'test003'])

    def test_a_narrower_cycle_takes_the_uncovered_days_off_from_tomorrow(self):
        keep = {self.day(2), self.day(4)}
        self.store.action(self.admin, 'repeat.update', {'id': self.rule['id'], 'frequency': 'dates', 'dates': sorted(keep)})
        self.assertEqual({t['date'] for t in self.occurrences('test001')}, keep | {self.day(0)}, 'today is left alone')
        # Widening it again brings the days back.
        self.store.action(self.admin, 'repeat.update', {'id': self.rule['id'], 'frequency': 'daily'})
        self.assertEqual(len(self.occurrences('test001')), 7)

    def test_skipped_days_are_part_of_the_edit(self):
        self.store.action(self.admin, 'repeat.update', {'id': self.rule['id'], 'skipDates': [self.day(3)]})
        self.assertEqual(self.store.get('repeats', self.rule['id'])['skipDates'], [self.day(3)])
        self.assertNotIn(self.day(3), {t['date'] for t in self.occurrences('test001') if t['status'] == 'todo'})
        self.store.action(self.admin, 'repeat.update', {'id': self.rule['id'], 'skipDates': []})
        self.assertIn(self.day(3), {t['date'] for t in self.occurrences('test001') if t['status'] == 'todo'})

    def test_pausing_clears_the_calendar_from_tomorrow_and_resuming_restores_it(self):
        member = self.store.user('test001')
        started = self.occurrences('test001')[2]
        self.store.action(member, 'task.start', {'id': started['id']})
        result = self.store.action(self.admin, 'repeat.toggle', {'id': self.rule['id'], 'active': False})
        self.assertIs(result['active'], False)
        left = self.occurrences('test001')
        self.assertEqual({(t['date'], t['status']) for t in left}, {(self.day(0), 'todo'), (started['date'], 'doing')})
        self.store.action(self.admin, 'repeat.toggle', {'id': self.rule['id'], 'active': True})
        self.assertEqual(len(self.occurrences('test001')), 7)
        self.assertEqual(next(t for t in self.occurrences('test001') if t['id'] == started['id'])['status'], 'doing')
        # The same through the edit form's action.
        self.store.action(self.admin, 'repeat.update', {'id': self.rule['id'], 'active': False})
        self.assertEqual(len(self.occurrences('test002')), 1)

    def test_an_edit_that_changes_nothing_tells_nobody(self):
        before = len(self.notices('test001'))
        current = self.store.get('repeats', self.rule['id'])
        self.store.action(self.admin, 'repeat.update', {
            'id': self.rule['id'], 'name': current['name'], 'time': current['time'], 'duration': current['duration'],
            'assignees': list(current['assignees']), 'frequency': current['frequency']})
        self.assertEqual(len(self.notices('test001')), before)
        self.assertEqual(len(self.occurrences('test001')), 7)

    def test_only_admins_edit_rules_and_bad_values_change_nothing(self):
        with self.assertRaises(Problem) as caught:
            self.store.action(self.store.user('test001'), 'repeat.update', {'id': self.rule['id'], 'name': '我改的'})
        self.assertEqual(caught.exception.status, 403)
        for data in ({'duration': 0}, {'time': '25:00'}, {'priority': 'P9'}, {'frequency': 'yearly'}, {'name': '  '},
                     {'end': self.day(-3)}, {'skipDates': ['tomorrow']}):
            with self.assertRaises(Problem, msg=data):
                self.store.action(self.admin, 'repeat.update', {'id': self.rule['id'], **data})
        stored = self.store.get('repeats', self.rule['id'])
        self.assertEqual((stored['name'], stored['time'], stored['duration'], stored['frequency']), ('晨会', '09:30', 15, 'daily'))
        self.assertTrue(all(t['name'] == '晨会' for t in self.occurrences()))


if __name__ == '__main__':
    unittest.main()
