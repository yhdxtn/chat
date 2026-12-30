"""Verify Codex's stdio MCP adapter initializes and exposes only read tools."""
import asyncio
import json
import sys
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    server = Path(__file__).resolve().parents[1] / 'local_ai' / 'mcp_server.py'
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / 'Moect'
        root.mkdir()
        config = {'library': {'account_dir': str(root / 'test'), 'root': tmp}}
        (root / 'config.json').write_text(json.dumps(config), encoding='utf-8')
        params = StdioServerParameters(command=sys.executable, args=[str(server)],
                                       env={'LOCALAPPDATA': tmp})
        async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as client:
            await client.initialize()
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            assert set(tools) == {'list_selected_work_chats', 'search_work_messages'}
            assert all(tool.annotations.readOnlyHint for tool in tools.values())
            assert set(tools['list_selected_work_chats'].inputSchema['properties']) == {
                'query', 'limit', 'offset'}
            schema = tools['search_work_messages'].inputSchema
            assert schema['required'] == ['session_id']
            assert {'before', 'start', 'end'} <= set(schema['properties'])
            assert set(tools['search_work_messages'].outputSchema['properties']) == {
                'imported_at', 'messages', 'more', 'cursor'}
            result = await client.call_tool('list_selected_work_chats', {'query': '测试'})
            assert not result.isError and result.structuredContent == {'result': []}
            denied = await client.call_tool('search_work_messages', {'session_id': 'private'})
            assert denied.isError and '未授权' in denied.content[0].text
            print('Codex MCP 只读工具、空名单与越权拒绝测试通过')


if __name__ == '__main__':
    asyncio.run(main())
