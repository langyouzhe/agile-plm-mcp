"""Read the signed-in user's Agile inbox. Only home, tab, date and scroll controls are used."""
import asyncio
import re
from dataclasses import dataclass

from playwright.async_api import Error as BrowserError


@dataclass(frozen=True)
class Panel:
    title: str
    grid: str
    date_filter: str = ""


PANELS = {
    "routings": Panel("Workflow Routings|工作流传送|工作流路由", "WORKFLOW_ROUTING_TABLE_GRID",
                      "WORKFLOW_ROUTING_DATE_FILTER"),
    "assignments": Panel("My Assignments|我的任务|我的分配", "MYTODOLIST_TABLE_GRID"),
    "notifications": Panel("Notifications|通知|系统通知", "NOTIFICATION_TABLE_GRID",
                           "NOTIFICATION_ROUTING_DATE_FILTER"),
}
ALL_DATES = re.compile(r"^(All|全部|所有)$", re.I)


class Unverified(Exception):
    """An inbox has changed or cannot be counted reliably."""


# TreeGrid uses two independent sections for the row selector and the actual fields.
# The first TR is sizing information, and unloaded pages are empty DIVs with a height.
# Only read the middle section. Never follow a message link (it could mark it read).
GRID_JS = r"""(g, index) => {
 const clean = x => (x || '').replace(/[\s\u200b\ufeff]+/g,' ').trim();
 const text = e => clean(e?.innerText);
 const visible = e => e && e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden';
 const footer = document.getElementById('totalCount_'+g.id);
 const header = g.querySelector('.GMHeadMid .GMHeaderRow');
 if (!g.isConnected || !visible(g) || !visible(footer) || !header) return null;
 const total = text(footer).replace(/,/g,'');
 if (!/^\d+$/.test(total)) return null;
 const warnings = [...footer.closest('tr').querySelectorAll('[id]')].some(e =>
    /^(missingRows|hasMoreRows|isRecordLimitReached)/i.test(e.id) && visible(e) && text(e));
 const head = [...header.cells].map(text);
 const body = g.querySelector('.GMBodyMid');
 const pages = body ? [...body.children].filter(p=>/^GMPage/.test(p.className)) : [];
 const page = pages[index];
 const scroll = g.querySelector('.GMVScroll > div') || body;
 const result = {total:Number(total), warnings, head, pages:pages.length, rows:[]};
 if (index < 0 || !page) return result;
 const rows = [...page.querySelectorAll('tr.GMDataRow')];
 if (!rows.length && scroll && result.total) {
    const y = page.getBoundingClientRect().top-body.getBoundingClientRect().top+body.scrollTop;
    const target = Math.max(0,y + (page.offsetHeight-body.clientHeight)/2);
    scroll.scrollTop = target * (scroll.scrollHeight-scroll.clientHeight) /
                       Math.max(1,body.scrollHeight-body.clientHeight);
 }
 result.rows = rows.map(r=>{
    const cells = [...r.cells];
    const link = cells.map(c=>c.querySelector('a[onclick]')?.getAttribute('onclick')||'')
                      .find(s=>/displayNotificationReq\(/i.test(s));
    // Extract the numeric message key only. Do not return or evaluate scripts.
    const key = link?.match(/displayNotificationReq\(\s*['"]?(\d+)\b/i)?.[1];
    const unread = !!r.querySelector('[title="New Notification"],[title="新通知"]');
    return {values: cells.map(text), id:r.dataset.rowId || key || '', unread};
 });
 return result;
}"""


async def grid_handle(frame, panel):
    grid = frame.locator(f"#{panel.grid}:visible")
    await grid.wait_for(state="visible", timeout=8000)
    return await grid.element_handle(timeout=3000)


async def read_grid(grid, report):
    """Verify raw page counts before business-level deduplication."""
    async def snapshot(i):
        data = await grid.evaluate(GRID_JS, i)
        if data and data["warnings"]:
            raise Unverified("Agile 提示部分行缺失或达到显示上限。")
        return data

    previous = None
    for _ in range(45):
        meta = await snapshot(-1)
        if meta and meta == previous and (not meta["total"] or meta["pages"]):
            break
        previous = meta
        await asyncio.sleep(.2)
    else:
        raise Unverified("表头、分页或总数未稳定。")
    report["declared_rows"] = meta["total"]
    headers = [name.casefold().rstrip(":：") for name in meta["head"]]
    keys = [h for h in headers if h]
    if not keys or len(keys) != len(set(keys)):
        raise Unverified("表头缺失或重复。")
    report["columns"] = keys
    records, seen = [], set()
    for index in range(meta["pages"]):
        for _ in range(45):
            data = await snapshot(index)
            if not data or any(data[k] != meta[k] for k in ("total", "pages", "head")):
                raise Unverified("翻页期间表格或总数发生变化。")
            if data["rows"] or not meta["total"]:
                break
            await asyncio.sleep(.2)
        else:
            raise Unverified(f"第 {index+1} 页未加载。")
        signature = tuple((r["id"], *r["values"]) for r in data["rows"])
        if signature and signature in seen:
            raise Unverified("检测到重复分页。")
        seen.add(signature)
        for row in data["rows"]:
            if len(row["values"]) != len(headers):
                raise Unverified("表头与数据列数不符。")
            fields = {k: v for k, v in zip(headers, row["values"]) if k}
            records.append(dict(fields, _id=row["id"], _unread=row["unread"]))
        report.update(pages_read=index+1, rows_read=len(records))
    if len(records) != meta["total"] or await snapshot(-1) != meta:
        raise Unverified("读取行数与页脚总数不一致，或表格已刷新。")
    report["count_verified"] = True
    return records


def selected(frame):
    return frame.locator("#inboxTabs #selectedTab:visible, #inboxTabs [aria-selected=true]:visible")


async def switch_tab(frame, title):
    pattern = re.compile(rf"^(?:{title})$", re.I)
    if not pattern.fullmatch((await selected(frame).inner_text(timeout=4000)).strip()):
        link = frame.locator("#inboxTabs a:visible").filter(has_text=pattern)
        await link.click(timeout=4000)
        await selected(frame).filter(has_text=pattern).wait_for(timeout=8000)


async def set_dates(frame, panel, label):
    old = await grid_handle(frame, panel)
    await frame.locator("#"+panel.date_filter).select_option(label=label, timeout=4000)
    await old.wait_for_element_state("hidden", timeout=8000)
    new = await grid_handle(frame, panel)
    if await date_label(frame, panel) != label:
        raise Unverified("时间范围切换失败。")
    return new


async def date_label(frame, panel):
    return (await frame.locator(f"#{panel.date_filter} option:checked").text_content(timeout=3000)).strip()


async def read_panel(frame, panel, report):
    await switch_tab(frame, panel.title)
    grid = await grid_handle(frame, panel)
    restore = None
    try:
        if panel.date_filter:
            label = await date_label(frame, panel)
            if not ALL_DATES.fullmatch(label):
                restore = label
                options = frame.locator(f"#{panel.date_filter} option").filter(has_text=ALL_DATES)
                label = (await options.text_content(timeout=3000)).strip()
                grid = await set_dates(frame, panel, label)
        else:
            views = frame.locator("select[id^=TABLE_VIEWS_LIST_]:visible option:checked")
            label = (await views.text_content()).strip() if await views.count() == 1 else "当前视图"
        report["scope"] = label
        rows = await read_grid(grid, report)
        if panel.date_filter and await date_label(frame, panel) != label:
            raise Unverified("读取期间时间范围发生变化。")
        if not re.fullmatch(panel.title, (await selected(frame).inner_text(timeout=3000)).strip(), re.I):
            raise Unverified("读取期间主页标签发生变化。")
        return rows
    finally:
        if restore:
            try:
                if await date_label(frame, panel) != restore:
                    await set_dates(frame, panel, restore)
            except (BrowserError, Unverified):
                report["restore_warning"] = "请检查原时间范围是否已恢复。"


async def read_inbox(frame, sources):
    original = (await selected(frame).inner_text(timeout=5000)).strip()
    reports, data, warnings = {}, {}, []
    for name in sources:
        report = reports[name] = dict(status="read_failed", pages_read=0, rows_read=0,
                                      count_verified=False)
        try:
            rows = await read_panel(frame, PANELS[name], report)
            data[name] = rows
            report["status"] = "ok" if rows else "no_records"
        except Unverified as exc:
            report.update(status="incomplete", reason=str(exc))
        except BrowserError:
            report["reason"] = "未能定位唯一的主页列表或等待刷新超时。"
        if report.get("restore_warning"):
            warnings.append(report["restore_warning"])
    if any(re.fullmatch(p.title, original, re.I) for p in PANELS.values()) or original in ("Dashboard", "仪表板"):
        try:
            await switch_tab(frame, re.escape(original))
        except BrowserError:
            warnings.append("未恢复原主页标签。")
    return data, reports, warnings
