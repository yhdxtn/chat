"""Read-only stdio MCP server for the current local Moect snapshot."""
from __future__ import annotations

import sys
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_ai.codex_reader import list_selected_work_chats, search_work_messages


server = FastMCP('moect-work-search')
read_only = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
server.add_tool(list_selected_work_chats, annotations=read_only, structured_output=True)
server.add_tool(search_work_messages, annotations=read_only, structured_output=True)


if __name__ == '__main__':
    server.run(transport='stdio')
