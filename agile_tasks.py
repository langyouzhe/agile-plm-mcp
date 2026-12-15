"""Normalize inbox rows, keeping historical events separate from current work."""
import re
from collections import Counter
from datetime import date, timedelta
from typing import Literal

View = Literal["overview", "today", "week", "unfinished", "overdue", "approvals",
               "rejected", "completed", "unknown"]
Source = Literal["all", "notifications", "routings", "assignments"]
TITLES = {"notifications": "通知", "routings": "流程传送", "assignments": "个人任务"}
VIEWS = {"overview": "工作台", "today": "今天需关注", "week": "本周进度",
         "unfinished": "未完成", "overdue": "已逾期", "approvals": "待我审批",
         "rejected": "驳回记录", "completed": "已完成", "unknown": "待核实"}
COLUMNS = {
    "title": ("subject", "name", "task name", "description", "主题", "名称", "任务名称", "描述"),
    "number": ("change number", "变更单号", "工单号", "number", "编号"),
    "related": ("regarding", "related to", "相关对象", "关于", "关联对象"),
    "owner": ("owner", "assigned to", "assignee", "responsible person", "change manager",
              "负责人", "分配给", "受让人", "变更管理员"),
    "status": ("status", "workflow status", "状态", "流程状态"),
    "action": ("action", "required action", "操作", "动作", "所需操作"),
    "due": ("due date", "due", "deadline", "截止日期", "到期日", "到期日期"),
    "event": ("received", "routed date", "assigned date", "接收日期", "收到时间", "传送日期", "分配日期"),
    "completed": ("completed date", "date completed", "actual finish date", "完成日期", "实际完成日期"),
    "percent": ("% complete", "percent complete", "完成百分比", "完成率"),
    "item": ("item number", "part number", "料号", "物料编号"),
    "drawing": ("drawing", "drawing number", "file name", "filename", "图号", "图纸", "文件名"),
    "workflow": ("workflow", "工作流", "流程"),
    "sender": ("sent by", "发送人", "发件人"),
}
REQUIRED = {"notifications": ("title", "event"), "routings": ("number", "action"),
            "assignments": ("title", "status")}
DONE = {"completed", "complete", "closed", "finished", "done", "released", "approved",
        "已完成", "完成", "已关闭", "已发布", "已批准"}
CANCELLED = {"cancelled", "canceled", "withdrawn", "void", "已取消", "已撤回", "已作废"}
OPEN = {"not started", "in progress", "in process", "pending", "open", "active", "assigned",
        "overdue", "late", "on hold", "未开始", "未完成", "进行中", "待处理", "已分配", "已逾期"}
APPROVAL = {"await approval", "awaiting approval", "pending approval", "approve",
            "approval required", "approve/reject", "待我审批", "等待批准", "待审批", "审批", "批准"}
REJECTED = {"rejected", "declined", "驳回", "已驳回", "被驳回", "已拒绝", "已否决"}
REJECTION = re.compile(r"\b(?:has\s+|was\s+|been\s+|is\s+)rejected\b|^rejected\b|"
                       r"^(?:change |document )?rejection\b|已被驳回|已驳回|被驳回|已拒绝|已否决", re.I)


def day(raw):
    # Agile US dates on this deployment. Preserve the displayed calendar day (including CST).
    match = re.match(r"^(\d{1,4})[-/年](\d{1,2})[-/月](\d{1,4})日?(?=$|[ T])", raw)
    if match:
        a, b, c = map(int, match.groups())
        try:
            if len(match[1]) == 4:
                return date(a, b, c)
            if len(match[3]) == 4:
                return date(c, a, b)
        except ValueError:
            pass
    return None


def field(row, key):
    return next((row[h].strip() for h in COLUMNS[key] if row.get(h, "").strip()), "")


def classify(source, fields):
    status, action = (fields[k].casefold() for k in ("status", "action"))
    if source == "notifications":
        subject = fields["title"]
        if re.search(r"\b(?:not|never)\s+(?:been\s+)?rejected\b|未被驳回|未驳回", subject, re.I):
            return "notice"
        return "rejection_notice" if REJECTION.search(subject) else "notice"
    if status in CANCELLED or action in CANCELLED:
        return "cancelled"
    if status in DONE or action in DONE:
        return "unknown" if action in APPROVAL else "completed"
    if status in REJECTED or action in REJECTED:
        return "rejected"
    if source == "routings":
        if action in APPROVAL:
            return "approval"
        return "open" if action in OPEN | {"review", "acknowledge", "审阅", "确认"} else "unknown"
    progress = re.fullmatch(r"(\d{1,3})(?:\.0+)?\s*%?", fields["percent"])
    if progress and int(progress[1]) == 100:
        return "unknown" if status in OPEN else "completed"
    if status in OPEN or (not status and progress and int(progress[1]) < 100):
        return "open"
    return "unknown"


def normalize(source, row, today, change_pattern):
    f = {k: field(row, k) for k in COLUMNS}
    state = classify(source, f)
    change = next((s.upper() for s in (f["number"], f["related"])
                   if change_pattern.fullmatch(s)), "")
    if not change:
        tokens = re.findall(r"[\w.-]+", f["related"] or f["title"], re.ASCII)
        matches = {s.upper() for s in tokens if change_pattern.fullmatch(s.rstrip("."))}
        if len(matches) == 1:
            change = matches.pop().rstrip(".")
    due, event, done = (day(f[k]) for k in ("due", "event", "completed"))
    active = state in ("open", "approval")
    issues = []
    if state == "unknown":
        issues.append("状态待核实")
    if f["due"] and not due:
        issues.append("截止日期无法识别")
    if (f["event"] and not event) or (f["completed"] and not done):
        issues.append("事件或完成日期无法识别")
    if source == "notifications" and not event:
        issues.append("通知缺少有效日期")
    return dict(source=source, title=f["title"], number=f["number"], related=f["related"],
                change_number=change, item_number=f["item"], drawing=f["drawing"],
                owner=f["owner"], workflow=f["workflow"], workflow_status=f["status"],
                action=f["action"], progress=f["percent"], sender=f["sender"],
                unread=row.get("_unread") if source == "notifications" else None,
                state=state, active=active, overdue=bool(active and due and due < today),
                due_date=due.isoformat() if due else None, due_raw=f["due"],
                event_date=event.isoformat() if event else None, event_raw=f["event"],
                completed_date=done.isoformat() if done else None, issues=issues)


def collect(data, reports, today, change_pattern):
    records = []
    for source, rows in data.items():
        report = reports[source]
        columns = set(report["columns"])
        if any(not columns.intersection(COLUMNS[k]) for k in REQUIRED[source]):
            report.update(status="incomplete", reason="无法识别必要的工作台列。")
            continue
        unique = {}
        for row in rows:
            # A notification is an event, never a second copy of a routing.
            # Different tasks can share an object number, so keep task-specific fields.
            key = row.get("_id") or row.get("task id") or row.get("assignment id") or tuple(sorted(row.items()))
            record = normalize(source, row, today, change_pattern)
            if not (record["title"] or record["number"]) or (key in unique and unique[key] != record):
                report.update(status="incomplete", reason="记录缺少标识或同一标识的数据冲突。")
                break
            unique[key] = record
        else:
            report["duplicates"] = len(rows)-len(unique)
            records.extend(unique.values())
    return records


def summarize(records, today, view, keyword="", owner="", change_number=""):
    start = today - timedelta(days=today.weekday())
    end = start + timedelta(days=6)
    now, monday, sunday = today.isoformat(), start.isoformat(), end.isoformat()

    def matches(r):
        if change_number and r["change_number"] != change_number.upper():
            return False
        if owner.casefold() not in r["owner"].casefold():
            return False
        return any(keyword.casefold() in r[k].casefold() for k in (
            "title", "number", "change_number", "item_number", "drawing", "related",
            "owner", "workflow", "workflow_status", "action", "sender"))

    def include(r):
        state, due = r["state"], r["due_date"]
        if view == "today":
            return (r["active"] and (not due or due <= now or state == "approval")
                    or state == "rejected"
                    or state == "rejection_notice" and r["event_date"] == now)
        if view == "week":
            return (monday <= (r["event_date"] or "") <= now or
                    state == "completed" and monday <= (r["completed_date"] or "") <= now or
                    r["active"] and bool(due and monday <= due <= sunday))
        return {"overview": True, "unfinished": r["active"], "overdue": r["overdue"],
                "approvals": state == "approval", "rejected": state in ("rejected", "rejection_notice"),
                "completed": state == "completed", "unknown": bool(r["issues"])}[view]

    scope = [r for r in records if matches(r)]
    rows = [r for r in scope if include(r)]
    rows.sort(key=lambda r: (not r["overdue"], r["state"] != "approval", not r["active"],
                             r["source"] == "notifications", r["due_date"] or "9999"))
    states = Counter(r["state"] for r in rows)
    summary = dict(matched=len(rows), by_state=dict(states), by_source=dict(Counter(r["source"] for r in rows)),
                   active=sum(r["active"] for r in rows), overdue=sum(r["overdue"] for r in rows),
                   approvals=states["approval"], due_today=sum(r["active"] and r["due_date"] == now for r in rows),
                   undated=sum(r["active"] and not r["due_date"] for r in rows),
                   changes=len({r["change_number"] for r in rows if r["change_number"]}),
                   needs_review=sum(bool(r["issues"]) for r in scope))
    if view == "rejected":
        summary["by_change"] = dict(Counter(r["change_number"] for r in rows if r["change_number"]))
    if view == "week":
        summary.update(week_start=monday, week_end=sunday,
                       completed_this_week=sum(r["state"] == "completed" and
                                               monday <= (r["completed_date"] or "") <= now for r in rows),
                       completion_date_missing=sum(r["state"] == "completed" and not r["completed_date"]
                                                   for r in scope),
                       open_now=sum(r["active"] for r in scope), overdue_now=sum(r["overdue"] for r in scope))
    return rows, summary
