"""One local read-only MCP tool; stdio is the only executable transport."""
import asyncio
import json

from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

import local_api

TOOL_NAME = "chagok_receivables_summary"
INPUT_SCHEMA = {
    "type": "object",
    "properties": {"as_of": {"type": "string", "description": "연체 판정 기준일 YYYY-MM-DD"}},
    "required": ["as_of"],
    "additionalProperties": False,
}
DESCRIPTION = (
    "조회 전용. 로컬 Java API의 현재 원장 미수금 요약을 읽습니다. "
    "as_of는 연체 판정 기준일이며 하루 거래 필터나 과거 잔액이 아닙니다. "
    "금액은 서버 반환값을 사용합니다. NO_DATA는 미입금·미업로드를 뜻하지 않습니다. "
    "개별 거래 원본은 이 도구로 조회하지 않습니다."
)


async def list_tools(context, params):
    return types.ListToolsResult(tools=[types.Tool(
        name=TOOL_NAME, description=DESCRIPTION, inputSchema=INPUT_SCHEMA,
        annotations=types.ToolAnnotations(readOnlyHint=True, destructiveHint=False,
                                         idempotentHint=True, openWorldHint=False),
    )])


async def call_tool(context, params):
    arguments = params.arguments
    # Validate at the call boundary, not merely in the advertised schema.
    if params.name != TOOL_NAME:
        value = {"status": "UNKNOWN_TOOL"}
    elif not isinstance(arguments, dict) or set(arguments) != {"as_of"}:
        value = {"status": "INVALID_ARGUMENTS"}
    else:
        value = json.loads(await asyncio.to_thread(local_api.lookup, arguments))
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=json.dumps(value, ensure_ascii=False))],
        structuredContent=value,
        isError=value["status"] not in ("DATA", "NO_DATA"),
    )


server = Server("chagok-local-api", on_list_tools=list_tools, on_call_tool=call_tool)


async def main():
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())
