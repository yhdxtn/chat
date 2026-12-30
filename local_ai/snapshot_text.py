"""Read ordinary text already stored in the current Moect archive's search tables."""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime


def supplemental(current, previous_info, visible):
    """Only fill the time gap after the prior snapshot. Never search a client directory."""
    if not previous_info or not visible:
        return {}
    rel = current.data._db_rel('message_fts')
    if not isinstance(rel, str):
        return {}
    db = current.data._conns.get(rel)
    if db is None:
        return {}
    tables = current.data.tables_of(db)
    if not {'name2id', 'message_fts_v4_session_delete_info'} <= tables:
        return {}
    cutoff = int(datetime.fromisoformat(previous_info['previous_snapshot_file_at']).timestamp())
    seen = set()
    result = defaultdict(list)
    for name in sorted(tables):
        match = re.fullmatch(r'message_fts_v4_([0-9]{1,4})', name)
        if not match:
            continue
        part = match.group(1)
        aux = 'message_fts_v4_aux_' + part
        if aux not in tables:
            continue
        # Only the public text column of active plain-text messages. No token
        # reconstruction, media, snippets, deleted ranges or raw XML fields.
        rows = db.execute(f'''
            SELECT n.username, s.username, m.acontent, m.create_time, m.message_local_id
            FROM "{name}" AS m JOIN name2id AS n ON n.rowid = m.session_id
            JOIN name2id AS s ON s.rowid = m.sender_id
            WHERE m.local_type = 1 AND m.create_time > ?
              AND EXISTS (SELECT 1 FROM "{aux}" AS a
                          WHERE a.session_id=m.session_id AND a.message_local_id=m.message_local_id
                          AND a.sort_seq=m.sort_seq)
              AND NOT EXISTS (SELECT 1 FROM message_fts_v4_session_delete_info AS d
                              WHERE d.session_id=m.session_id
                              AND m.message_local_id BETWEEN d.start_local_id AND d.end_local_id)
        ''', (cutoff,))
        for sid, sender, body, stamp, local_id in rows:
            key = (sid, stamp, local_id)
            if (sid not in visible or key in seen or not isinstance(body, str) or not body
                    or type(stamp) is not int or stamp <= cutoff or type(local_id) is not int
                    or local_id < 0):
                continue
            seen.add(key)
            result[sid].append({'sender': current.data.name_of(sender), 'type_name': '文本',
                                'text': body, 'create_time': stamp, 'snapshot_text': True,
                                '_cursor': [stamp, 1_000_000 + int(part), local_id]})
    for values in result.values():
        values.sort(key=lambda m: m['_cursor'], reverse=True)
    return dict(result)


def combine(page, extra, options, before, limit):
    """Keep the same descending cursor across new text and earlier message pages."""
    if not extra:
        return page
    query = options.get('query', '').casefold()
    rows = list(page['messages'])
    for msg in extra:
        if before is not None and msg['_cursor'] >= before:
            continue
        if not options.get('start', 0) <= msg['create_time'] <= options.get('end', 2**63):
            continue
        if query not in (msg['text'] + ' ' + msg['sender']).casefold():
            continue
        rows.append(msg)
    rows.sort(key=lambda m: m['_cursor'], reverse=True)
    more = page['more'] or len(rows) > limit
    selected = rows[:limit]
    return {'messages': list(reversed(selected)), 'more': more,
            'cursor': selected[-1]['_cursor'] if more and selected else None}
