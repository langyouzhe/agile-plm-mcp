"""兼容入口：旧配置指向本文件时仍然可用，功能已全部并入 agile_plm_mcp.py。

建议把 MCP 客户端配置里的脚本路径改成 agile_plm_mcp.py。
"""
import asyncio
import sys

from agile_plm_mcp import app, stage, verify

if __name__ == "__main__":
    stage("提示：agile_revision_mcp.py 只是兼容入口，建议把配置指向 agile_plm_mcp.py。")
    if "--verify" in sys.argv:
        asyncio.run(verify())
    else:
        app.run(transport="stdio")
