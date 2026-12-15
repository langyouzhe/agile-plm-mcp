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
        print("请先双击「接入Agent.cmd」，或运行「启动助手.cmd --setup」完成安装和设置。")
        return 1
    config = {
        "mcpServers": {
            "agile-plm": {
                "command": str(VENV_PYTHON),
                "args": [str(SERVER)],
            }
        }
    }
    text = json.dumps(config, ensure_ascii=False, indent=2)
    try:
        OUTPUT.write_text(text + "\n", encoding="utf-8")
    except OSError as error:
        print(f"配置片段没能保存：{error}")
        return 1
    print("已生成 MCP 配置片段：", OUTPUT)
    print(text)
    print()
    print("怎么用：")
    print("  1. 打开你的 AI 客户端里的 MCP / MCP 服务器设置。")
    print("  2. 把上面的 agile-plm 这一项合并进它的 mcpServers（已有的其他服务不要删）。")
    print("     如果客户端只接受命令行或列表方式，就按它界面里的提示填 command 和 args。")
    print("  3. 保存后重启该客户端，让它重新加载 MCP 工具。")
    if not CONFIG_FILE.is_file() and not os.getenv("AGILE_LOGIN_URL"):
        print()
        print("提醒：还没检测到 Agile 登录地址。请先运行「启动助手.cmd --setup」完成设置。")
    print()
    print("首次使用：在对话里说「打开 Agile」，在打开的专用 Edge 里登录后，再用中文提问。")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
