"""本机查询窗口。与命令行共用查询函数，不提供写入 Agile 的操作。"""
import asyncio
import re
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk
import webbrowser

from agile_results import make_report

NAVY, TEAL, INK, MUTED = "#132e46", "#006f68", "#18344a", "#4b6578"
BG, LINE, WARNING, ERROR = "#f1f5f8", "#d8e3eb", "#925200", "#af3029"
FACE = "Microsoft YaHei UI"
MODES = {
    "查料号": ("版本与附件", "查询附件", "在专用 Edge 登录后输入料号。查询会逐版读取附件，并保留版本选项供对比使用。"),
    "比较": ("版本对比", "开始对比", "按原版本 → 新版本比较文件名和文件版本。可手动输入，也可先查询附件再从下拉框选择。"),
    "变更单": ("关联变更单", "查询变更单", "版本留空时使用 Edge 当前选中的版本，可能并非最新版。"),
    "用在哪": ("上级装配", "查询装配", "查询哪些上级装配使用了这个零件。版本留空时使用 Edge 当前选中的版本。"),
    "看图纸": ("图纸检查", "检查图纸", "选择存放同一批图纸的文件夹，检查缺失、重复和空文件。无需登录 Agile。"),
    "预览上传": ("上传预览", "生成预览", "多个图纸号用逗号分隔。仅生成本地预览文件，不会上传，也不会修改 Agile。"),
}
LOCAL = ("看图纸", "预览上传")


class Desktop:
    def __init__(self, root, action, explain, translate=str):
        self.root, self.action, self.explain, self.translate = root, action, explain, translate
        self.task = self.report = self.preview = None
        self.closed = False
        self.choices = ()
        self.mode = ""
        self.fields = {name: tk.StringVar(root) for name in
                       ("item_number", "revision", "revision_a", "revision_b",
                        "folder", "change_number", "drawing_numbers")}
        self.query = tk.StringVar(root)
        self.dpi = max(1, root.winfo_fpixels("1i") / 96)
        p = self.px
        w, h = root.winfo_screenwidth(), root.winfo_screenheight()
        width, height = min(p(1080), w - 40), min(p(740), h - 88)
        root.title("Agile PLM 助手")
        root.configure(bg=BG)
        root.geometry(f"{width}x{height}+{(w-width)//2}+{max(0,(h-height)//2-16)}")
        root.minsize(min(width, p(820)), min(height, p(530)))
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.option_add("*Font", (FACE, 10))
        root.option_add("*TCombobox*Listbox.font", (FACE, 10))
        self.styles()
        self.header()
        self.panel = tk.Frame(root, bg="white", padx=p(20), pady=p(13))
        self.panel.pack(fill="x", padx=p(22), pady=(p(16), p(12)))
        self.footer = tk.Label(root, bg=BG, fg=MUTED, anchor="w", padx=p(24), pady=p(9))
        self.footer.pack(side="bottom", fill="x")
        self.results_panel()
        self.switch("查料号")
        for key, value in self.fields.items():
            value.trace_add("write", lambda *_, k=key: self.edited(k))
        self.query.trace_add("write", lambda *_: self.render_rows())
        root.bind("<Escape>", lambda _: self.cancel())
        root.bind("<Control-f>", lambda _: self.filter_box.focus_set())

    def px(self, value):
        return round(value * self.dpi)

    def styles(self):
        p = self.px
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", font=(FACE, 10), background="white", foreground=INK)
        style.configure("TButton", padding=(p(12), p(7)), bordercolor=LINE, focuscolor=TEAL,
                        lightcolor="white", darkcolor="white", width=0)
        style.map("TButton", background=[("active", "#e9f4f4")])
        style.configure("Run.TButton", background=TEAL, foreground="white", bordercolor=TEAL,
                        lightcolor=TEAL, darkcolor=TEAL, font=(FACE, 10, "bold"))
        style.map("Run.TButton", background=[("disabled", "#789695"), ("active", "#005e58")],
                  foreground=[("disabled", "white")])
        for typ in ("TEntry", "TCombobox"):
            style.configure(typ, padding=p(7), bordercolor="#b9ccd8", fieldbackground="white")
            style.map(typ, bordercolor=[("focus", TEAL)])
        style.configure("Treeview", rowheight=p(35), borderwidth=0, background="white",
                        fieldbackground="white")
        style.configure("Treeview.Heading", font=(FACE, 10, "bold"), background="#e7eff4",
                        foreground=INK, padding=p(7), relief="flat")
        style.map("Treeview", background=[("selected", "#c8ede8")],
                  foreground=[("selected", "#084942")])
        style.configure("Horizontal.TProgressbar", background=TEAL, troughcolor="#d8eeea", borderwidth=0)

    def header(self):
        p = self.px
        bar = tk.Frame(self.root, bg=NAVY, padx=p(22), pady=p(13))
        bar.pack(fill="x")
        logo = tk.Canvas(bar, width=p(35), height=p(35), bg=NAVY, highlightthickness=0)
        logo.pack(side="left")
        for offset, color in [(12, "#369b9d"), (6, "#54ccbd"), (0, "#aff5e7")]:
            logo.create_polygon(*(p(v + (offset if i % 2 else 0)) for i, v in
                                  enumerate((1, 10, 17, 2, 33, 10, 17, 18))), fill=color, outline=NAVY)
        tk.Label(bar, text="Agile PLM 助手", bg=NAVY, fg="white",
                 font=(FACE, 15, "bold")).pack(side="left", padx=p(10))
        self.connect = ttk.Button(bar, text="连接 Edge", command=self.reconnect)
        self.connect.pack(side="right")
        self.connection = tk.Label(bar, text="●  尚未连接", bg=NAVY, fg="#dae7ef")
        self.connection.pack(side="right", padx=p(15))
        nav = tk.Frame(self.root, bg="white", padx=p(22))
        nav.pack(fill="x")
        self.tabs = {}
        for key, (name, _, _) in MODES.items():
            button = tk.Button(nav, text=name, relief="flat", bd=0, bg="white", fg=MUTED,
                               font=(FACE, 10, "bold"), cursor="hand2", activebackground="#dcf3ef",
                               activeforeground=TEAL, padx=p(15), pady=p(11),
                               command=lambda k=key: self.switch(k))
            button.pack(side="left", fill="y")
            self.tabs[key] = button

    def results_panel(self):
        p = self.px
        area = tk.Frame(self.root, bg="white", padx=p(18), pady=p(12))
        area.pack(fill="both", expand=True, padx=p(22))
        line = tk.Frame(area, bg="white")
        line.pack(fill="x")
        self.caption = tk.Label(line, text="查询结果", bg="white", fg=INK, font=(FACE, 12, "bold"))
        self.caption.pack(side="left")
        self.counter = tk.Label(line, text="", bg="white", fg=MUTED)
        self.counter.pack(side="left", padx=p(8))
        self.open_preview = ttk.Button(line, text="打开预览", command=self.show_preview)
        self.copy_button = ttk.Button(line, text="复制结果", command=self.copy)
        self.copy_button.pack(side="right")
        self.filter_box = ttk.Entry(line, textvariable=self.query, width=18)
        self.filter_box.pack(side="right", padx=(p(6), p(12)))
        tk.Label(line, text="筛选", bg="white", fg=MUTED).pack(side="right")
        self.message = tk.Label(area, anchor="w", justify="left", bg="white", fg=MUTED)
        self.message.pack(fill="x", pady=p(8))
        area.bind("<Configure>", lambda e: self.message.configure(wraplength=max(160, e.width-p(42))))
        self.progress = ttk.Progressbar(area, mode="indeterminate")
        grid = tk.Frame(area, bg="white")
        grid.pack(fill="both", expand=True)
        self.grid = grid
        self.table = ttk.Treeview(grid, show="headings", selectmode="extended", height=4)
        vertical = ttk.Scrollbar(grid, command=self.table.yview)
        horizontal = ttk.Scrollbar(grid, command=self.table.xview, orient="horizontal")
        self.table.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        grid.columnconfigure(0, weight=1)
        grid.rowconfigure(0, weight=1)
        self.table.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        self.table.tag_configure("alternate", background="#f5f8fb")
        self.table.tag_configure("attention", foreground=WARNING)
        self.table.bind("<<TreeviewSelect>>", lambda _: self.copy_button.configure(
            text="复制选中" if self.table.selection() else "复制结果"))
        self.table.bind("<Control-c>", lambda _: self.copy())
        self.table.bind("<Return>", lambda _: self.details())
        self.table.bind("<Double-1>", lambda e: self.details() if self.table.identify_row(e.y) else None)
        self.empty = tk.Label(grid, bg="white", fg=MUTED, justify="center", font=(FACE, 11))

    def switch(self, mode):
        if self.task or self.mode == mode:
            return
        self.mode = mode
        for key, tab in self.tabs.items():
            tab.configure(bg="#def3ef" if key == mode else "white", fg=TEAL if key == mode else MUTED)
        for w in self.panel.winfo_children():
            w.destroy()
        p = self.px
        _, label, hint = MODES[mode]
        self.inputs = {}
        form = tk.Frame(self.panel, bg="white")
        form.pack(fill="x")
        form.columnconfigure(0, weight=1)
        self.submit = ttk.Button(form, text=label, style="Run.TButton", command=self.start)
        self.submit.grid(row=1, column=4, sticky="se")
        self.browse = None

        def field(key, name, col, width=20):
            tk.Label(form, text=name, bg="white", fg=INK).grid(row=0, column=col, sticky="w", pady=(0, p(4)))
            attrs = dict(textvariable=self.fields[key], width=width, font=(FACE, 10))
            if key.startswith("revision"):
                widget = ttk.Combobox(form, values=self.choices, **attrs)
            else:
                widget = ttk.Entry(form, **attrs)
            widget.grid(row=1, column=col, sticky="ew", padx=(0, p(12)))
            widget.bind("<Return>", lambda _: self.start())
            self.inputs[key] = widget

        if mode in LOCAL:
            field("folder", "图纸文件夹", 0, 12)
            self.browse = ttk.Button(form, text="选择文件夹", command=self.choose_folder)
            self.browse.grid(row=1, column=1, padx=(0, p(12)))
            if mode == "预览上传":
                field("change_number", "变更单号", 2, 14)
                field("drawing_numbers", "图纸号", 3, 16)
        else:
            field("item_number", "料号", 0, 14)
            if mode == "比较":
                field("revision_a", "原版本", 1, 18)
                field("revision_b", "新版本", 2, 18)
            elif mode != "查料号":
                field("revision", "修订版（可选）", 1, 25)
        tk.Label(self.panel, text=hint, bg="white", fg=MUTED, anchor="w", justify="left",
                 wraplength=p(750)).pack(fill="x", pady=(p(8), 0))
        self.reset()
        next(iter(self.inputs.values())).focus_set()

    def reset(self):
        self.report = self.preview = None
        self.query.set("")
        self.table.configure(columns=())
        self.open_preview.pack_forget()
        self.caption.configure(text="检查结果" if self.mode in LOCAL else "查询结果")
        self.message.configure(text="", fg=MUTED)
        self.empty.configure(text="请选择文件夹，或粘贴路径后按回车" if self.mode in LOCAL else
                             "输入料号后按回车即可查询" if self.mode != "比较" else "输入料号和两个版本，查看附件变化")
        self.empty.place(relx=.5, rely=.5, anchor="center")
        self.footer.configure(text="仅在本机处理文件  ·  不会提交到 Agile" if self.mode in LOCAL else
                              "只读查询  ·  查询时请保持专用 Edge 打开，避免手动切换版本")

    def choose_folder(self):
        path = filedialog.askdirectory(parent=self.root, title="选择图纸文件夹", mustexist=True)
        if path:
            self.fields["folder"].set(str(Path(path)))
            self.inputs["folder"].xview_moveto(1)

    def edited(self, key):
        if key == "item_number":
            self.choices = ()
            for name in ("revision_a", "revision_b", "revision"):
                self.fields[name].set("")
                if name in self.inputs:
                    self.inputs[name].configure(values=())
        if key in self.inputs and self.report is not None:
            self.reset()

    def arguments(self):
        args = {k: self.fields[k].get().strip() for k in self.inputs}
        if "drawing_numbers" in args:
            args["drawing_numbers"] = list(dict.fromkeys(filter(None, re.split(r"[\s,，、;；]+", args["drawing_numbers"]))))
        required = {"folder": "请选择图纸文件夹。", "change_number": "请输入变更单号。",
                    "drawing_numbers": "请输入至少一个图纸号。", "item_number": "请先输入要查询的料号。",
                    "revision_a": "请选择或输入原版本。", "revision_b": "请选择或输入新版本。"}
        for key, value in args.items():
            if key in required and not value:
                self.inputs[key].focus_set()
                raise ValueError(required[key])
        if self.mode == "比较" and args["revision_a"].casefold() == args["revision_b"].casefold():
            self.inputs["revision_b"].focus_set()
            raise ValueError("原版本与新版本相同，请选择两个不同的版本。")
        return args

    def start(self):
        if self.task:
            return
        try:
            args = self.arguments()
        except ValueError as exc:
            self.message.configure(text=str(exc), fg=ERROR)
            return
        self.reset()
        self.begin(self.mode, args)

    def reconnect(self):
        if not self.task:
            self.reset()
            self.connection.configure(text="●  正在连接", fg="#dae7ef")
            self.begin("重新连接", {})

    def begin(self, command, args):
        self.started = time.monotonic()
        self.busy(True)
        self.task = asyncio.create_task(self.perform(command, args))
        self.tick()

    def tick(self):
        if not self.task or self.closed:
            return
        seconds = int(time.monotonic() - self.started)
        self.footer.configure(text=f"已等待 {seconds} 秒  ·  按 Esc 停止本次操作，不会关闭 Edge")
        self.timer = self.root.after(500, self.tick)

    def busy(self, active):
        state = "disabled" if active else "normal"
        for widget in [*self.tabs.values(), *self.inputs.values(), self.connect, self.browse]:
            if widget:
                widget.configure(state=state)
        if active:
            self.progress.pack(fill="x", before=self.grid, pady=(0, self.px(6)))
            self.progress.start(18)
            self.submit.configure(text="停止", command=self.cancel, style="TButton")
        else:
            self.progress.stop()
            self.progress.pack_forget()
            self.submit.configure(text=MODES[self.mode][1], command=self.start, style="Run.TButton")

    def cancel(self):
        if self.task:
            # 同一轮窗口事件里点“查询”后立即停止，也要先进入 perform 的清理逻辑。
            asyncio.get_running_loop().call_soon(self.task.cancel)

    async def perform(self, command, args):
        def notify(message):
            self.message.configure(text=message, fg=TEAL)

        connecting = command == "重新连接"
        try:
            notify("正在打开或连接专用 Edge…" if connecting else
                   "正在检查本地文件…" if command in LOCAL else "正在连接 Agile，定位料号…")
            if not connecting:
                self.empty.configure(text="正在处理，请稍候…")
            data = await self.action(command, args, notify)
            if command not in LOCAL:
                logged_in = data.get("logged_in", True)
                self.connection.configure(text="●  已连接 Agile" if logged_in else "●  等待登录",
                                          fg="#83ead6" if logged_in else "#ffda91")
            if connecting:
                self.message.configure(text=data["for_user"], fg=TEAL if logged_in else WARNING)
            else:
                self.display(data)
        except asyncio.CancelledError:
            self.message.configure(text="已停止本次操作。可以修改输入后重试。", fg=MUTED)
            if connecting:
                self.connection.configure(text="●  连接已停止", fg="#dae7ef")
        except Exception as exc:
            if command not in LOCAL:
                self.connection.configure(text="●  请检查 Edge", fg="#ffda91")
            self.message.configure(text=self.explain(exc), fg=ERROR)
        finally:
            self.root.after_cancel(self.timer)
            self.task = None
            self.busy(False)
            if not connecting and not self.report:
                self.empty.configure(text="输入已保留，按回车重试")
            if not self.report:
                next(iter(self.inputs.values())).focus_set()
            self.footer.configure(text=f"本次耗时 {time.monotonic() - self.started:.1f} 秒  ·  " +
                                  ("双击行查看详情，Ctrl + F 筛选，Ctrl + C 复制" if self.report and self.report.rows
                                   else "仅在本机处理文件" if self.mode in LOCAL else "只读查询，保持专用 Edge 打开"))

    def display(self, data):
        report = make_report(data, self.translate)
        if "revisions" in data:
            self.choices = tuple(r["revision"] for r in data["revisions"])
        self.report = report
        self.preview = data.get("preview_file")
        if self.preview:
            self.open_preview.pack(side="right", padx=self.px(6))
        self.message.configure(text="\n".join(filter(None, (report.summary, report.notice))),
                               fg=WARNING if report.notice and not self.preview else INK)
        columns = [f"c{i}" for i in range(len(report.headers))]
        self.table.configure(columns=columns)
        for column, header in zip(columns, report.headers):
            width = 340 if header in ("附件文件名", "文件或待处理事项", "内容") else 150
            self.table.heading(column, text=header, anchor="w")
            self.table.column(column, width=self.px(width), minwidth=self.px(width*.8), anchor="w")
        self.render_rows()

    def render_rows(self):
        items = self.table.get_children()
        if items:
            self.table.delete(*items)
        term = self.query.get().strip().casefold()
        rows = self.report.rows if self.report else []
        count = 0
        for index, row in enumerate(rows):
            if term and not any(term in cell.casefold() for cell in row):
                continue
            tags = ["alternate"] if count % 2 else []
            if {"读取失败", "未读全", "数量待核对", "文字提取·未核对", "待处理", "版本待核对", "未识别"}.intersection(row):
                tags.append("attention")
            self.table.insert("", "end", iid=str(index), values=row, tags=tags)
            count += 1
        self.counter.configure(text=(f"{count} / {len(rows)} 行" if term else f"{count} 行") if rows else "")
        self.filter_box.configure(state="normal" if rows else "disabled")
        self.copy_button.configure(state="normal" if count else "disabled", text="复制结果")
        if count:
            self.empty.place_forget()
        elif self.report:
            self.empty.configure(text="没有匹配的行，请修改筛选词" if term else "没有可显示的明细，请查看上方说明")
            self.empty.place(relx=.5, rely=.5, anchor="center")

    def copy(self):
        ids = self.table.selection() or self.table.get_children()
        if not self.report or not ids:
            return
        lines = [self.report.headers, *(self.report.rows[int(i)] for i in ids)]
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append("\n".join("\t".join(row) for row in lines))
            self.footer.configure(text=f"已复制表头和 {len(ids)} 行数据，可粘贴到表格中。")
        except tk.TclError:
            self.footer.configure(text="剪贴板正在使用，请稍后重试。")

    def details(self):
        if not self.report or not self.table.selection():
            return
        row = self.report.rows[int(self.table.selection()[0])]
        popup = tk.Toplevel(self.root)
        popup.title("行详情")
        popup.transient(self.root)
        popup.bind("<Escape>", lambda _: popup.destroy())
        body = tk.Text(popup, wrap="word", font=(FACE, 11), width=56, height=16, padx=16, pady=12,
                       bg="white", fg=INK, relief="flat")
        scroll = ttk.Scrollbar(popup, command=body.yview)
        body.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        body.pack(fill="both", expand=True)
        for key, value in zip(self.report.headers, row):
            body.insert("end", key + "\n", "heading")
            body.insert("end", (value or "—") + "\n\n")
        body.tag_configure("heading", foreground=TEAL, font=(FACE, 10, "bold"))
        body.configure(state="disabled")
        body.focus_set()

    def show_preview(self):
        path = Path(self.preview).resolve()
        if path.suffix.lower() != ".html" or not path.is_file():
            self.footer.configure(text="找不到预览文件，请重新生成。")
            return
        try:
            if webbrowser.open(path.as_uri()):
                return
        except (OSError, webbrowser.Error):
            pass
        self.footer.configure(text=f"未能打开浏览器，可手动打开 {path}")

    def close(self):
        self.closed = True
        self.cancel()


async def run(root, action, explain, translate):
    window = Desktop(root, action, explain, translate)
    window.reconnect()
    try:
        # 在同一线程调度窗口事件与 Playwright，文件扫描和校验由后台线程完成。
        while not window.closed:
            root.update()
            await asyncio.sleep(.02)
        if window.task:
            await asyncio.gather(window.task, return_exceptions=True)
    finally:
        root.destroy()


def launch(action, explain, translate=str):
    try:
        root = tk.Tk()
    except tk.TclError:
        print("无法打开图形窗口，请双击 verify_agile.cmd 使用文字查询。")
        return 1
    asyncio.run(run(root, action, explain, translate))
    return 0
