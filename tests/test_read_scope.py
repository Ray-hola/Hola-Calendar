"""The workbench and the assistant's SQL tables read through the same rules.

`_snapshot` feeds the pages and `workspace_rows` feeds the assistant. Each one
shapes a visible record its own way, but which records are visible is decided
once, in Store's visible_* selectors. This file holds one fixture with every
kind of relation to a project and checks, account by account, that the two
sides list the same records.
"""
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

from server import Store, now

STAMP = '2026-11-01T09:00:00+08:00'
# The workbench key and the SQL table that must list the same records.
PAIRS = (('projects', 'projects'), ('tasks', 'task_history'), ('logs', 'logs'), ('reports', 'reports'),
         ('diaries', 'diaries'), ('repeats', 'repeats'), ('files', 'files'), ('folders', 'folders'),
         ('requests', 'requests'), ('taskRequests', 'task_requests'), ('editRequests', 'edit_requests'),
         ('achievements', 'achievements'), ('notifications', 'notifications'))


class ReadScopeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        s = self.store = Store(Path(self.tmp.name) / 'scope.sqlite3', seed=False)
        for name, role in (('superadmin', 'superadmin'), ('boss2', 'admin'), ('owner', 'member'), ('mate', 'member'),
                           ('outsider', 'member'), ('founder', 'member')):
            s.create_user(name, 'test-password-long', role=role)
        day = lambda k: (now().date() + timedelta(days=k)).isoformat()
        for fid in ('f-live', 'f-meet', 'f-files', 'f-empty'):
            s.put('folders', {'id': fid, 'name': fid, 'order': 0, 'createdAt': STAMP})

        def project(pid, status, owner='owner', members=None, folder=None, creator='founder'):
            s.put('projects', {'id': pid, 'name': pid, 'desc': '', 'owner': owner, 'creator': creator, 'status': status,
                               'members': members or {owner: 'accepted', 'mate': 'accepted'}, 'start': day(-30),
                               'cycle': 'infinite', 'priority': 'P1', 'folderId': folder, 'createdAt': STAMP})
        project('live', 'active', folder='f-live')
        project('live-mate', 'active', owner='mate', members={'mate': 'accepted', 'owner': 'accepted'})
        project('done-files', 'done', folder='f-files')
        project('done-meet', 'done', folder='f-meet')
        project('done-rule', 'done', members={'owner': 'accepted'})
        project('pending-app', 'pending', owner='mate', members={'mate': 'accepted'}, creator='mate')

        def task(tid, assignee, pid=None, creator=None, status='todo', date=None, **extra):
            s.put('tasks', {'id': tid, 'name': tid, 'desc': '', 'assignee': assignee, 'creator': creator or assignee,
                            'projectId': pid, 'status': status, 'date': date or day(3), 'time': '09:00', 'duration': 30,
                            'type': '通用', 'priority': 'P1', 'createdAt': STAMP, **extra})
        task('t-live-owner', 'owner', 'live')
        task('t-live-mate', 'mate', 'live', creator='owner')
        task('t-mate-live', 'owner', 'live-mate', creator='mate')
        task('t-done', 'mate', 'done-files', creator='owner', status='done', date=day(-20), completedAt=STAMP)
        task('t-own', 'mate')
        task('t-handed', 'mate', creator='outsider')
        task('t-outsider', 'outsider')
        task('t-root', 'mate', 'live', creator='owner', status='deferred', date=day(-1))
        task('t-leaf', 'mate', 'live', creator='owner', originId='t-root', date=day(2))
        for i, (tid, actor, kind) in enumerate((('t-done', 'mate', 'complete'), ('t-root', 'mate', 'defer'), ('t-own', 'mate', 'start'),
                                                ('t-outsider', 'outsider', 'start'), ('t-gone', 'mate', 'complete'))):
            s.put('logs', {'id': f'log-{i}', 'taskId': tid, 'actor': actor, 'kind': kind, 'createdAt': STAMP, 'date': day(-2)})
        for rid, author, pid in (('rep-mate-live', 'mate', 'live'), ('rep-owner-mate', 'owner', 'live-mate'),
                                 ('rep-mate-done', 'mate', 'done-files'), ('rep-outsider', 'outsider', None)):
            s.put('reports', {'id': rid, 'kind': 'collaborator', 'author': author, 'projectId': pid, 'date': day(-1),
                              'content': {'done': 'x'}, 'confirmed': True, 'createdAt': STAMP})
        for who in ('mate', 'owner', 'outsider'):
            s.put('diaries', {'id': 'diary-' + who, 'author': who, 'date': day(-1), 'content': {'note': who}, 'createdAt': STAMP})
        for rid, pid, people in (('r-live', 'live', ['mate']), ('r-done', 'done-rule', ['mate']), ('r-free', None, ['outsider']),
                                 ('r-mate-live', 'live-mate', ['owner'])):
            s.put('repeats', {'id': rid, 'name': rid, 'desc': '', 'assignees': people, 'projectId': pid, 'active': False,
                              'start': day(0), 'time': '09:00', 'duration': 30, 'priority': 'P1', 'frequency': 'daily',
                              'every': 1, 'weekdays': [], 'createdAt': STAMP})
        for fid, pid in (('file-live', 'live'), ('file-done', 'done-files'), ('file-mate', 'live-mate'), ('file-pending', 'pending-app')):
            s.put('files', {'id': fid, 'projectId': pid, 'name': fid + '.txt', 'size': 3, 'uploader': 'mate', 'createdAt': STAMP})
        for mid, pid in (('meet-live', 'live'), ('meet-done', 'done-meet')):
            s.put('meetings', {'id': mid, 'projectId': pid, 'title': mid, 'rawTranscript': 'raw', 'minutes': '',
                               'status': 'ended', 'createdBy': 'owner', 'createdAt': STAMP, 'updatedAt': STAMP})
        for who in ('mate', 'outsider'):
            s.put('requests', {'id': 'invite-' + who, 'to': who, 'projectId': 'live', 'status': 'pending', 'createdAt': STAMP})
        for rid, requester, pid in (('tr-live', 'mate', 'live'), ('tr-mate-live', 'owner', 'live-mate'),
                                    ('tr-done', 'mate', 'done-files'), ('tr-free', 'outsider', None)):
            s.put('task_requests', {'id': rid, 'requester': requester, 'approver': 'owner', 'projectId': pid,
                                    'status': 'pending', 'draft': {'name': rid}, 'createdAt': STAMP})
        for rid, requester, approver in (('er-owner', 'mate', 'owner'), ('er-admins', 'owner', 'superadmin'), ('er-other', 'outsider', 'mate')):
            s.put('edit_requests', {'id': rid, 'taskId': 't-live-mate', 'requester': requester, 'approver': approver,
                                    'changes': {}, 'reason': 'r', 'status': 'pending', 'createdAt': STAMP})
        for i, who in enumerate(('mate', 'owner', 'outsider', 'superadmin')):
            s.put('notifications', {'id': f'n-{i}', 'to': who, 'title': '提醒', 'body': 'b', 'kind': 'task', 'read': False, 'createdAt': STAMP})
        s.db.commit()

    def tearDown(self):
        self.store.close(); self.tmp.cleanup()

    def both(self, account):
        user = self.store.user(account)
        snap = self.store.snapshot(user)
        ids = lambda rows: sorted(r['id'] for r in rows)
        return ({key: ids(snap[key]) for key, _ in PAIRS} | {'fileArchives': ids(snap['fileArchives'])},
                {table: ids(self.store.workspace_rows(user, table)) for _, table in PAIRS + (('', 'file_projects'),)})

    def test_every_account_reads_the_same_records_on_both_sides(self):
        for account in ('superadmin', 'boss2', 'owner', 'mate', 'outsider', 'founder'):
            page, sql = self.both(account)
            for key, table in PAIRS:
                with self.subTest(account=account, records=key):
                    self.assertEqual(page[key], sql[table])
            with self.subTest(account=account, records='archives'):
                self.assertEqual(page['fileArchives'], sorted(set(sql['file_projects']) - set(page['projects'])),
                                 '归档索引 = 有文件或会议、仍可读、但已不在进行中的项目')

    def test_the_fixture_really_separates_the_accounts(self):
        """Guards the test above against passing because everyone sees nothing."""
        page = {account: self.both(account)[0] for account in ('superadmin', 'owner', 'mate', 'outsider', 'founder')}
        self.assertEqual(page['owner']['projects'], ['live', 'live-mate'])
        self.assertEqual(page['mate']['projects'], ['live', 'live-mate', 'pending-app'])
        self.assertEqual(page['owner']['fileArchives'], ['done-files', 'done-meet'], '只有会议的已结项项目也在归档里')
        self.assertEqual(page['owner']['folders'], ['f-files', 'f-live', 'f-meet'])
        self.assertEqual(page['owner']['repeats'], ['r-live', 'r-mate-live'], '已结项项目的固定规则不再随 Owner 身份可见')
        self.assertEqual(page['mate']['repeats'], ['r-done', 'r-live', 'r-mate-live'], '执行人始终看得到自己的规则')
        self.assertEqual(page['owner']['reports'], ['rep-mate-done', 'rep-mate-live', 'rep-owner-mate'])
        self.assertEqual(page['owner']['taskRequests'], ['tr-live', 'tr-mate-live'])
        self.assertEqual(page['outsider']['projects'] + page['outsider']['files'] + page['outsider']['fileArchives'], [])
        self.assertEqual(page['outsider']['tasks'], ['t-handed', 't-outsider'])
        self.assertEqual(page['founder']['projects'] + page['founder']['tasks'] + page['founder']['folders'], [], '创建过项目不是读取依据')
        self.assertEqual(len(page['superadmin']['tasks']), 8, '已结项项目的任务对谁都不在工作台里')


if __name__ == '__main__':
    unittest.main()
