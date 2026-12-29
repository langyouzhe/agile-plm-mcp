"""MCP 连接自检：只握手、列出工具，不调用工具、不打开浏览器。

在项目目录运行：
    .\\.venv\\Scripts\\python.exe -X utf8 -B mcp_probe.py

退出码 0 表示服务能启动、能握手、项目版本一致，且 EXPECTED_TOOLS 里的工具都在。
"""
import asyncio
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from agile_version import VERSION

SERVER = Path(__file__).resolve().with_name("agile_plm_mcp.py")

EXPECTED_TOOLS = (
    "open_agile",
    "describe_current_page",
    "query_workbench",
    "list_revision_attachments",
    "compare_revision_attachments",
    "list_revision_changes",
    "list_where_used",
    "read_item_details",
    "list_item_bom",
    "list_item_manufacturers",
    "read_drawing_pdf",
    "batch_get_item_specs",
    "resolve_item_material",
    "clear_spec_cache",
    "summarize_item",
    "list_change_items",
    "probe_agile_page",
    "match_drawing_folder",
    "preview_drawing_upload",
    "commit_drawing_upload",
    "create_eco",
    "update_item_field",
)


async def check():
    # StdioServerParameters 的 env 会整体替换父进程环境，这里先合并，保留 PATH / SystemRoot。
    env = {**os.environ, "PYTHONUTF8": "1"}
    params = StdioServerParameters(command=sys.executable, args=[str(SERVER)], env=env)
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            startup = await session.initialize()
            listed = await session.list_tools()
    names = [tool.name for tool in listed.tools]
    missing = [name for name in EXPECTED_TOOLS if name not in names]
    version = f" {startup.serverInfo.version}" if startup.serverInfo.version else ""
    print(f"服务：{startup.serverInfo.name}{version}")
    print(f"工具：{len(names)} 个")
    for name in names:
        print(f"  - {name}")
    has_instructions = bool((startup.instructions or "").strip())
    print("服务提示：" + ("已随握手下发" if has_instructions else "未下发"))
    server_version = startup.serverInfo.version
    if server_version != VERSION:
        print(f"版本不一致：服务握手返回 {server_version or '空'}，项目版本应为 {VERSION}。")
        print("请确认 MCP 服务运行的是本项目最新文件，并重启客户端后重试。")
    if missing:
        print("缺少工具：" + "、".join(missing))
    if server_version != VERSION or missing or not has_instructions:
        return 1
    print(f"版本核对通过：{VERSION}")
    print("自检通过：服务能启动、能握手、工具清单完整；没有调用工具，也没有打开浏览器。")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        raise SystemExit(asyncio.run(check()))
    except SystemExit:
        raise
    except Exception as error:
        print(f"自检失败：{type(error).__name__}: {error}")
        print("请确认是用项目 .venv 里的解释器运行，并且依赖已经装好。")
        raise SystemExit(1)
