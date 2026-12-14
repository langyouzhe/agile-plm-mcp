"""Agile 助手 · 窗口与命令行入口

两个入口共用同一套查询和显示逻辑，连接用户登录的助手专用 Edge。

命令行用法：
    python 助手.py 状态
    python 助手.py 页面
    python 助手.py 查料号 <料号>
    python 助手.py 比较 <料号> <版A> <版B>
    python 助手.py 变更单 <料号> [版本]
    python 助手.py 用在哪 <料号> [版本]
    python 助手.py 看图纸 <文件夹>
    python 助手.py 预览上传 <文件夹> <变更单号> <图纸号> [图纸号...]

不带参数打开本机查询界面。实际上传需要在同一个 MCP 会话中完成预览与确认。
"""
import argparse
import asyncio
import json
import sys
from types import SimpleNamespace

import agile_plm_mcp as server
from agile_results import make_report


class _Ctx:
    """将本机的浏览器会话与进度通知传给现有查询工具。"""

    def __init__(self, state, notify=None):
        self.request_context = SimpleNamespace(lifespan_context=state)
        self.notify = notify

    async def report_progress(self, progress, total=None, message=None):
        if message and self.notify:
            self.notify(message)


BROWSER_TOOLS = {
    "页面": server.describe_current_page,
    "探测": server.probe_agile_page,
    "查料号": server.list_revision_attachments,
    "比较": server.compare_revision_attachments,
    "变更单": server.list_revision_changes,
    "用在哪": server.list_where_used,
}


async def run_action(command, arguments, notify):
    if command == "看图纸":
        return await server.match_drawing_folder(**arguments)
    if command == "预览上传":
        return await server.preview_drawing_upload(**arguments)
    if command == "执行上传":
        raise server.UserFacingError("该预览的授权只在原会话有效。",
            "请在同一个 MCP 会话中生成预览，核对明细后再确认上传。")
    if command == "重新连接":
        from 开窗 import open_window
        await open_window()

    from playwright.async_api import async_playwright
    async with async_playwright() as driver:
        connection = await server.attach_existing(driver)
        if connection is None:
            raise server.UserFacingError("未连接到专用 Edge 窗口。",
                                         "请点「连接 Edge」或双击「启动助手.cmd」，登录后再查询。")
        browser, context = connection
        try:
            ready = await server.workspace_ready(context)
            if command in ("状态", "重新连接"):
                pages = [p for p in context.pages if server.agile_url(p.url)]
                return {"logged_in": ready, "page_count": len(pages),
                        "for_user": "Agile 已连接，可以查询。" if ready else
                                    "请在专用 Edge 登录，等待 Agile 主界面加载完成。"}
            if not ready and command != "探测":
                raise server.UserFacingError("尚未识别到已登录的 Agile 主界面。",
                                             "请在专用 Edge 里完成登录，看到搜索框后重新查询。")
            ctx = _Ctx({"context": context, "driver": driver, "attached": browser}, notify)
            return await BROWSER_TOOLS[command](ctx=ctx, **arguments)
        finally:
            try:
                await browser.close()
            except server.BrowserError:
                pass


def friendly_error(error):
    if isinstance(error, server.UserFacingError):
        return f"{error.happened} {error.next_step}"
    if isinstance(error, (server.BrowserError, asyncio.TimeoutError)):
        return "与浏览器的连接中断或超时。请检查专用 Edge 窗口，再点「连接 Edge」。"
    if isinstance(error, OSError):
        return "无法访问所需的本地文件或组件。请检查路径和读取权限。"
    return "操作未能完成。请检查输入和页面状态，若仍出现问题，可在自检窗口查看详情。"


def build_parser():
    p = argparse.ArgumentParser(description="Agile 助手（给对话里的 AI 用）")
    # --detail 放前放后都能用（AI 调用时位置不固定）
    p.add_argument("--detail", action="store_true", help="附带完整数据（默认只说人话）")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("状态", help="窗口开着吗、登录了吗")
    sub.add_parser("页面", help="当前页面在人话里是什么")

    x = sub.add_parser("查料号", help="查各修订版和附件")
    x.add_argument("item_number")

    x = sub.add_parser("比较", help="比较两个修订版的附件")
    x.add_argument("item_number")
    x.add_argument("revision_a")
    x.add_argument("revision_b")

    x = sub.add_parser("变更单", help="查某版本关联的变更单")
    x.add_argument("item_number")
    x.add_argument("revision", nargs="?", default="")

    x = sub.add_parser("用在哪", help="查零件用在哪些上级装配")
    x.add_argument("item_number")
    x.add_argument("revision", nargs="?", default="")

    x = sub.add_parser("看图纸", help="本地文件夹图纸配齐了吗")
    x.add_argument("folder")

    x = sub.add_parser("预览上传", help="生成预览，绝不动 Agile")
    x.add_argument("folder")
    x.add_argument("change_number")
    x.add_argument("drawing_numbers", nargs="+")

    x = sub.add_parser("执行上传", help="查看同一会话的上传确认要求")
    x.add_argument("preview_file")
    x.add_argument("change_number")

    sub.add_parser("探测", help="导出页面结构（维护者用）")
    return p


def main():
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stderr.reconfigure(encoding="utf-8")
        except Exception:
            pass
    if len(sys.argv) == 1:
        try:
            from agile_desktop import launch
        except ImportError:
            print("缺少窗口组件，请在 Python 安装程序中启用 Tcl/Tk，或双击 verify_agile.cmd 使用文字查询。")
            return 1
        return launch(run_action, friendly_error, server.cn_header)
    # --detail 放子命令前后都能识别：统一挪到最前面
    argv = [a for a in sys.argv[1:] if a != "--detail"]
    want_detail = "--detail" in sys.argv[1:]
    args = build_parser().parse_args(argv)
    arguments = vars(args).copy()
    command = arguments.pop("cmd")
    arguments.pop("detail")
    try:
        result = asyncio.run(run_action(command, arguments,
                                        lambda message: print(message, file=sys.stderr, flush=True)))
    except KeyboardInterrupt:
        print("已停止本次查询。")
        return 130
    except Exception as error:
        print(friendly_error(error), file=sys.stderr)
        return 1
    print(make_report(result, server.cn_header).text())
    if result.get("preview_file"):
        print("预览文件：" + result["preview_file"])
    if want_detail:
        detail = {key: value for key, value in result.items() if key != "confirm_token"}
        print(json.dumps(detail, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
