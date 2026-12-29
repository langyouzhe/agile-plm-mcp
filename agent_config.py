"""为 AI 客户端的 MCP 配置生成 agile-plm 条目。

只读取本机路径，不启动浏览器、不改客户端配置。

在项目目录运行：
    .\\.venv\\Scripts\\python.exe -X utf8 -B agent_config.py

生成文件：项目目录下的 agile-mcp-config.json
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SERVER = ROOT / "agile_plm_mcp.py"
VENV_PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
CONFIG_FILE = ROOT / "agile_config.json"
OUTPUT = ROOT / "agile-mcp-config.json"


def main():
    if not SERVER.is_file():
        print(f"找不到服务入口：{SERVER}")
        return 1
    if not VENV_PYTHON.is_file():
        print("还没有准备好 Python 运行环境。")
        print("请先双击「接入Agent.cmd」准备环境并配置服务。")
        return 1
    entry = {"command": str(VENV_PYTHON), "args": [str(SERVER)]}
    config = {"mcpServers": {"agile-plm": entry}}
    text = json.dumps(config, ensure_ascii=False, indent=2)
    try:
        OUTPUT.write_text(text + "\n", encoding="utf-8")
    except OSError as error:
        print(f"配置片段没能保存：{error}")
        return 1
    print("已生成 MCP 配置片段：", OUTPUT)
    print(text)
    print()
    print("使用 TOML 的客户端可复制下面三行")
    print("[mcp_servers.agile-plm]")
    for key, value in entry.items():
        print(f"{key} = {json.dumps(value, ensure_ascii=False)}")
    print()
    print("按 AI 客户端支持的格式选用一份配置，保留你已有的其他服务。")
    print("如果界面要求分栏填写，请选本地 stdio 服务，使用以下两个路径。")
    print(f"  启动程序  {VENV_PYTHON}")
    print(f"  唯一参数  {SERVER}")
    print("保存后重新启动 AI 客户端。")
    if not CONFIG_FILE.is_file() and not os.getenv("AGILE_LOGIN_URL"):
        print()
        print("提醒：还没检测到 Agile 登录地址。请先运行「接入Agent.cmd --setup」完成设置。")
    print()
    print("首次使用：在对话里说「打开 Agile」，在打开的专用 Edge 里登录后，再用中文提问。")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
