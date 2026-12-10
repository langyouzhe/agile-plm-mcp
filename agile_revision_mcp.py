"""Agile 网页只读 MCP。使用现有工作区的 Python 运行本文件 --verify 进行本机验证。"""
import asyncio
from collections import Counter
from contextlib import asynccontextmanager
import json
import os
from datetime import datetime
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.fastmcp import Context, FastMCP
from mcp.types import ToolAnnotations
from playwright.async_api import async_playwright, Error as BrowserError

LOGIN = os.getenv("AGILE_LOGIN_URL", "")
HOST = urlsplit(LOGIN).hostname
ATTACH = re.compile(r"^(?:Attachments?|附件)(?:\s*\(\d+\))?$", re.I)
# 只认 revision / 修订 / rev。故意不收「版本」，否则 "File Version（文件版本）" 这类
# 下拉框也会被当成修订版选择框。
REV = re.compile(r"revision|修订|\brev\b", re.I)
SEARCH = re.compile(r"quick.?search|simple.?search|search.?text|search.?criter|快速搜|快速查", re.I)
lock = asyncio.Lock()


def stage(message):
    """记一行进度。MCP 的 stdout 是 JSON-RPC 通道，日志只能写 stderr 和可选的日志文件。"""
    line = f"{datetime.now().isoformat(timespec='seconds')} {message}"
    print(line, file=sys.stderr, flush=True)
    path = os.getenv("AGILE_VERIFY_LOG")
    if path:
        with open(path, "a", encoding="utf-8") as stream:
            print(line, file=stream)


@asynccontextmanager
async def lifetime(app):
    async with async_playwright() as driver:
        state = {"driver": driver, "browser": None, "context": None}
        try:
            yield state
        finally:
            if state["browser"] and state["browser"].is_connected():
                await state["browser"].close()


app = FastMCP("agile-browser", lifespan=lifetime)


@app.tool()
async def open_agile(ctx: Context) -> str:
    """打开专用 Edge 窗口，等待用户亲自登录 Agile。"""
    async with lock:
        state = ctx.request_context.lifespan_context
        if state["context"] and state["context"].pages:
            return "Agile 窗口已打开。"
        if urlsplit(LOGIN).scheme not in ('http', 'https') or not HOST:
            raise ValueError('请设置 AGILE_LOGIN_URL 为 Agile 登录页地址。')
        # 标签页被手动关光后 pages 会变空。先收掉旧浏览器，否则会留下没人管的 Edge 进程。
        if state["browser"] and state["browser"].is_connected():
            await state["browser"].close()
        state["browser"] = None
        state["context"] = None
        browser = await state["driver"].chromium.launch(channel="msedge", headless=False)
        state["browser"] = browser
        context = await browser.new_context(accept_downloads=False)
        state["context"] = context
        page = await context.new_page()
        await page.goto(LOGIN, wait_until="domcontentloaded", timeout=45000)
        return "请在 Edge 中登录。"


async def visible(locator):
    return [node for node in await locator.all() if await node.is_visible()]


async def revision_control(frame):
    # 此部署的 Rev: 字样和下拉框分开放置；网页使用驼峰名称 revSelectName。
    deployed = await visible(frame.locator("select#revSelectName,select[name='revSelectName']"))
    if len(deployed) == 1:
        return deployed[0]
    candidates = []
    for node in await visible(frame.locator("select")):
        description = await node.evaluate("""e => [e.id, e.name, e.title, e.ariaLabel,
            ...Array.from(e.labels || [], l => l.innerText),
            e.previousElementSibling?.textContent?.slice(-50)].join(' ')""")
        if REV.search(description):
            candidates.append(node)
    return candidates[0] if len(candidates) == 1 else None


def agile_frames(context):
    def belongs_to_agile(frame):
        while frame.url in ("", "about:blank", "about:srcdoc") and frame.parent_frame:
            frame = frame.parent_frame
        return urlsplit(frame.url).hostname == HOST
    return [f for p in reversed(context.pages) for f in p.frames if belongs_to_agile(f)]


async def find_detail(context, number):
    for frame in agile_frames(context):
        select = await revision_control(frame)
        if select is None:
            continue
        identity = re.compile(r"(?<![\w.-])" + re.escape(number) + r"(?![\w.-])", re.I)
        heading = frame.locator("h1,h2,h3,[role=heading],.object_name,.object_number")
        for node in await visible(heading):
            if identity.search(await node.inner_text()):
                return frame, select
        # 有些 Agile 布局将对象编号放在详情标题旁的独立文本节点。
        for node in await visible(frame.get_by_text(number, exact=True)):
            if await node.evaluate("e => !e.closest('a,nav,table,[role=grid],[role=navigation]')"):
                return frame, select
    return None


async def open_item(context, number):
    detail = await find_detail(context, number)
    if detail:
        return detail
    boxes = []
    for frame in agile_frames(context):
        for box in await visible(frame.locator("input[type=text],input[type=search],input:not([type])")):
            attrs = await box.evaluate("e => [e.id,e.name,e.title,e.placeholder,e.ariaLabel].join(' ')")
            if SEARCH.search(attrs):
                boxes.append(box)
    if len(boxes) == 1:
        await boxes[0].fill(number)
        await boxes[0].press("Enter")
        clicked = False
        for _ in range(20):
            detail = await find_detail(context, number)
            if detail:
                return detail
            if not clicked:
                links = []
                for frame in agile_frames(context):
                    links.extend(await visible(frame.get_by_role("link", name=number, exact=True)))
                if len(links) == 1:
                    await links[0].click(timeout=4000)
                    clicked = True
            await asyncio.sleep(0.4)
    for frame in agile_frames(context):
        if await visible(frame.get_by_role("heading", name=number, exact=True)):
            raise ValueError("已打开该料号的详情页，但未识别到唯一的修订版选择框。")
    raise ValueError("未能确认该料号的详情页。请在验证器的 Edge 搜索结果中点开该料号，再重试。")


async def tab(frame, label):
    links = await visible(frame.get_by_role("link", name=label))
    if len(links) == 1:
        return links
    return await visible(frame.get_by_text(label, exact=True))


async def attachment_rows(frame):
    tables = []
    for table in await visible(frame.locator("table,[role=grid]")):
        headers = await visible(table.locator("th,[role=columnheader]"))
        names = [" ".join((await h.inner_text()).lower().split()) for h in headers]
        indices = [i for i, name in enumerate(names) if name in ("file name", "filename", "文件名", "文件名称")]
        if len(indices) == 1:
            versions = [i for i, name in enumerate(names) if name in ("file version", "folder version", "version", "文件版本", "版本")]
            tables.append((table, indices[0], versions[0] if len(versions) == 1 else None))
    if len(tables) != 1:
        raise ValueError("未识别唯一的附件文件名表头。")
    table, name_col, version_col = tables[0]
    output = []
    empty = False
    for row in await visible(table.locator("tr,[role=row]")):
        cells = await visible(row.locator(":scope > td,:scope > [role=gridcell]"))
        if not cells:
            continue
        text = (await row.inner_text()).strip()
        if re.fullmatch(r"(?:no (?:records|results|data|attachments)(?: to display| found)?|无数据|没有附件|暂无数据)[.!。]?", text, re.I):
            empty = True
            continue
        if len(cells) <= max(name_col, version_col or 0):
            raise ValueError("附件行与表头不匹配。")
        filename = (await cells[name_col].inner_text()).strip()
        if not filename:
            raise ValueError("存在无法读取文件名的附件行。")
        entry = {"file_name": filename}
        if version_col is not None:
            entry["file_version"] = (await cells[version_col].inner_text()).strip()
        output.append(entry)
    if not output and not empty:
        raise ValueError("表格暂时为空，网页没有明确显示无记录。")
    return table, output


async def read_pages(frame):
    result = []
    previous = None
    seen = set()
    while True:
        for attempt in range(20):
            try:
                table, rows = await attachment_rows(frame)
                signature = json.dumps(rows, sort_keys=True)
                if signature == previous:
                    raise ValueError("翻页后尚未确认新记录。")
                break
            except ValueError:
                if attempt == 19:
                    raise
                await asyncio.sleep(0.3)
        if signature in seen:
            raise ValueError("检测到重复分页，不能确认附件完整。")
        seen.add(signature)
        result.extend(rows)
        # 只操作与附件表在同一面板内、明确标为“下一页”的导航。
        panel = table.locator("xpath=ancestor::*[@role='tabpanel' or contains(@class,'table_container')][1]")
        scope = panel if await panel.count() else frame
        pager = re.compile(r"^(next page|下一页|下一頁|next)$", re.I)
        controls = scope.locator("button,a,input[type=button],[role=button],img[title]")
        next_buttons = []
        for control in await visible(controls):
            labels = await control.evaluate("e=>[e.title,e.ariaLabel,e.innerText,e.alt,e.value].filter(Boolean)")
            if any(pager.fullmatch(label.strip()) for label in labels):
                if await control.evaluate("e=>!!e.closest('[disabled],[aria-disabled=true],.disabled')"):
                    continue
                next_buttons.append(control)
        if not next_buttons:
            return result, len(seen)
        if len(next_buttons) != 1:
            raise ValueError("页面中有多个分页按钮，无法确认附件分页。")
        previous = signature
        await next_buttons[0].click(timeout=5000)


async def collect(context, number, report_progress=None):
    stage("定位料号详情页")
    if report_progress:
        await report_progress(0, None, "正在定位料号详情页")
    frame, select = await open_item(context, number)
    options = await select.locator("option").evaluate_all(
        "xs => xs.filter(x=>!x.disabled && x.label.trim()).map(x=>({value:x.value,label:x.label.trim()}))")
    if not options:
        raise ValueError("没有读到版本选项。")
    counts = Counter(o["value"] for o in options)
    result = []
    for index, option in enumerate(options, start=1):
        stage(f"读取修订版 {index}/{len(options)}")
        if report_progress:
            await report_progress(index - 1, len(options), f"正在读取第 {index}/{len(options)} 个修订版")
        record = {"revision": option["label"], "status": "unread", "attachments": None, "reason": None}
        result.append(record)
        try:
            if counts[option["value"]] != 1:
                raise ValueError("多个版本共用同一个选项值。")
            frame, select = await open_item(context, number)
            # 先离开附件页，避免将旧版残留表格归到新版。
            title = await tab(frame, re.compile(r"^(Title Block|标题栏|标题块)$", re.I))
            if len(title) != 1:
                raise ValueError("无法定位 Title Block 标签以确认版本切换。")
            await title[0].click(timeout=5000)
            if await select.input_value() != option["value"]:
                await select.select_option(value=option["value"], timeout=5000)
            for _ in range(25):
                detail = await find_detail(context, number)
                if detail and await detail[1].input_value() == option["value"]:
                    break
                await asyncio.sleep(0.3)
            else:
                raise ValueError("网页未确认料号和选中的版本。")
            frame, select = detail
            if await visible(frame.get_by_role("columnheader", name=re.compile(r"^(File Name|文件名)$", re.I))):
                raise ValueError("离开附件页后仍有旧表格，无法确定数据所属版本。")
            tabs = await tab(frame, ATTACH)
            if len(tabs) != 1:
                raise ValueError("无法唯一定位 Attachments 标签。")
            await tabs[0].click(timeout=5000)
            rows, pages = await read_pages(frame)
            if await select.input_value() != option["value"]:
                raise ValueError("读取期间修订版发生变化。")
            # 在旧版 Agile 上可能出现分页、滚动加载或服务端截断。
            # 未知部署的完整性由本地验收者与网页核对。
            record.update(status="visible_rows", pages_read=pages, attachments=rows)
        except Exception as exc:
            # 单个修订版读失败只标记这一条，不能让整次查询前功尽弃。
            if isinstance(exc, ValueError):
                record["reason"] = str(exc)
            elif isinstance(exc, BrowserError):
                record["reason"] = "页面结构变化或等待控件超时。"
            else:
                detail = " ".join(str(exc).split())[:200]
                record["reason"] = f"{type(exc).__name__}：{detail}" if detail else type(exc).__name__
    return {"item_number": number, "scope": "读取可识别的版本与分页；首次使用请核对网页版本数及各版附件总数",
            "revisions": result}


@app.tool(annotations=ToolAnnotations(readOnlyHint=True))
async def list_revision_attachments(item_number: str, ctx: Context) -> dict[str, object]:
    """在已登录 Agile 窗口查询料号各版本的附件，仅返回已确认读取的行。"""
    if not item_number.strip():
        raise ValueError("请输入料号。")
    async with lock:
        context = ctx.request_context.lifespan_context["context"]
        if not context or not context.pages:
            raise ValueError("请先调用 open_agile 并登录。")
        return await collect(context, item_number.strip(), ctx.report_progress)


async def verify():
    stage("启动 MCP 客户端")
    # StdioServerParameters 的 env 会整体替换父进程环境，必须自己合并，
    # 否则子进程没有 PATH / SystemRoot。
    env = {**os.environ, "PYTHONUTF8": "1", "AGILE_LOGIN_URL": LOGIN}
    if os.getenv("AGILE_VERIFY_LOG"):
        env["AGILE_VERIFY_LOG"] = os.environ["AGILE_VERIFY_LOG"]
    params = StdioServerParameters(command=sys.executable, args=[str(Path(__file__).resolve())], env=env)
    async with stdio_client(params) as streams:
        async with ClientSession(*streams) as client:
            await client.initialize()
            start = await client.call_tool("open_agile", {})
            if start.isError:
                stage("打开登录页失败")
                raise SystemExit(start.content[0].text)
            stage("已打开登录页，等待输入")
            print("请在新打开的 Edge 中登录 Agile。回到这里输入料号，按回车开始。", flush=True)
            while True:
                number = (await asyncio.to_thread(input, "测试料号（输入 /exit 退出）：")).strip()
                if number.lower() == "/exit":
                    stage("用户主动退出")
                    break
                if not number:
                    continue
                stage("查询已提交")
                answer = await client.call_tool("list_revision_attachments", {"item_number": number},
                                                progress_callback=show_progress)
                if answer.isError:
                    stage("查询返回错误")
                    print(answer.content[0].text)
                else:
                    stage("已收到查询结果")
                    records = answer.structuredContent["revisions"]
                    readable = sum(row["status"] == "visible_rows" for row in records)
                    print(f"共 {len(records)} 个修订选项，已读取附件表 {readable} 个，未能读取 {len(records)-readable} 个。")
                    print(json.dumps(answer.structuredContent, ensure_ascii=False, indent=2))


async def show_progress(progress, total, message):
    if message:
        print(message, flush=True)


if __name__ == "__main__":
    if "--verify" in sys.argv:
        try:
            asyncio.run(verify())
        except BaseException as error:
            stage(f"验证器结束：{type(error).__name__}")
            raise
    else:
        app.run(transport="stdio")
