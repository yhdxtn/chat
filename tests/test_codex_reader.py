"""只使用虚构会话和临时配置，验证 Codex 本机只读接口。"""
import hashlib
import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path, PurePath
from types import SimpleNamespace
from unittest.mock import Mock, patch

from local_ai import codex_reader as reader
from wx4 import WECHAT_TIME_ZONE


def scope(account):
    path = os.path.normcase(os.path.abspath(account))
    return hashlib.sha256(('account\0' + path).encode('utf-8')).hexdigest()


class CodexReaderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, {'LOCALAPPDATA': tmp.name})
        env.start()
        self.addCleanup(env.stop)
        self.root = Path(tmp.name) / 'Moect'
        self.root.mkdir()
        self.account = str(self.root / '账号甲')
        self.other = str(self.root / '账号乙')
        self.library = {'account_dir': self.account, 'root': tmp.name,
                        'imported_at': '2026-12-28 11:00'}
        self.config = {'library': self.library, 'ai_groups': {scope(self.account): [
            {'name': '项目', 'enabled': True, 'sessions': ['work@chatroom']},
            {'name': '停用', 'enabled': False, 'sessions': ['private']},
        ]}}
        self.write('config.json', self.config)
        mocked = patch('local_ai.codex_reader.Archive')
        self.archive = mocked.start().return_value
        self.addCleanup(mocked.stop)
        self.archive.sessions.return_value = [
            {'username': 'work@chatroom', 'display': '测试合作群', 'summary': '隐藏摘要'},
            {'username': 'private', 'display': '测试同事'},
            {'username': 'other', 'display': '读书群'},
        ]
        self.archive.has_session.side_effect = lambda sid: sid in {'work@chatroom', 'private', 'other'}
        self.archive.page.return_value = {'messages': [], 'more': False, 'cursor': None}

    def write(self, name, data):
        (self.root / name).write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')

    def set_access(self, enabled):
        self.write('codex-access.json', {scope(self.account): {'all_sessions': enabled}})

    def test_default_scope_and_immediate_revocation(self):
        selected = [{'session_id': 'work@chatroom', 'name': '测试合作群'}]
        self.assertEqual(reader.list_selected_work_chats(), selected)
        with self.assertRaises(ValueError):
            reader.search_work_messages('private')
        self.archive.page.assert_not_called()
        self.set_access(True)
        self.assertEqual(reader.search_work_messages('private')['messages'], [])
        self.set_access(False)
        self.assertEqual(reader.list_selected_work_chats(), selected)
        with self.assertRaises(ValueError):
            reader.search_work_messages('private')
        self.archive.page.assert_called_once()

    def test_all_sessions_does_not_follow_account_switch(self):
        self.set_access(True)
        self.assertEqual(len(reader.list_selected_work_chats()), 3)
        self.library['account_dir'] = self.other
        self.write('config.json', self.config)
        self.assertEqual(reader.list_selected_work_chats(), [])
        with self.assertRaises(ValueError):
            reader.search_work_messages('work@chatroom')
        self.archive.page.assert_not_called()

    def test_revoke_during_search_discards_result(self):
        self.set_access(True)

        def revoke(*args, **kwargs):
            self.set_access(False)
            return self.archive.page.return_value

        self.archive.page.side_effect = revoke
        with self.assertRaises(ValueError):
            reader.search_work_messages('private', '项目')
        self.archive.page.assert_called_once()

    def test_filter_then_paginate_and_reject_unknown_session(self):
        self.set_access(True)
        matched = reader.list_selected_work_chats('群')
        self.assertEqual({row['name'] for row in matched}, {'测试合作群', '读书群'})
        self.assertEqual(reader.list_selected_work_chats('群', limit=1, offset=1), matched[1:])
        self.assertEqual(reader.list_selected_work_chats('PRIVATE'), [
            {'session_id': 'private', 'name': '测试同事'}])
        with self.assertRaises(ValueError):
            reader.search_work_messages('missing')
        self.archive.page.assert_not_called()

    def test_recent_messages_and_cursor_expose_only_public_fields(self):
        cursor = [1798416000, 1, 9]
        rows = [dict(text=body, sender='测试同事', type_name='文本', kind='text',
                     create_time=cursor[0], time_str='2026-12-28 08:00:00',
                     _cursor=[cursor[0], 1, index], content='原始内容', _media='附件')
                for index, body in enumerate(['较早', '较新'], start=9)]
        self.archive.page.return_value = {'messages': rows, 'more': True, 'cursor': cursor}
        result = reader.search_work_messages('work@chatroom', limit=2)
        self.assertEqual([msg['body'] for msg in result['messages']], ['较新', '较早'])
        for msg in result['messages']:
            self.assertEqual(set(msg), {'session_id', 'sender', 'kind', 'time', 'body'})
            self.assertEqual(msg['session_id'], 'work@chatroom')
        self.assertEqual(result['imported_at'], self.library['imported_at'])
        self.assertTrue(result['more'])
        self.assertEqual(result['cursor'], cursor)
        reader.search_work_messages('work@chatroom', before=result['cursor'], limit=2)
        self.assertEqual(self.archive.page.call_args.kwargs['before'], cursor)
        self.assertEqual(self.archive.page.call_args.kwargs['limit'], 2)

    def test_reject_bad_cursor_before_reading_messages(self):
        for cursor in ([1, 2], [1, -1, 2], [1, 2, 2**63], [1, True, 2]):
            with self.subTest(cursor=cursor), self.assertRaises(ValueError):
                reader.search_work_messages('work@chatroom', before=cursor)
        self.archive.page.assert_not_called()

    def test_long_text_includes_match_beyond_4000(self):
        body = '测试正文' * 2600 + '最后一句'
        self.archive.page.return_value['messages'] = [{'text': body, 'create_time': 12345}]
        page = reader.search_work_messages('work@chatroom', '最后一句')
        self.assertEqual(page['messages'][0]['body'], body)

    def test_query_and_inclusive_local_dates(self):
        reader.search_work_messages('work@chatroom', '合作', start='2026-12-28', end='2026-12-28')
        options = self.archive.page.call_args.args[1]
        midnight = int(datetime(2026, 12, 28, tzinfo=WECHAT_TIME_ZONE).timestamp())
        self.assertEqual(options['query'], '合作')
        self.assertEqual((options['start'], options['end']), (midnight, midnight + 86399))
        with self.assertRaises(ValueError):
            reader.search_work_messages('work@chatroom', start='2026-12-29', end='2026-12-28')
        self.archive.page.assert_called_once()


class SnapshotRoutingTests(unittest.TestCase):
    """模拟快照目录和读取器，不创建或访问任何数据库。"""

    def setUp(self):
        files, directories = {}, {}

        class SnapshotPath(type(PurePath())):
            def is_file(self):
                return self in files

            def is_dir(self):
                return self in directories

            def stat(self):
                if self.is_file():
                    return SimpleNamespace(st_mtime_ns=files[self], st_nlink=1)
                return SimpleNamespace(st_ctime_ns=directories[self])

            def glob(self, pattern):
                return (p for p in directories if p.parent == self and p.match(pattern))

            def rglob(self, pattern):
                return (p for p in files if self in p.parents and p.match(pattern))

            def is_symlink(self):
                return False

            is_junction = is_symlink

        self.enterContext(patch.object(reader, 'Path', SnapshotPath))
        storage = SnapshotPath(os.path.abspath('虚构快照'))
        account = storage / '账号甲'
        key = hashlib.sha256(str(account / 'db_storage').encode()).hexdigest()[:16]
        slot = storage / 'archives' / key
        self.latest = slot / 'snapshot_aaaaaaaaaaaa'
        self.old = slot / 'snapshot_bbbbbbbbbbbb'
        directories.update({self.latest: 20, self.old: 10})
        self.files = files
        for folder in directories:
            files[folder / 'session' / 'session.db'] = 1
        files[self.old / 'message' / 'message_0.db'] = 1798416000 * 10**9
        self.lib = dict(root=str(self.latest), account_dir=str(account),
                        storage_root=str(storage), imported_at='2026-12-28 11:00')
        self.access = self.enterContext(patch.object(reader, '_access', return_value=(self.lib, None)))
        self.current, self.previous = Mock(), Mock()
        archives = {str(self.latest): self.current, str(self.old): self.previous}
        self.enterContext(patch.object(reader, 'Archive', side_effect=lambda lib: archives[lib['root']]))
        self.current.sessions.return_value = [
            dict(username='shared', display='当前名称', last_time=30)]
        self.current.data.sessions.return_value = [
            dict(username=name) for name in ('shared', 'private', 'missing')]
        self.previous.sessions.return_value = [
            dict(username='shared', display='旧名称', last_time=10),
            dict(username='private', display='同事', last_time=20),
            dict(username='removed', display='已移除', last_time=40)]
        for archive in archives.values():
            ids = {row['username'] for row in archive.sessions.return_value}
            archive.has_session.side_effect = ids.__contains__
            archive.page.return_value = dict(messages=[], more=False, cursor=None)

    def test_fallback_requires_missing_database_same_account_and_full_grant(self):
        self.assertEqual(reader._fallback(self.lib, None)['root'], str(self.old))
        self.assertIsNone(reader._fallback(dict(self.lib, account_dir='账号乙'), None))
        self.assertIsNone(reader._fallback(self.lib, {'private'}))
        self.access.return_value = (self.lib, {'private'})
        self.assertEqual(reader.list_selected_work_chats(), [])
        with self.assertRaises(ValueError):
            reader.search_work_messages('private')
        self.access.return_value = (self.lib, None)
        self.files[self.latest / 'message' / 'message_0.db'] = 2
        self.assertIsNone(reader._fallback(self.lib, None))
        self.assertEqual([row['session_id'] for row in reader.list_selected_work_chats()], ['shared'])
        self.previous.sessions.assert_not_called()
        self.previous.page.assert_not_called()

    def test_only_visible_sessions_recovered_and_current_wins_duplicates(self):
        expected = [dict(session_id='shared', name='当前名称'), dict(session_id='private', name='同事')]
        self.assertEqual(reader.list_selected_work_chats(), expected)
        self.assertEqual(reader.list_selected_work_chats(limit=1, offset=1), expected[1:])
        for name in ('removed', 'missing'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                reader.search_work_messages(name)
        page = reader.search_work_messages('shared')
        self.assertEqual(page['imported_at'], self.lib['imported_at'])
        self.assertNotIn('previous_snapshot_file_at', page)
        self.current.page.assert_called_once()
        self.previous.page.assert_not_called()

    def test_previous_page_keeps_origin_and_cursor(self):
        cursor = [1798416000, 1, 9]
        self.previous.page.side_effect = [
            dict(messages=[dict(text='正文甲', create_time=cursor[0])], more=True, cursor=cursor),
            dict(messages=[dict(text='正文乙', create_time=cursor[0])], more=False, cursor=None)]
        first = reader.search_work_messages('private', '正文', limit=1)
        self.assertTrue(first['more'])
        self.assertEqual(first['cursor'], cursor)
        last = reader.search_work_messages('private', '正文', before=first['cursor'], limit=1)
        self.previous.page.assert_called_with('private', {'query': '正文'}, before=cursor, limit=1)
        self.current.page.assert_not_called()
        self.assertFalse(last['more'])
        self.assertIsNone(last['cursor'])
        for page, body in ((first, '正文甲'), (last, '正文乙')):
            self.assertIsNone(page['imported_at'])
            self.assertEqual(page['previous_snapshot_file_at'], '2026-12-28T08:00:00+08:00')
            self.assertEqual(page['messages'][0]['body'], body)

    def test_changed_account_or_revoked_grant_discards_previous_page(self):
        for changed in ((dict(self.lib, account_dir='账号乙'), None), (self.lib, {'shared'})):
            self.access.side_effect = [(self.lib, None), changed]
            with self.subTest(changed=changed), self.assertRaisesRegex(ValueError, '已变更'):
                reader.search_work_messages('private')
        self.assertEqual(self.previous.page.call_count, 2)

    def test_current_database_appearing_during_read_discards_previous_page(self):
        def refresh(*args, **kwargs):
            self.files[self.latest / 'message' / 'message_0.db'] = 2
            return self.previous.page.return_value

        self.previous.page.side_effect = refresh
        with self.assertRaisesRegex(ValueError, '归档正在更新'):
            reader.search_work_messages('private')
        self.current.close.assert_called_once()
        self.previous.close.assert_called_once()

    def mock_text_index(self, *parts):
        """按分片模拟索引查询结果，数据库连接只用 Mock。"""
        data, db = self.current.data, Mock()
        data._db_rel.return_value = 'message_fts'
        data._conns = {'message_fts': db}
        data.name_of.side_effect = lambda name: name
        tables = {'name2id', 'message_fts_v4_session_delete_info'}
        for index in range(len(parts)):
            tables.update({f'message_fts_v4_{index}', f'message_fts_v4_aux_{index}'})
        data.tables_of.return_value = tables

        def execute(sql, args):
            self.assertEqual(args, (1798416000,))
            self.assertIn('m.local_type = 1', sql)
            self.assertIn('m.create_time > ?', sql)
            self.assertIn('NOT EXISTS', sql)
            self.assertIn('message_fts_v4_session_delete_info', sql)
            for index, rows in enumerate(parts):
                if f'FROM "message_fts_v4_{index}"' in sql:
                    self.assertIn(f'"message_fts_v4_aux_{index}"', sql)
                    return rows
            self.fail('不应查询其他表')

        db.execute.side_effect = execute
        return db

    def test_text_only_group_in_latest_list_and_cross_partition_duplicates(self):
        sid = 'new@chatroom'
        self.current.data.sessions.return_value.append(dict(username=sid, display='新建群'))
        row = (sid, '同事', '完整正文' * 1200, 1798416001, 5)
        self.mock_text_index([row, ('removed', '同事', '不可见', 1798416002, 6)],
                             [row, (sid, '同事', '更早内容', 1798416000, 4)])
        chats = reader.list_selected_work_chats()
        self.assertEqual(chats[0], dict(session_id=sid, name='新建群'))
        self.assertEqual([chat['session_id'] for chat in chats], [sid, 'shared', 'private'])
        page = reader.search_work_messages(sid)
        self.assertEqual([msg['body'] for msg in page['messages']], [row[2]])
        self.assertTrue(page['messages'][0]['snapshot_text'])
        self.assertEqual(page['text_snapshot_at'], self.lib['imported_at'])
        self.assertNotIn('previous_snapshot_file_at', page)
        self.assertFalse(page['more'])
        self.current.page.assert_not_called()
        self.previous.page.assert_not_called()

    def test_supplement_filters_inclusive_dates_body_and_sender(self):
        day = int(datetime(2026, 12, 29, tzinfo=WECHAT_TIME_ZONE).timestamp())
        self.lib['imported_at'] = '2026-12-30 09:00'
        self.mock_text_index([
            ('private', '同事', 'ABC 前一天', day - 1, 1),
            ('private', '同事', 'AbC 零点', day, 2),
            ('private', '同事', '无关内容', day + 1, 3),
            ('private', 'ABC 同事', '最后一秒', day + 86399, 4),
            ('private', '同事', 'ABC 后一天', day + 86400, 5)])
        page = reader.search_work_messages('private', ' abc ', start='2026-12-29', end='2026-12-29')
        self.assertEqual([msg['body'] for msg in page['messages']], ['最后一秒', 'AbC 零点'])
        self.assertEqual(page['previous_snapshot_file_at'], '2026-12-28T08:00:00+08:00')
        self.assertEqual(page['text_snapshot_at'], self.lib['imported_at'])

    def test_same_second_text_and_older_archive_paginate_without_gaps_or_repeats(self):
        stamp = 1798416000
        self.mock_text_index([('private', '同事', f'新消息{i}', stamp + 1, i) for i in (1, 3, 2)])
        history = [dict(text=f'旧消息{i}', create_time=stamp, _cursor=[stamp, 0, i])
                   for i in (3, 2, 1)]

        def previous_page(sid, options, before, limit):
            rows = [row for row in history if before is None or row['_cursor'] < before]
            selected = rows[:limit]
            return dict(messages=list(reversed(selected)), more=len(rows) > limit,
                        cursor=selected[-1]['_cursor'] if selected else None)

        self.previous.page.side_effect = previous_page
        before = None
        for expected, cursor in [
                (['新消息3', '新消息2'], [stamp + 1, 1_000_000, 2]),
                (['新消息1', '旧消息3'], [stamp, 0, 3]),
                (['旧消息2', '旧消息1'], None)]:
            page = reader.search_work_messages('private', limit=2, before=before)
            self.assertEqual([msg['body'] for msg in page['messages']], expected)
            self.assertEqual(page['cursor'], cursor)
            self.assertEqual(page['more'], cursor is not None)
            before = page['cursor']

    def test_unauthorized_or_hidden_conversation_never_queries_text_index(self):
        db = self.mock_text_index([('private', '同事', '不可见', 1798416001, 1)])
        with self.assertRaises(ValueError):
            reader.search_work_messages('removed')
        self.access.return_value = (self.lib, {'shared'})
        self.assertEqual(reader.list_selected_work_chats(), [dict(session_id='shared', name='当前名称')])
        with self.assertRaises(ValueError):
            reader.search_work_messages('private')
        db.execute.assert_not_called()
        self.current.data._db_rel.assert_not_called()
        self.previous.page.assert_not_called()
