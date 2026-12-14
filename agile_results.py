"""共用的显示层。将工具数据转成列标题和行，便于在窗口与终端中查看。"""
from dataclasses import dataclass, field


@dataclass
class Report:
    summary: str
    headers: tuple
    rows: list = field(default_factory=list)
    notice: str = ""

    def add(self, *values):
        self.rows.append(tuple(str(v).replace("\r", " ").replace("\n", " ").replace("\t", " ")
                               if v is not None else "" for v in values))

    def text(self):
        lines = [self.summary]
        if self.notice:
            lines.append(self.notice)
        if self.rows:
            lines.append("\t".join(self.headers))
            lines.extend("\t".join(row) for row in self.rows)
        return "\n".join(lines)


def attachment_report(data):
    revisions = data["revisions"]
    report = Report(f"{data['item_number']} · {len(revisions)} 个修订选项",
                    ("修订版", "附件文件名", "文件版本", "读取情况"))
    pending = 0
    for rev in revisions:
        label = rev["revision"]
        if rev["status"] == "no_attachments":
            report.add(label, "无附件", "—", "页面显示为空")
        elif rev["status"] == "ok" and rev.get("attachments"):
            if rev.get("extracted_from_text"):
                # 文字兜底只抓到文件名、没有版本，也不能核对数量。必须如实标注，
                # 不能和「表格读到、只是没显示总数」混为一谈，避免误导人工核对。
                status = "文字提取·未核对"
            else:
                status = "数量已核对" if rev.get("count_verified") else "数量待核对"
            pending += int(not rev.get("count_verified"))
            for item in rev["attachments"]:
                report.add(label, item["file_name"], item.get("file_version") or "未显示", status)
        else:
            pending += 1
            status = "未读全" if rev["status"] == "incomplete" else "读取失败"
            report.add(label, rev.get("reason") or "请打开附件页核对", "—", status)
    if pending:
        report.notice = f"{pending} 个版本需要核对。请在 Agile 查看对应版本的附件页。"
    return report


def comparison_report(data):
    report = Report(data["for_user"], ("变化", "附件文件名", "原文件版本", "新文件版本"))
    if not data["comparable"]:
        report.notice = data.get("reason") or "两版数据不足，请检查原始附件表。"
        return report
    sources = [{f["file_name"]: f.get("file_version") or "未显示"
                for f in data["sides"][side]["attachments"]} for side in ("a", "b")]
    for key, label in (("added", "新增"), ("removed", "移除"), ("version_changed", "版本变化"),
                       ("version_unknown", "版本待核对"), ("unchanged", "同名同版本")):
        for entry in data.get(key, []):
            name = entry["file_name"] if isinstance(entry, dict) else entry
            report.add(label, name, sources[0].get(name, "—"), sources[1].get(name, "—"))
    report.notice = "比较依据为文件名与版本号。文件内容需另行核对。"
    return report


def make_report(data, translate=str):
    summary = data.get("for_user") or "已收到结果。"
    if "revisions" in data:
        return attachment_report(data)
    if "comparable" in data:
        return comparison_report(data)
    if "rows" in data:
        columns = data.get("columns") or []
        report = Report(summary, tuple(translate(c) or "其他" for c in columns))
        report.notice = data.get("reason") or ""
        for row in data.get("rows") or []:
            report.add(*(row.get(c) for c in columns))
        return report
    if "ready" in data or "uploads" in data:
        report = Report(summary, ("图纸号", "检查结果", "文件或待处理事项"))
        for group in data.get("needs_attention", []) + data.get("gaps", []):
            for problem in group["problems"]:
                report.add(group["drawing_number"], "待处理", problem)
            for entry in group.get("files", []):
                report.add(group["drawing_number"], "已有 · " + entry["kind"], entry["name"])
        for group in data.get("ready", []) + data.get("uploads", []):
            for entry in group["files"]:
                report.add(group["drawing_number"], entry["kind"], entry["name"])
        for entry in data.get("unrecognized", []):
            report.add("—", "未识别", entry["name"])
        if data.get("scan_truncated"):
            report.notice = "只检查了部分文件，请选更小的文件夹。"
        elif data.get("unrecognized_count", 0) > len(data.get("unrecognized", [])):
            report.notice = "未识别文件仅显示前 40 个。"
        if data.get("preview_file"):
            report.notice = "本地预览已生成，尚未上传。"
        return report
    report = Report(summary, ("项目", "内容"))
    if data.get("revision_choices"):
        report.add("可选修订版", "、".join(data["revision_choices"]))
    if data.get("tabs"):
        report.add("页面标签", "、".join(data["tabs"]))
    for table in data.get("tables", []):
        report.add("表格", table["summary"])
    return report
