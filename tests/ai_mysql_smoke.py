"""Optional one-row live smoke test against the dedicated Moect AI database."""
import hashlib
import uuid
from contextlib import closing
from unittest.mock import patch

from local_ai import bridge


def main():
    session = '__moect_ai_smoke__'
    key = hashlib.sha256(uuid.uuid4().bytes).hexdigest()
    account = bridge.account_key(bridge.selected_archive())
    body = '合成验证：项目进度已同步'
    try:
        with closing(bridge.connect()) as db, db.cursor() as cursor:
            cursor.execute(bridge.INSERT_SQL, (key, account, session, '合成同事', '文本', 1730000000, body))
            db.commit()
        with patch.object(bridge, 'selected_sessions', return_value=[session]):
            rows = bridge.search('项目进度', session, 5, None)
        assert len(rows) == 1 and rows[0]['body'] == body, rows
        print('UTF-8 写入、按词检索及账号隔离查询通过')
    finally:
        with closing(bridge.connect()) as db, db.cursor() as cursor:
            cursor.execute('DELETE FROM moect_ai_message WHERE source_key=%s', (key,))
            db.commit()

    # This test changes the global allowlist, so run it only on an empty instance.
    with closing(bridge.connect()) as db, db.cursor() as cursor:
        cursor.execute('SELECT COUNT(*) AS n FROM moect_ai_session WHERE enabled=1')
        if cursor.fetchone()['n']:
            raise RuntimeError('存在已启用会话，跳过取消选择的云端验证')
        cursor.execute('SELECT COUNT(*) AS n FROM moect_ai_message')
        if cursor.fetchone()['n']:
            raise RuntimeError('存在已有消息，跳过取消选择的云端验证')
    # A synthetic account verifies that removing a chat really removes its cloud copy.
    fake_account_dir = '__moect_ai_smoke_' + uuid.uuid4().hex
    fake_library = {'account_dir': fake_account_dir, 'root': fake_account_dir}
    account = bridge.account_key(fake_library)
    selected, omitted = '__moect_selected__', '__moect_omitted__'
    keys = [hashlib.sha256(uuid.uuid4().bytes).hexdigest() for _ in range(2)]

    class FakeArchive:
        def __init__(self, _library):
            pass

        def close(self):
            pass

        def sessions(self):
            return [{'username': selected, 'display': '合成已选择'},
                    {'username': omitted, 'display': '合成未选择'}]

        def messages(self, _session):
            return []

    try:
        with closing(bridge.connect()) as db, db.cursor() as cursor:
            cursor.executemany(bridge.INSERT_SQL, [
                (keys[0], account, selected, '合成同事', '文本', 1730000000, body),
                (keys[1], account, omitted, '合成同事', '文本', 1730000000, body)])
            db.commit()
        with patch.object(bridge, 'selected_archive', return_value=fake_library), patch.object(
                bridge, 'selected_sessions', return_value=[selected]), patch('core.data.Archive', FakeArchive):
            bridge.sync([selected])
        with closing(bridge.connect()) as db, db.cursor() as cursor:
            cursor.execute('''SELECT session_id FROM moect_ai_message
                WHERE account_key=%s ORDER BY session_id''', (account,))
            assert [row['session_id'] for row in cursor.fetchall()] == [selected]
        print('取消选择后云端副本删除通过')
    finally:
        with closing(bridge.connect()) as db, db.cursor() as cursor:
            cursor.execute('DELETE FROM moect_ai_message WHERE account_key=%s', (account,))
            cursor.execute('DELETE FROM moect_ai_session WHERE account_key=%s', (account,))
            db.commit()


if __name__ == '__main__':
    main()
