"""打开 Agile 窗口（独立 Edge 进程）。

这个脚本只做一件事：启动一个带调试端口的 Edge，打开 Agile 登录页，然后立刻退出。
Edge 是独立进程，脚本退出后窗口依然开着 —— 同事登录完，窗口不会被任何人关掉。
AI 那边通过同一个调试端口接到这个窗口上操作。

给同事用：双击「启动助手.cmd」即可，不用管这个脚本。
"""
import asyncio
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

from playwright.async_api import async_playwright

import agile_plm_mcp as server


def edge_args(exe, port, profile, url):
    """组装 Edge 启动参数。弹窗参数是踩过坑加的，不要删。"""
    return [
        exe,
        f"--remote-debugging-port={port}",
        f"--user-data-dir={profile}",
        "--no-first-run",
        "--no-default-browser-check",
        # Agile 登录后会开新窗口加载主界面，Edge 默认拦截弹窗会让它卡在
        # handlePopupBlocker 提示页。这个 profile 是助手专用，放开弹窗不影响日常浏览器。
        "--disable-popup-blocking",
        "--allow-running-insecure-content",
        "--disable-features=msEdgeSplitScreen,msWebOOUI,msPdfOOUI",
        url,
    ]


def port_open(port):
    """调试端口在不在监听。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def edge_path():
    candidates = [
        os.getenv("AGILE_EDGE_PATH", ""),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    for path in candidates:
        if path and Path(path).is_file():
            return path
    return None


def launch_edge(port, url):
    exe = edge_path()
    if not exe:
        raise server.UserFacingError(
            "找不到 Microsoft Edge。", "请确认已安装 Edge，或请维护者设置 AGILE_EDGE_PATH。")

    profile = server.PROFILE_DIR
    profile.mkdir(parents=True, exist_ok=True)

    args = edge_args(exe, port, profile, url)
    # 独立启动：父脚本退出后 Edge 继续运行。DETACHED_PROCESS 确保它不属于本脚本的作业。
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(args, creationflags=flags, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


async def open_window():
    """打开或复用专用 Edge。确认页面与配置匹配后断开检查连接。"""
    port, url = server.CDP_PORT, server.LOGIN
    try:
        address = urlsplit(url)
        valid = (address.scheme in ("http", "https") and address.hostname
                 and not address.username and not address.password and server.agile_url(url))
    except ValueError:
        valid = False
    if not valid:
        raise server.UserFacingError(
            "Agile 登录地址无效。",
            "请运行「启动助手.cmd --setup」，填写不带用户名和密码的完整登录地址。")
    if not 1 <= port <= 65535:
        raise server.UserFacingError("助手的本机连接端口无效。", "请维护者检查 AGILE_CDP_PORT。")

    existing = port_open(port)
    if not existing:
        try:
            launch_edge(port, url)
        except OSError as exc:
            raise server.UserFacingError(
                "无法启动专用 Edge。", "请检查浏览器路径和本目录的写入权限，再重试。") from exc

    # 新进程的连接端口常常比登录页更早就绪。端口有响应并不能证明是 Agile。
    deadline = time.monotonic() + (4 if existing else 20)
    async with async_playwright() as driver:
        while time.monotonic() < deadline:
            if port_open(port):
                try:
                    connection = await server.attach_existing(driver)
                except server.UserFacingError:
                    if existing:
                        raise
                    connection = None
                if connection:
                    browser, context = connection
                    try:
                        for page in context.pages:
                            if server.agile_url(page.url) and not await server.looks_like_login(page):
                                return "已连接到 Agile 工作区，可以开始查询。"
                        return "已打开 Agile，请在专用 Edge 完成登录后查询。"
                    finally:
                        await browser.close()
            await asyncio.sleep(0.5)

    if existing:
        raise server.UserFacingError(
            "本机连接端口已占用，无法连接 Agile。", "请确认助手专用的 Edge 已打开 Agile，再重试。")
    raise server.UserFacingError(
        "暂时无法连接 Agile。", "请检查公司网络，在专用 Edge 中完成登录后重试。")


def main():
    if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        print(asyncio.run(open_window()))
    except server.UserFacingError as exc:
        print(exc.happened, exc.next_step)
        raise SystemExit(2) from None
    except (server.BrowserError, OSError, asyncio.TimeoutError):
        print("浏览器连接中断。请在专用 Edge 里打开 Agile，再重试。")
        raise SystemExit(3) from None


if __name__ == "__main__":
    main()
