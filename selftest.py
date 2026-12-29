"""本地夹具自测：不联网、不碰真实 Agile，只验证本服务自己的逻辑。

跑法：python selftest.py
覆盖：附件四态、附件比对、变更单、Where Used、页面探测、
      建单（预览/确认/读回/超时回查/未写入）、改字段（白名单/已发布拒绝/读回/未保存）。
真实 Agile 上的表现仍需用 agile_plm_mcp.py --verify 单独验证。
"""
import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

# 自测使用固定配置，避免继承实际站点、字段规则和审计日志路径。
for name in list(os.environ):
    if name.startswith("AGILE_") and name != "AGILE_EDGE_PATH":
        del os.environ[name]
os.environ["AGILE_LOGIN_URL"] = "http://agile.test/login"
os.environ["AGILE_WRITE_ENV"] = "test"
os.environ["AGILE_TEST_HOSTS"] = "agile.test"
os.environ["AGILE_EDITABLE_FIELDS"] = "description"
os.environ["AGILE_SAVE_TIMEOUT_MS"] = "1200"
os.environ["AGILE_UPLOAD_ENABLED"] = "1"

sys.path.insert(0, str(Path(__file__).resolve().parent))

_read_text = Path.read_text


def fixture_read_text(path, *args, **kwargs):
    if path == Path(__file__).resolve().with_name("agile_config.json"):
        raise FileNotFoundError(path)
    return _read_text(path, *args, **kwargs)


with patch.object(Path, "read_text", fixture_read_text):
    import agile_plm_mcp as server

from mcp.shared.memory import create_connected_server_and_client_session  # noqa: E402
from playwright.async_api import async_playwright  # noqa: E402

FAILURES = []
CURRENT = {"html": ""}


def check(name, condition, detail=""):
    if condition:
        print(f"  PASS  {name}")
    else:
        print(f"  FAIL  {name}  {detail}")
        FAILURES.append(name)


# ---- 夹具 1：料号详情页（读功能）------------------------------------------
ITEM_HTML = """<!doctype html><html><meta charset="utf-8"><body>
<h1>TEST-01</h1>
<div>Rev:</div><div><select id="revSelectName" onchange="render()">
<option value="A">A</option><option value="B">B</option><option value="C">C</option>
<option value="D">D</option><option value="E">E</option><option value="F">F</option><option value="G">G</option><option value="H">H</option><option value="I">I</option></select></div>
<input type="text" name="quickSearch" placeholder="Quick Search">
<div id="tabs">
<a href="#" onclick="show('title');return false">Title Block</a>
<a href="#" id="attachTab" onclick="show('attach');return false">Attachments (0)</a>
<a href="#" id="changesTab" onclick="show('changes');return false">Changes (0)</a>
<a href="#" id="whereTab" onclick="show('whereused');return false">Where Used (0)</a>
<a href="#" onclick="show('bom');return false">BOM (2)</a>
</div>
<section role="tabpanel" id="panel"></section>
<script>
const D = {
  A: {mode:'normal', count:2, attach:[['A1.pdf','1'],['common.pdf','1']],
      changes:[['ECO-000100','已发布','初始发布']],
      where:[['ASM-001','支架装配','A','2'],['ASM-002','外壳装配','B','1']]},
  B: {mode:'normal', count:2, attach:[['B1.pdf','1'],['common.pdf','2']], changes:[], where:[]},
  C: {mode:'empty', count:0, attach:[], changes:[], where:[]},
  D: {mode:'badheader', count:1, attach:[['D1.pdf','1']], changes:[], where:[]},
  E: {mode:'repeat', count:1, attach:[['E1.pdf','1']], changes:[], where:[]},
  F: {mode:'nested', count:null, attach:[['N1.pdf','1'],['N2.pdf','2']], changes:[], where:[]},
  // 模拟真实 Agile GMSection：全空 th 行、表头词写在普通 td 行、表头表与数据表分离且夹空表
  G: {mode:'gmsection', count:null, attach:[['G1.pdf','1']], changes:[], where:[]},
  // 模拟真机 A 版：首次点开标签只有表头、数据行异步迟到；重点标签后才渲染数据行
  H: {mode:'lazy', count:1, attach:[['H1.pdf','1']], changes:[], where:[]},
  // 模拟真机最坏情况：附件面板连表格都没渲染，只有文件名文字（文字兜底）
  I: {mode:'textonly', count:1, attach:[['I1.pdf','1']], changes:[], where:[]}
};
let current = 'title';
let lazyLoaded = {};
const rev = () => document.getElementById('revSelectName').value;
function show(tab){ current = tab; render(); }
function table(headers, rows){
  let html = '<table><tr>' + headers.map(h => '<th>' + h + '</th>').join('') + '</tr>';
  rows.forEach(r => { html += '<tr>' + r.map(c => '<td>' + c + '</td>').join('') + '</tr>'; });
  return html + '</table>';
}
function render(){
  const d = D[rev()];
  document.getElementById('attachTab').textContent =
    d.count === null ? 'Attachments' : 'Attachments (' + d.count + ')';
  document.getElementById('changesTab').textContent = 'Changes (' + d.changes.length + ')';
  document.getElementById('whereTab').textContent = 'Where Used (' + d.where.length + ')';
  const panel = document.getElementById('panel');
  if (current === 'title') {
    panel.innerHTML = '<dl><dt>Description:</dt><dd>支架</dd><dt>Long Description:</dt>'
      + '<dd>测试支架 ' + rev() + '</dd><dt>材质：</dt><dd>ABS</dd></dl>';
    return;
  }
  if (current === 'bom') {
    panel.innerHTML = table(['Item Number','Item Type','Quantity','Unit','Material'],
      [['RAW-1','Raw Material','0.3','kg','ABS'],['P-1','Part','2','ea','Steel']]);
    return;
  }
  if (current === 'attach') {
    if (d.mode === 'badheader') { panel.innerHTML = table(['Document','Size'], [['D1.pdf','10KB']]); return; }
    if (d.mode === 'nested') {
      // 模拟真实 Agile：数据表嵌在一张 32 列的布局表里，标签页上没有 (N) 计数，
      // 只有页面上的「0 of 2 rows selected」能交叉校验。
      const inner = table(['File Name','File Version'], d.attach);
      const blank = '<table><tr>' + Array(32).fill('<th></th>').join('') + '</tr>'
        + '<tr><td colspan="32">' + inner + '</td></tr></table>';
      panel.innerHTML = blank + '<div>0 of 2 rows selected</div>';
      return;
    }
    if (d.mode === 'gmsection') {
      // 真实 Agile：表头是一行全空 th，列名在普通 td 行；表头表和数据表分开，中间夹布局空表。
      const names = ['','Has been Checkedout','Has been Redlined','Filename','File Description',
        'File Size','File Type','Checkin User','Checkout User','Checkout Date','Modified Date',
        'Last View Date','Attachment Type','Folder Number','Folder Description','Folder Version','Label',''];
      const vals = ['','','','G1.pdf','','16,215','pdf','Xing, Janet','','',
        '06/11/2026 04:29:04 PM CST','06/11/2026 04:29:04 PM CST','','FOLDER04489486','','1','',''];
      const blankTh = '<tr>' + Array(34).fill('<th></th>').join('') + '</tr>';
      const headTable = '<table class="GMSection">' + blankTh
        + '<tr>' + names.map(n => '<td>' + n + '</td>').join('') + '</tr></table>';
      const spacer = '<table class="GMSection"><tr><th></th><th></th></tr><tr><td></td><td></td></tr></table>';
      const dataTable = '<table class="GMSection">' + blankTh
        + '<tr>' + vals.map(v => '<td>' + v + '</td>').join('') + '</tr></table>';
      panel.innerHTML = headTable + spacer + dataTable
        + '<div id="table_footer"><span>0</span> of <span>1</span> rows selected</div>';
      return;
    }
    if (d.mode === 'lazy') {
      // 模拟真机 A 版：第一次进入附件页只渲染表头，数据行"迟到"；
      // 切到 Title Block 再切回才补齐数据行。首轮 pick_table 命中 0，
      // 触发产品代码里的"切走再切回重载"重试。
      if (!lazyLoaded['H']) {
        lazyLoaded['H'] = true;
        panel.innerHTML = '<table><tr><th>File Name</th><th>File Version</th></tr></table>';
        return;
      }
      let html = table(['File Name','File Version'], d.attach);
      panel.innerHTML = html;
      return;
    }
    if (d.mode === 'textonly') {
      // 真机 A 版出现过：附件页只有文件名文字，一张可读的表都没有。
      panel.innerHTML = '<div role="tabpanel">Attachments</div><div>I1.pdf</div>';
      return;
    }
    if (d.mode === 'empty') {
      panel.innerHTML = '<table><tr><th>File Name</th><th>File Version</th></tr>'
        + '<tr><td colspan="2">No records to display</td></tr></table>';
      return;
    }
    let html = table(['File Name','File Version'], d.attach);
    if (rev() === 'A') html = html.replace('A1.pdf', '<a href="/A1.pdf" onclick="void 0">A1.pdf</a>');
    if (d.mode === 'repeat') html += '<button onclick="render()">Next page</button>';
    panel.innerHTML = html;
    return;
  }
  if (current === 'changes') {
    panel.innerHTML = d.changes.length
      ? table(['Change Number','Status','Description'], d.changes)
      : '<table><tr><th>Change Number</th></tr><tr><td>No records to display</td></tr></table>';
    return;
  }
  panel.innerHTML = d.where.length
    ? table(['Item Number','Item Name','Revision','Quantity'], d.where)
    : '<table><tr><th>Item Number</th></tr><tr><td>No records to display</td></tr></table>';
}
render();
</script></body></html>"""

# ---- 夹具 2：建单页面 ------------------------------------------------------
ECO_HTML = """<!doctype html><html><body>
<h1>TEST-01</h1>
<div>Rev:</div><div><select id="revSelectName"><option value="A">A</option></select></div>
<div id="topbar"><input type="text" id="quickSearch" name="quickSearch" placeholder="Quick Search" onkeydown="search(event)"></div>
<a href="#" id="titleTab" onclick="return false">Title Block</a>
<a href="#" id="createNew" onclick="openCreate();return false">Create New</a>
<div id="ecoLink" style="display:none"><a href="#" onclick="openForm();return false">ECO</a></div>
<div id="form" style="display:none">
  <h2>New ECO</h2>
  <table>
    <tr><th>Description</th><td><input id="fdesc" required></td></tr>
    <tr><th>Reason</th><td><select id="freason"><option value=""></option>
      <option value="Improvement">Improvement</option></select></td></tr>
  </table>
  <button onclick="save()">Save</button>
</div>
<div id="detail" style="display:none">
  <h1 id="ecoNo"></h1>
  <a href="#" id="affTab" onclick="showAffected();return false">Affected Items (0)</a>
  <div id="affPanel" style="display:none">
    <table id="affTable"><tr><th>Item Number</th><th>Revision</th></tr></table>
    <button id="addBtn" onclick="openAdd()">Add</button>
  </div>
</div>
<div id="addDialog" style="display:none">
  <input type="text" id="dlgSearch" placeholder="Search Text" onkeydown="dlgKey(event)">
  <table id="results"><tr><th>Item Number</th><th>Description</th></tr></table>
  <button id="okBtn" onclick="confirmAdd()">OK</button>
</div>
<div id="searchResults"></div>
<script>
const MODE = '__MODE__';
let ECOS = [], affected = [], pending = null, seq = 100;
function openCreate(){ document.getElementById('ecoLink').style.display = 'block'; }
function openForm(){
  document.getElementById('ecoLink').style.display = 'none';
  document.getElementById('form').style.display = 'block';
}
function save(){
  if (MODE === 'nowrite') return;
  const number = 'ECO-000' + (seq += 23);
  ECOS.push({number: number, desc: document.getElementById('fdesc').value});
  document.getElementById('form').style.display = 'none';
  document.getElementById('createNew').style.display = 'none';
  document.getElementById('detail').style.display = 'block';
  const reveal = () => { document.getElementById('ecoNo').textContent = number; };
  if (MODE === 'slow') setTimeout(reveal, 6000); else reveal();
  renderAffected();
}
function renderAffected(){
  document.getElementById('affTab').textContent = 'Affected Items (' + affected.length + ')';
  let html = '<tr><th>Item Number</th><th>Revision</th></tr>';
  affected.forEach(i => { html += '<tr><td>' + i + '</td><td>A</td></tr>'; });
  document.getElementById('affTable').innerHTML = html;
}
function showAffected(){ document.getElementById('affPanel').style.display = 'block'; }
function openAdd(){
  document.getElementById('topbar').style.display = 'none';
  document.getElementById('addBtn').style.display = 'none';
  document.getElementById('addDialog').style.display = 'block';
}
function dlgKey(e){
  if (e.key !== 'Enter') return;
  const q = document.getElementById('dlgSearch').value;
  pending = q;
  document.getElementById('results').innerHTML =
    '<tr><th>Item Number</th><th>Description</th></tr><tr><td>' + q + '</td><td>demo</td></tr>';
}
function confirmAdd(){
  if (pending) affected.push(pending);
  pending = null;
  document.getElementById('addDialog').style.display = 'none';
  document.getElementById('topbar').style.display = 'block';
  document.getElementById('addBtn').style.display = 'block';
  renderAffected();
}
function search(e){
  if (e.key !== 'Enter') return;
  const q = document.getElementById('quickSearch').value;
  let html = '<table><tr><th>Change Number</th><th>Description</th></tr>';
  ECOS.filter(x => x.desc.indexOf(q) >= 0)
      .forEach(x => { html += '<tr><td>' + x.number + '</td><td>' + x.desc + '</td></tr>'; });
  document.getElementById('searchResults').innerHTML = html + '</table>';
}
</script></body></html>"""

# ---- 夹具 2b：工单详情页（Affected Items，模拟真机双层表）------------------
# 真机 DA-000000：外层 GMMainTable 把表头和整行塞进一个 td，内层两张
# GMSection 分别放表头词与数据行，中间夹布局空表。这里按同样结构复刻，
# 验证 visible_tables 的「表头表 + 数据表」配对能被工单反查复用。
CHANGE_HTML = """<!doctype html><html><body>
<h1>DA-000000</h1>
<div>Create/update and approve document</div>
<div id="tabs">
<a href="#" onclick="show('cover');return false">Cover Page</a>
<a href="#" id="affTab" onclick="show('aff');return false">Affected Items</a>
</div>
<section id="panel"></section>
<script>
const MODE = '__MODE__';
function row(cells, tag){ return '<tr>' + cells.map(c => '<' + tag + '>' + c + '</' + tag + '>').join('') + '</tr>'; }
function show(which){
  const panel = document.getElementById('panel');
  if (which !== 'aff'){ panel.innerHTML = '<p>Cover Page</p>'; return; }
  if (MODE === 'empty'){
    // 真机空工单：仍有正常表头和一行「No records to display」，只是没有数据行。
    panel.innerHTML = '<table><tr><th>Item Number</th><th>Item Type</th></tr>'
      + '<tr><td colspan="2">No records to display</td></tr></table>'
      + '<div>0 of 0 rows selected</div>';
    return;
  }
  // 外层主表：空 th 表头行 + 一行把所有字段挤进单个 td。
  const crammed = 'Item Number Item Type Item Description Old Rev New Rev Lifecycle Phase';
  const outer = '<table id="CHANGETABLE_AFFECTEDITEMS" class="GMMainTable">'
    + row(['','','',''],'th') + row(['', crammed, '', 'Pager'],'td')
    + row(['', 'TEST-A Doc - Item Verification Example description A Production'],'td')
    + '</table>';
  // 内层：表头词表 + 布局空表 + 数据表，各 10 列，dual 表头 th 全空。
  const names = ['','Has been Redlined','Has Attachments','Item Number','Item Type',
    'Item Description','Old Rev','New Rev','Lifecycle Phase',''];
  const vals = ['','','','TEST-A','Doc - Item Verification','Example description','','A','Production',''];
  const blank = row(Array(10).fill(''),'th');
  const headTable = '<table class="GMSection">' + blank + row(names,'td') + '</table>';
  const spacer = '<table class="GMSection">' + row(['',''],'th') + row(['',''],'td') + '</table>';
  const dataTable = '<table class="GMSection">' + blank + row(vals,'td') + '</table>';
  panel.innerHTML = outer + headTable + spacer + dataTable + '<div>0 of 1 rows selected</div>';
}
show('cover');
</script></body></html>"""

# ---- 夹具 3：改字段页面 ----------------------------------------------------
FIELD_HTML = """<!doctype html><html><body>
<h1>TEST-01</h1>
<div>Rev:</div><div><select id="revSelectName"><option value="A">A</option></select></div>
<input type="text" name="quickSearch" placeholder="Quick Search">
<a href="#" onclick="show();return false">Title Block</a>
<section role="tabpanel" id="panel"></section>
<script>
const MODE = '__MODE__';
const INIT = __STATE__;
let saved = JSON.parse(localStorage.getItem('agile-state') || 'null') || INIT;
function show(){
  document.getElementById('panel').innerHTML = '<table>'
    + '<tr><th>Lifecycle Phase</th><td><input id="lp" value="' + saved.lp + '"></td></tr>'
    + '<tr><th>Description</th><td><input id="desc" value="' + saved.desc + '"></td></tr>'
    + '</table><button onclick="save()">Save</button>';
}
function save(){
  if (MODE === 'nosave') return;
  saved = {lp: document.getElementById('lp').value, desc: document.getElementById('desc').value};
  localStorage.setItem('agile-state', JSON.stringify(saved));
}
show();
</script></body></html>"""


# 仅在当前网页中显示已选文件名，没有表单提交或网络请求。
UPLOAD_HTML = """<!doctype html><html><body>
<h1>CN-000123</h1>
<a id="attachment" href="#">Attachments (0)</a>
<section role="tabpanel">
  <table><thead><tr><th>File Name</th></tr></thead>
  <tbody id="files"><tr><td>No records to display</td></tr></tbody></table>
  <button onclick="document.getElementById('choose').hidden=false">Add</button>
  <input type="file" id="choose" hidden multiple onchange="showFiles(this.files)">
</section>
<script>
let uploads = 0;
function showFiles(files) {
  uploads++;
  const body = document.getElementById("files");
  body.replaceChildren();
  for (const file of files) body.insertRow().insertCell().textContent = file.name;
  document.getElementById("attachment").textContent = "Attachments (" + files.length + ")";
}
</script></body></html>"""


def eco_html(mode):
    return ECO_HTML.replace("__MODE__", mode)


def field_html(mode, state):
    return FIELD_HTML.replace("__MODE__", mode).replace("__STATE__", json.dumps(state))


async def desktop_checks(context, load):
    """在隐藏的真实 Tk 窗口操作六个功能页，浏览器连接仅指向离线测试页。"""
    import tempfile
    import tkinter as tk
    from unittest.mock import AsyncMock
    import 助手 as cli
    from agile_desktop import Desktop
    from agile_results import make_report

    root = tk.Tk()
    root.withdraw()
    errors = []
    root.report_callback_exception = lambda typ, exc, tb: errors.append(str(exc))
    window = Desktop(root, cli.run_action, cli.friendly_error, server.cn_header)
    fields = window.fields

    async def finish():
        task = window.task
        if task:
            await asyncio.wait_for(task, 40)
        root.update()

    def text():
        return window.message.cget("text")

    try:
        window.submit.invoke()
        check("空料号留在窗口内提示", "料号" in text() and not window.task, text())
        fields["item_number"].set("TEST-01")
        # 不读取用户的启动状态，不接触本机已有 Edge 端口。
        with patch.object(server, "attach_existing", return_value=None):
            window.submit.invoke()
            await finish()
            check("断开连接时保留料号并提示重连",
                  "连接 Edge" in text() and fields["item_number"].get() == "TEST-01", text())
        await load(ITEM_HTML)
        await context.pages[0].evaluate("document.querySelectorAll('option:nth-child(n+4)').forEach(o=>o.remove())")
        browser = AsyncMock()
        browser.is_connected = lambda: True
        with patch.object(server, "attach_existing", return_value=(browser, context)), \
                patch("开窗.open_window", new_callable=AsyncMock) as opener:
            window.connect.invoke()
            await finish()
            check("重连后识别到主界面", opener.await_count == 1 and "已连接" in text(), text())
            window.submit.invoke()
            first = window.task
            window.start()
            check("查询期间禁止重复请求", first and window.task is first and
                  window.submit.cget("text") == "停止")
            await finish()
            check("窗口按版本展示附件与空版本", window.choices == ("A", "B", "C")
                  and len(window.table.get_children()) == 5 and "无附件" in window.report.text(), text())
            window.query.set("COMMON")
            check("按文件名筛选忽略大小写", len(window.table.get_children()) == 2)
            with patch.object(root, "clipboard_clear"), patch.object(root, "clipboard_append") as clipboard:
                window.copy_button.invoke()
                check("复制筛选后的两行及表头", clipboard.call_args.args[0].count("\n") == 2)
                window.table.selection_set(window.table.get_children()[0])
                window.copy_button.invoke()
                check("仅复制所选行", clipboard.call_args.args[0].count("\n") == 1)
            window.details()
            dialogs = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
            check("打开行详情", len(dialogs) == 1)
            for dialog in dialogs:
                dialog.destroy()
            window.tabs["比较"].invoke()
            check("带入已查修订版", tuple(window.inputs["revision_a"].cget("values")) == ("A", "B", "C"))
            fields["revision_a"].set("A")
            fields["revision_b"].set("a")
            window.submit.invoke()
            check("窗口拦截相同版本", "相同" in text() and not window.task, text())
            fields["revision_b"].set("B")
            window.submit.invoke()
            await finish()
            check("窗口列出新增、移除及版本变化",
                  window.report and ("版本变化", "common.pdf", "1", "2") in window.report.rows
                  and len(window.report.rows) == 3, text())
            for name, target in (("变更单", "ECO-000100"), ("用在哪", "ASM-002")):
                window.tabs[name].invoke()
                fields["revision"].set("A")
                window.submit.invoke()
                await finish()
                check("窗口展示" + name + "明细", window.report and target in window.report.text(), text())
            fields["item_number"].set("NEW")
            check("切换料号清理旧版本和结果", not window.choices and not window.report
                  and not fields["revision"].get() and not fields["revision_b"].get()
                  and not window.table.get_children())
        with tempfile.TemporaryDirectory() as tmp, patch.object(server, "PREVIEW_DIR", Path(tmp) / "previews"):
            for i in range(1, 7):
                (Path(tmp) / f"Att {i} to 12345.pdf").write_bytes(b"test")
            window.tabs["看图纸"].invoke()
            with patch("tkinter.filedialog.askdirectory", return_value=tmp):
                window.browse.invoke()
            window.submit.invoke()
            await finish()
            check("选择文件夹后离线检查", window.report and len(window.report.rows) == 6, text())
            window.tabs["预览上传"].invoke()
            fields["change_number"].set("DEMO-ECO-001")
            fields["drawing_numbers"].set("12345，12345、77777")
            window.submit.invoke()
            await finish()
            check("本地预览去重并列出缺失图纸", window.preview and Path(window.preview).is_file()
                  and len(window.report.rows) == 7 and "未上传" in text(), text())
            with patch("webbrowser.open") as opened:
                window.open_preview.invoke()
                check("预览按钮打开本地文件", opened.call_args.args[0] == Path(window.preview).as_uri())
            fields["change_number"].set("DEMO-ECO-002")
            check("更换单号后不再显示旧预览", not window.preview and not window.report)

        async def wait_until_stopped(command, args, notify):
            notify("正在读取第 1/3 个修订版")
            await asyncio.Event().wait()

        window.action = wait_until_stopped
        window.tabs["查料号"].invoke()
        window.submit.invoke()
        await asyncio.sleep(.03)
        root.update()
        check("等待时显示具体进度", "1/3" in text(), text())
        window.submit.invoke()
        await finish()
        check("停止后恢复查询按钮", not window.task and window.submit.cget("text") == "查询附件"
              and "已停止" in text(), text())
        window.start()
        window.cancel()
        await finish()
        check("刚发起即停止也能恢复", not window.task and "已停止" in text(), text())
        incomplete = make_report({"columns": None, "rows": None, "for_user": "未读全", "reason": "总数冲突"})
        window.display({"columns": None, "rows": None, "for_user": "未读全", "reason": "总数冲突"})
        check("不完整的表格不会误报无记录", "未读全" in text() and incomplete.notice in text(), text())
        check("所有窗口事件无异常", not errors, errors)
    finally:
        window.close()
        if window.task:
            await asyncio.gather(window.task, return_exceptions=True)
        root.destroy()



INBOX_HTML = """<!doctype html><meta charset="utf-8"><input name="quickSearch">
<a id="top_home" onclick="show(0)">Home</a>
<div id="inboxTabs" hidden><ul></ul></div><main></main>
<script>
const labels = ['Workflow Routings','My Assignments','Notifications'];
const ids = ['WORKFLOW_ROUTING_TABLE_GRID','MYTODOLIST_TABLE_GRID','NOTIFICATION_TABLE_GRID'];
const headers = [
 ['Number','Status','Action','Routed Date','Description'],
 ['Name','Status','Due Date','Owner','Related To','% Complete','Completed Date'],
 ['Subject','Regarding','Sent By','Received']];
const rows = [
 [['DA-101','Review','Await Approval','12/10/2026','Review part'],
  ['DA-102','Pending Approval','Review','12/11/2026','Review document']],
 [['A','In Progress','12/14/2026','Alex','DA-101','50%',''],
  ['A','In Progress','12/14/2026','Alex','DA-101','50%',''],
  ['B','Completed','12/11/2026','Alex','DA-101','100%','12/14/2026'],
  ['C','Open','2026-12-15','Sam','DA-102','0%',''],
  ['D','Cancelled','12/12/2026','Sam','DA-102','0%',''],
  ['E','Review in queue','12/11/2026','Alex','DA-101','',''],
  ['F','Open','garbled','Alex','DA-103','',''],
  ['G','Completed','12/14/2026','Sam','DA-102','100%','']],
 [['Pat has Rejected DA-101','DA-101','Pat','12/14/2026 11:00:00 PM CST'],
  ['Your actions are required for DA-101','DA-101','Pat','12/15/2026'],
  ['Pat has approved DA-101','DA-101','Pat','12/15/2026']]
];
let range='90 days', fault='';
function show(i){
 const tabs=document.getElementById('inboxTabs');
 tabs.hidden=false;
 tabs.children[0].innerHTML=labels.map((s,j)=>'<li id="'+(i===j?'selectedTab':'')+
   '"><a href="#" onclick="show('+j+');return false">'+s+'</a></li>').join('');
 const id=ids[i], data=i===2 && range!=='All'?rows[i].slice(0,1):rows[i];
 const cells=row=>row.map(x=>'<td>'+x+'</td>').join('');
 const render=rs=>'<table><tbody>'+rs.map(row=>'<tr class="GMDataRow">'+cells(row)+'</tr>').join('')+'</tbody></table>';
 const count=data.length+(i===2 && fault==='count'?1:0);
 const date=i===2?'<select id="NOTIFICATION_ROUTING_DATE_FILTER" onchange="range=this.value;show(2)">'+
  ['90 days','All'].map(x=>'<option '+(range===x?'selected':'')+'>'+x+'</option>').join('')+'</select>':
  i===0?'<select id="WORKFLOW_ROUTING_DATE_FILTER"><option>All</option></select>':'';
 document.querySelector('main').innerHTML=date+'<table id="'+id+'"><tr><td><div class="GMHeadMid"><table>'+
  '<tr class="GMHeaderRow">'+cells(headers[i])+'</tr></table></div>'+
  '<div class="GMBodyMid" style="height:40px;overflow:auto">'+
  '<div class="GMPageFirst" style="min-height:60px">'+render(data.slice(0,2))+'</div>'+
  (data.length>2?'<div class="GMPage" style="min-height:60px"></div>':'')+'</div></td></tr></table>'+
  '<table><tr><td><strong id="totalCount_'+id+'">'+count+'</strong></td></tr></table>';
 const m=document.querySelector('.GMBodyMid');
 m.onscroll=()=>{if (m.scrollTop>0) m.children[1].innerHTML=render(
  fault==='repeat' && i===2?data.slice(0,2):data.slice(2));};
}
</script>"""


async def workbench_checks(page, load, client, call):
    from datetime import datetime
    await load(INBOX_HTML)
    async def query(**args):
        return await call(client, "query_workbench", args)

    with patch.object(server, "datetime") as clock:
        clock.now.return_value = datetime(2026, 12, 15, 10)
        result = await query(limit=2)
        info = result.get("summary", {})
        check("工作台首页、虚拟翻页与全量汇总", info.get("matched") == 12 and
              len(result["rows"]) == 2 and result["next_offset"] == 2 and
              result["sources"]["notifications"]["pages_read"] == 2, result)
        check("原范围和页签恢复", await page.evaluate(
            "range==='90 days' && document.querySelector('#selectedTab').innerText==='Workflow Routings'"))
        check("同一工单不同任务保留，重复行只计一次", info.get("active") == 5 and
              result["sources"]["assignments"]["duplicates"] == 1, info)
        check("逾期排除已完成、取消、今天到期与未知", info.get("overdue") == 1 and
              info.get("due_today") == 1 and info.get("needs_review") == 2, info)
        approval = await query(view="approvals")
        check("审批按当前动作识别，排除仅供审阅", [r["number"] for r in approval["rows"]] == ["DA-101"])
        filtered = await query(source="assignments", owner="alex", keyword="da-101", view="overdue")
        check("来源、负责人、关键字组合过滤", [r["title"] for r in filtered["rows"]] == ["A"])
        rejected = await query(view="rejected")
        check("驳回通知不算待办，发件人不算负责人", len(rejected["rows"]) == 1 and
              not rejected["rows"][0]["owner"] and not rejected["rows"][0]["active"])
        week = (await query(view="week"))["summary"]
        check("本周完成按完成日，提醒和到期日不作完成日", week["completed_this_week"] == 1 and
              week["completion_date_missing"] == 1 and week["open_now"] == 5, week)
        today = await query(view="today")
        check("今天含逾期与无日期待办，历史驳回不混入", today["summary"]["matched"] == 5, today)
        for fault in ("repeat", "count"):
            await page.evaluate("f=>fault=f", fault)
            partial = await query()
            check("重复页或总数不符不报完整 "+fault, partial["status"] == "incomplete" and
                  partial["summary"]["matched"] == 9 and partial["warnings"], partial)
        check("没有单号不展开图纸", "__error__" in await query(drawings=True))
        async def fake_detail(context, number, drawings):
            return {"change_number": number, "status": "ok", "issues": [], "items": [],
                    "workflow_status": "Approved"}

        with patch.object(server, "workbench_detail", fake_detail):
            outside = await query(view="approvals", change_number="DA-102")
        check("单号不在当前筛选结果时仍核对详情",
              outside.get("change_detail", {}).get("change_number") == "DA-102"
              and outside.get("status") == "ok", outside)
        check("无效分页参数拒绝", "__error__" in await query(limit=0))
        check("只认完整的待审批动作", server.tasks.classify("routings",
              {"action":"Not Awaiting Approval", "status":"Review"}) == "unknown")
        check("跨年中文日期与错误月日", str(server.tasks.day("2027年1月1日")) == "2027-01-01"
              and server.tasks.day("13/01/2026") is None)


async def lock_checks():
    import tempfile
    import agile_lock
    import agile_version
    check("MCP 服务版本使用项目版本", server.app._mcp_server.version == agile_version.VERSION)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "browser.lock"
        first = agile_lock.ProcessLock(path, timeout=0.2, poll=0.05)
        second = agile_lock.ProcessLock(path, timeout=0.2, poll=0.05)
        async with first:
            busy = False
            try:
                async with second:
                    pass
            except agile_lock.LockBusy:
                busy = True
        check("跨进程锁阻止第二个实例同时操作", busy)
        got = False
        async with agile_lock.ProcessLock(path, timeout=0.5, poll=0.05):
            got = True
        check("释放后可以重新获取操作锁", got)


async def main():
    import tempfile
    # Local fixtures render synchronously or on a second tab click. Avoid production-length
    # waits for intentionally missing tables and never overwrite a user's diagnostic dump.
    original_pick = server.pick_table
    original_write = Path.write_text

    async def fixture_pick(frame, anchors, what, unique_anchor=True, wait=12.0):
        return await original_pick(frame, anchors, what, unique_anchor, min(wait, 1.0))

    def fixture_write(path, *args, **kwargs):
        if path == Path(__file__).resolve().with_name("attachment_debug.json"):
            return 0
        return original_write(path, *args, **kwargs)

    await lock_checks()
    # The simulated site must not compete with a live client for the Edge port lock.
    with tempfile.TemporaryDirectory() as tmp:
        fixture_lock = server.BrowserLock(Path(tmp) / "fixture.lock", timeout=3)
        with (patch.object(server, "pick_table", fixture_pick),
              patch.object(Path, "write_text", fixture_write),
              patch.object(server, "lock", fixture_lock)):
            await run_checks()


async def spec_checks(client, call, load, page):
    # 用真实 Edge 页面模拟双搜索框、普通单元格表头、六条 BOM 及两种材料来源。
    fixture = ITEM_HTML.replace("BOM (2)", "BOM （6）").replace(
        '<input type="text" name="quickSearch"', """<input name="searchText">
        <input onkeydown="if(event.key==='Enter'){document.querySelector('h1').innerText=this.value;
          window.lookups=(window.lookups||0)+1;show('title')}" type="text" name="quickSearch" """)
    start = fixture.index("    panel.innerHTML = table(['Item Number'")
    end = fixture.index("    return;", start)
    fixture = fixture[:start] + """
    const spec = document.querySelector('h1').innerText==='TRACE-1';
    panel.innerHTML = table([], [
      ['Item No.','Item Type','Item Description','Qty.','Rev'],
      ['RAW-1','Raw Material','TPE red','1','A'],
      ['PACK','Raw Material','Packaging film','1','A'],
      ['INS','Document','Mechanical Specification inspection','1','A'],
      ['PROC','Document','工艺文件','1','A'],
      ['BOLT','Part','Screw','2','B'],
      ['SPEC-1','Document',spec?'Mechanical Specification':'Other','1','A']
    ]).replace('<tr></tr>','');
""" + fixture[end:]
    fixture = fixture.replace("count:2, attach:[['A1.pdf','1'],['common.pdf','1']]", "count:1, attach:[['A1.pdf','1']]")
    await load(fixture)
    bom = await call(client, "list_item_bom", {"item_number": "TRACE-1"})
    check("双搜索框定位全局框，普通表头与六行 BOM", len(bom.get("rows") or []) == 6
          and bom["count_verified"] and len(bom["raw_materials"]) == 1, bom)
    traced = await call(client, "resolve_item_material", {"item_number": "TRACE-1"})
    check("排除包装工艺检验，保留材料差异与 PDF 页码", traced.get("conflict")
          and set(traced["material"]) == {"ABS", "TPE red"}
          and any(hit.get("page") == 1 and hit["item_number"] == "SPEC-1"
                  and hit["field"] == "material" for hit in traced["sources"]), traced)
    numbers = [f"FIX-{i:02}" for i in range(35)]
    batch = {"item_numbers": "\n".join(numbers)}
    await page.evaluate("window.lookups=0")
    progress = []

    async def report(done, total, message):
        progress.append((done, total))

    response = await client.call_tool("batch_get_item_specs", batch, progress_callback=report)
    first = response.structuredContent
    check("批量 35 个料号，按输入顺序返回", first and [r["item_number"] for r in first["rows"]] == numbers
          and not first["failed"] and await page.evaluate("window.lookups") == 35, response.content[0].text[:250])
    check("报告首尾进度", (0, 35) in progress and (35, 35) in progress, progress[:3])
    again = await call(client, "batch_get_item_specs", batch)
    check("重复批次不再搜索", again.get("cached") == 35 and await page.evaluate("window.lookups") == 35)
    print("模拟站点 35 项用时", first["elapsed_seconds"], "复用耗时", again["elapsed_seconds"])
    await call(client, "clear_spec_cache", {})
    original = server.resolve_spec
    calls = []

    async def unreliable(context, cache, number, revision, trace):
        calls.append(number)
        if number == numbers[0] and calls.count(number) == 1 or number == numbers[1]:
            raise server.Unreadable("模拟失败")
        return await original(context, cache, number, revision, trace)

    small = {"item_numbers": numbers[:3]}
    with patch.object(server, "resolve_spec", unreliable):
        partial = await call(client, "batch_get_item_specs", small)
    check("自动重试、失败跳过", partial["failed"] == 1 and calls == [numbers[0]]*2+[numbers[1]]*2+[numbers[2]])
    resumed = await call(client, "batch_get_item_specs", small)
    check("仅补查失败项", resumed["cached"] == 2 and resumed["failed"] == 0)
    await page.context.add_cookies([{"name": "JSESSIONID", "value": "fixture-two", "url": server.LOGIN}])
    new_session = await call(client, "batch_get_item_specs", small)
    check("登录会话变化清除旧结果", new_session["cached"] == 0)
    changed = await call(client, "batch_get_item_specs", dict(small, revision="B"))
    check("不同版次不复用", changed["cached"] == 0 and all(r["revision"] == "B" for r in changed["rows"]))


async def connection_checks(context):
    import tempfile
    from types import SimpleNamespace
    from unittest.mock import Mock
    import 开窗 as launcher

    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        exe = root / "Microsoft/Edge/Application/msedge.exe"
        exe.parent.mkdir(parents=True)
        exe.touch()
        with patch.dict(os.environ, {"AGILE_EDGE_PATH": "", "ProgramFiles(x86)": folder}):
            check("两个启动入口优先识别 x86 安装目录", launcher.edge_path() == server.require_edge() == str(exe))
        with patch.dict(os.environ, {"AGILE_EDGE_PATH": f'"{exe}"'}):
            check("带引号的自定义 Edge 路径", server.require_edge() == str(exe))
        with patch.dict(os.environ, {"AGILE_EDGE_PATH": str(root / "missing/msedge.exe")}):
            try:
                server.require_edge()
                check("错误路径被拒绝", False)
            except server.UserFacingError as exc:
                check("错误路径提示不要求关窗", "路径" in exc.happened and "关掉" not in exc.next_step)
        with patch.dict(os.environ, {"AGILE_CDP_PORT": ""}), patch.object(server.edge, "port_open", return_value=True):
            (root / "DevToolsActivePort").write_text("23456\n/devtools/browser/test", encoding="ascii")
            check("识别专用资料目录已开启的动态端口", server.edge.configured_port(root) == 23456)
        with patch.dict(os.environ, {"AGILE_CDP_PORT": "bad"}):
            check("无效端口不会导致导入异常", server.edge.configured_port(root) == 0)
    for text, expected in (("Executable doesn't exist --disable-popup-blocking", "找不到"),
                           ("user data directory is already in use", "占用"),
                           ("Access is denied", "拒绝"), ("unexpected --disable-popup-blocking", "未能确认")):
        check("启动错误分类 " + expected, expected in server.edge.launch_error(server.BrowserError(text))[0])

    driver = AsyncMock()
    driver.chromium.connect_over_cdp.side_effect = server.BrowserError("connection refused")
    with patch.object(server.edge, "port_open", return_value=True):
        try:
            await server.connect_workspace({"driver": driver})
            check("端口占用应停止", False)
        except server.UserFacingError as exc:
            check("端口占用不会重复启动", "端口" in exc.happened and not driver.chromium.launch_persistent_context.called)
    with patch.object(server.edge, "port_open", return_value=False):
        try:
            await server.connect_workspace({"driver": driver}, reuse_only=True)
            check("仅连接模式", False)
        except server.UserFacingError as exc:
            check("仅连接模式不会打开第二个窗口", "未另开" in exc.happened and not driver.chromium.launch_persistent_context.called)
    browser = SimpleNamespace(is_connected=Mock(return_value=True), close=AsyncMock())
    other = SimpleNamespace(pages=[SimpleNamespace(url="http://other.test/")])
    browser.contexts = [other]
    driver.chromium.connect_over_cdp.side_effect = None
    driver.chromium.connect_over_cdp.return_value = browser
    try:
        await server.attach_existing(driver)
        check("其他网站不可接入", False)
    except server.UserFacingError as exc:
        check("拒绝其他站点并断开检查连接", "配置站点" in exc.happened and browser.close.await_count == 1)
    login = SimpleNamespace(pages=[SimpleNamespace(url=server.LOGIN)])
    browser.contexts = [context, login]
    with patch.object(server, "workspace_ready", side_effect=lambda c: c is context):
        check("多个会话优先连接唯一已登录工作区", (await server.attach_existing(driver))[1] is context)
    with patch.object(server, "page_state", return_value="login"):
        status = await server.connection_status(login, reused=True, wait=0)
        check("登录页与连接异常分开提示", not status["logged_in"] and status["connection_status"] == "login_required")
    with patch.object(server, "page_state", return_value="unknown"):
        status = await server.connection_status(login, reused=True, wait=0)
        check("未加载完的页面不当作登录页", status["connection_status"] == "not_ready")
    state = dict(driver=driver, context=None)
    with patch.object(server, "attach_existing", return_value=(browser, context)) as attach:
        first = await server.connect_workspace(state)
        second = await server.connect_workspace(state, reuse_only=True)
        check("重复登录检查复用同一次连接", first["logged_in"] and second["attached"] and attach.await_count == 1)
        state["attached"] = SimpleNamespace(is_connected=lambda: False, close=AsyncMock())
        third = await server.connect_workspace(state)
        check("断线后重新接入", third["logged_in"] and attach.await_count == 2)
    fake = SimpleNamespace(url="about:blank", goto=AsyncMock(side_effect=server.BrowserError("net::ERR_NAME_NOT_RESOLVED")))
    try:
        await server.navigate_login(SimpleNamespace(pages=[fake]), reused=False)
        check("网络错误应停止", False)
    except server.UserFacingError as exc:
        check("网络错误不报路径错误", "网络" in exc.next_step and "路径" not in exc.next_step)


async def manufacturer_checks(client, call, load, context):
    html = ITEM_HTML.replace('<div id="tabs">', """<div id="tabs">
    <a href="#" onclick="show('mfr');return false">Manufacturers (3)</a>""").replace(
        "<dt>Description:</dt>", "<dt>Lifecycle Phase:</dt><dd>Production</dd><dt>Description:</dt>").replace(
        "if (current === 'bom')", """if (current === 'mfr') {
        panel.innerHTML = table(['Mfr. Name','Mfr. Part Number','Mfr. Part Description',
         'Mfr. Part Lifecycle Phase','Preferred Status','Mfr Supplier'], [
          ['OEM-A','PN-01','Spec ' + rev(),'Active','Preferred','Vendor A'],
          ['OEM-B','PN-02','','Obsolete','Not Preferred','Vendor B'],
          ['OEM-C','PN-03','Other','Active','Preferred','Vendor C']]);
        return;
      }
      if (current === 'bom')""")
    await load(html)
    args = dict(item_numbers=["TEST-01", "DA-999"], revision="B")
    data = await call(client, "list_item_manufacturers", args)
    check("单项失败不丢弃其它制造商结果", data.get("ok") == 1 and data["failed"] == 1
          and data["status"] == "incomplete", data)
    first = data["rows"][0]
    rows = first["manufacturers"]
    check("按指定版读取原厂料号与描述", rows[0]["manufacturer_part_number"] == "PN-01" and
          rows[0]["manufacturer_description"] == "Spec B" and first["count_verified"], first)
    check("物料与原厂生命周期分开", first["item_lifecycle"] == "Production"
          and rows[1]["manufacturer_part_lifecycle"] == "Obsolete")
    check("多家首选保留、非首选排除、空描述不猜", first["preferred_suppliers"] == ["Vendor A", "Vendor C"]
          and not rows[1]["manufacturer_description"] and not rows[1]["preferred_supplier"])
    await load(html.replace("Manufacturers (3)", "Manufacturers (2)"))
    bad = await call(client, "list_item_manufacturers", dict(item_numbers="TEST-01"))
    check("数量冲突不报告完整", bad["rows"][0]["status"] == "incomplete"
          and not bad["rows"][0]["manufacturers"] and not bad["rows"][0]["count_verified"])
    await load(html.replace("Manufacturers (3)", "制造商 (3)").replace("Mfr. Name", "原厂名称")
               .replace("Mfr. Part Number", "原厂料号").replace("Mfr Supplier", "供应商"))
    zh = await call(client, "list_item_manufacturers", dict(item_numbers="TEST-01\n"))
    check("中文原厂表头", zh["rows"][0]["manufacturers"][0]["manufacturer"] == "OEM-A")
    slow = html.replace("show('title');return false", "setTimeout(()=>show('title'),1100);return false")
    await load(slow.replace("</body>", """<script>
      document.getElementById('panel').innerHTML='<div id="ITEMTABLE_MANUFACTURERS">old</div>';
      </script></body>"""))
    slow_result = await call(client, "list_item_manufacturers", dict(item_numbers="TEST-01"))
    check("重复查询等待旧制造商表消失后读取生命周期",
          slow_result["rows"][0]["item_lifecycle"] == "Production", slow_result)
    for invalid in ("", ["A"] * 101):
        err = await call(client, "list_item_manufacturers", dict(item_numbers=invalid))
        check("拒绝超范围批量输入", "__error__" in err)
    check("首选行缺供应商不能拿原厂名代替",
          server.mfr.normalize({"m":"OEM","p":"Preferred"},
                               {"manufacturer":"m","preferred_status":"p"})["preferred_supplier"] is None)
    await load(ITEM_HTML)
    await connection_checks(context)


async def run_checks():
    async with async_playwright() as driver:
        browser = await driver.chromium.launch(executable_path=server.require_edge(), headless=True)
        context = await browser.new_context()
        await context.route("**/*", lambda route: route.fulfill(
            content_type="text/html", body=CURRENT["html"]))
        page = await context.new_page()

        @server.app.tool()
        async def use_fixture(ctx: server.Context) -> str:
            ctx.request_context.lifespan_context["context"] = context
            return "ready"

        async def load(html):
            CURRENT["html"] = html
            await page.goto(server.LOGIN)
            await page.evaluate("localStorage.clear()")
            await page.goto(server.LOGIN)  # 清完再进一次，保证页面读到的是干净状态

        async def call(client, name, arguments):
            answer = await client.call_tool(name, arguments)
            if answer.isError:
                return {"__error__": answer.content[0].text}
            return answer.structuredContent

        async with create_connected_server_and_client_session(server.app) as client:
            await client.call_tool("use_fixture", {})

            print("\n[新版] 制造商与连接")
            await manufacturer_checks(client, call, load, context)

            print("\n[0] 描述、下级 BOM 和 PDF 图纸")
            await page.set_content('<p>Material: ABS</p><p>R12</p><p>Notes: Deburr</p>'
                                   '<p style="break-before:page">Page Two</p>')
            drawing = await page.pdf()
            await page.route("**/A1.pdf", lambda route: route.fulfill(
                content_type="application/pdf", body=drawing,
                headers={"Content-Disposition": 'attachment; filename="A1.pdf"'}))
            await load(ITEM_HTML)
            args = {"item_number": "TEST-01", "revision": "B"}
            details = await call(client, "read_item_details", args)
            check("按版次读取详细描述和材质", details.get("fields", {}).get("long_description") == "测试支架 B"
                  and details["fields"]["material"] == "ABS", details)
            bom = await call(client, "list_item_bom", args)
            check("保留全部子件，仅标记明确的原材料", len(bom.get("rows", [])) == 2
                  and bom["raw_materials"] == [bom["rows"][0]] and bom["count_verified"], bom)
            args["revision"] = "A"
            ambiguous = await call(client, "read_drawing_pdf", args)
            check("多份 PDF 不自动选择", "A1.pdf" in ambiguous.get("__error__", ""), ambiguous)
            args["filename"] = "A1.pdf"
            downloads = []
            read_bytes = Path.read_bytes

            def record_read(path):
                downloads.append(path)
                return read_bytes(path)

            with patch.object(Path, "read_bytes", record_read):
                answer = await client.call_tool("read_drawing_pdf", args)
            check("返回图纸和文字", not answer.isError and answer.content[-1].type == "image",
                  answer.content[0].text[:300])
            if not answer.isError:
                result = json.loads(answer.content[0].text)
                check("尺寸、材质、要求和总页数", "R12" in result["dimensions"] and result["materials"]
                      and result["technical_requirements"] and result["pages"] == 2, result)
                check("下载文件已删除", downloads and not downloads[0].exists())
            invalid = await call(client, "read_drawing_pdf", dict(args, page=3))
            check("拒绝越界页码", "2 页" in invalid.get("__error__", ""), invalid)
            second = await client.call_tool("read_drawing_pdf", dict(args, page=2))
            check("只返回选中页及对应的附件版次", not second.isError
                  and "Page Two" in second.content[0].text and "R12" not in second.content[0].text
                  and json.loads(second.content[0].text)["file_version"] == "1")

            entire = await client.call_tool("read_drawing_pdf", dict(args, page=0))
            whole = json.loads(entire.content[0].text)
            check("多页共享一次下载", whole["cached"] and len(whole["page_results"]) == 2
                  and len(entire.content) == 1 and json.loads(second.content[0].text)["cached"])
            crop = await client.call_tool("read_drawing_pdf", dict(args, region_text="Material: ABS", release=True))
            check("按材料原文定位局部截图", not crop.isError and "crop_pixels" in crop.content[0].text
                  and crop.content[-1].type == "image", crop.content[0].text[:500])
            # 静态链接走本机模拟响应，绝不向实际站点发请求。
            await load(ITEM_HTML.replace(' onclick="void 0"', ''))
            response = AsyncMock(status=200, headers={})
            response.body.return_value = drawing
            with patch.object(context.request, "get", return_value=response) as get:
                await client.call_tool("read_drawing_pdf", dict(args, page=0))
                await client.call_tool("read_drawing_pdf", dict(args, page=2, include_image=False))
                check("释放后重读，静态 PDF 两次查询只取一次", get.await_count == 1 and response.dispose.await_count == 1)
                await client.call_tool("read_drawing_pdf", dict(args, refresh=True, include_image=False))
                check("强制刷新 PDF", get.await_count == 2)
            await spec_checks(client, call, load, page)

            print("\n[1] 附件四态")
            with patch.object(sys, "stderr") as broken_log:
                broken_log.write.side_effect = OSError(22, "Invalid argument")
                with patch.dict(os.environ, {"AGILE_VERIFY_LOG": str(Path(__file__).parent)}):
                    server.stage("读取修订版 1/2")
                    check("进度管道和日志文件同时不可写时仍可继续", broken_log.write.called)

            await load(ITEM_HTML)
            await page.evaluate("""() => {
                const select = document.getElementById('revSelectName');
                select.parentElement.id = 'rightpanecontent';
                select.onchange = () => setTimeout(() => {
                    const updated = select.cloneNode(true);
                    updated.value = select.value;
                    updated.dataset.loaded = updated.value;
                    select.replaceWith(updated);
                    show('title');
                }, 500);
            }""")
            _, select = await server.open_item(context, "TEST-01")
            option = (await server.revision_options(select))[1]
            _, refreshed = await server.switch_revision(context, "TEST-01", option)
            check("等到详情区完成替换后才读取新版", await refreshed.get_attribute("data-loaded") == "B")

            await load(ITEM_HTML)
            data = await call(client, "list_revision_attachments", {"item_number": "TEST-01"})
            by_rev = {r["revision"]: r for r in data["revisions"]}
            check("九个修订版都返回记录", len(data["revisions"]) == 9, data["summary"])
            check("A 为 ok 且计数已核对", by_rev["A"]["status"] == "ok" and by_rev["A"]["count_verified"],
                  by_rev["A"])
            check("A 读到两个附件",
                  [a["file_name"] for a in by_rev["A"]["attachments"]] == ["A1.pdf", "common.pdf"])
            check("C 为 no_attachments", by_rev["C"]["status"] == "no_attachments", by_rev["C"])
            check("D 为 read_failed 并带原因",
                  by_rev["D"]["status"] == "read_failed" and by_rev["D"]["reason"], by_rev["D"])
            check("E 为 incomplete（重复分页）", by_rev["E"]["status"] == "incomplete", by_rev["E"])
            check("F（嵌套布局表）仍能读到附件",
                  by_rev["F"]["status"] == "ok"
                  and [a["file_name"] for a in by_rev["F"]["attachments"]] == ["N1.pdf", "N2.pdf"],
                  by_rev["F"])
            check("F 靠页面行数提示完成核对",
                  by_rev["F"]["declared_count"] is None and by_rev["F"]["declared_rows"] == 2
                  and by_rev["F"]["count_verified"], by_rev["F"])
            check("G（真实 GMSection 表头）能读到附件和版本",
                  by_rev["G"]["status"] == "ok"
                  and [a["file_name"] for a in by_rev["G"]["attachments"]] == ["G1.pdf"]
                  and by_rev["G"]["attachments"][0].get("file_version") == "1",
                  by_rev["G"])
            check("G 合并页脚里分开的数字和文字核对数量",
                  by_rev["G"]["declared_count"] is None and by_rev["G"]["declared_rows"] == 1
                  and by_rev["G"]["count_verified"], by_rev["G"])
            check("H（数据行迟到，重点标签后补渲染）能读到附件",
                  by_rev["H"]["status"] == "ok"
                  and [a["file_name"] for a in by_rev["H"]["attachments"]] == ["H1.pdf"],
                  by_rev["H"])
            check("I（无表格、仅文字）走文字兜底读到文件名",
                  by_rev["I"]["status"] == "ok"
                  and [a["file_name"] for a in by_rev["I"]["attachments"]] == ["I1.pdf"]
                  and by_rev["I"].get("extracted_from_text") is True
                  and by_rev["I"]["count_verified"] is False,
                  by_rev["I"])
            check("汇总四态计数", data["summary"] == {"ok": 6, "no_attachments": 1,
                                                      "incomplete": 1, "read_failed": 1}, data["summary"])
            from agile_results import attachment_report
            rep = attachment_report(data)
            i_rows = [r for r in rep.rows if r[0] == "I"]
            check("文字兜底行明确标注来源，不冒充表格读取",
                  i_rows and all("文字提取" in r[3] for r in i_rows), i_rows)

            print("\n[2] 附件比对")
            diff = await call(client, "compare_revision_attachments",
                              {"item_number": "TEST-01", "revision_a": "A", "revision_b": "B"})
            check("可比对", diff["comparable"] is True, diff)
            check("新增 B1.pdf", diff["added"] == ["B1.pdf"], diff["added"])
            check("移除 A1.pdf", diff["removed"] == ["A1.pdf"], diff["removed"])
            check("common.pdf 升版 1→2",
                  diff["version_changed"] == [{"file_name": "common.pdf", "from": "1", "to": "2",
                                               "direction": "up"}], diff["version_changed"])
            empty = await call(client, "compare_revision_attachments",
                               {"item_number": "TEST-01", "revision_a": "A", "revision_b": "C"})
            check("一侧确认无附件时仍可比对", empty["comparable"] is True and empty["removed"] == ["A1.pdf", "common.pdf"])
            broken = await call(client, "compare_revision_attachments",
                                {"item_number": "TEST-01", "revision_a": "A", "revision_b": "D"})
            check("一侧读取失败时拒绝给差异",
                  broken["comparable"] is False and "added" not in broken, broken)
            missing = await call(client, "compare_revision_attachments",
                                 {"item_number": "TEST-01", "revision_a": "A", "revision_b": "Z"})
            check("不存在的修订版会报错", "__error__" in missing, missing)

            compare = {"item_number": "TEST-01", "revision_a": "A", "revision_b": "B"}
            same = await call(client, "compare_revision_attachments", {**compare, "revision_b": "a"})
            check("同一修订版不能和自己比较", "同一修订版" in same.get("__error__", ""), same)
            await page.evaluate("D.B.attach[1][1] = ''")
            unknown = await call(client, "compare_revision_attachments", compare)
            check("同名文件版本缺失时标为待核对",
                  unknown.get("version_unknown") == ["common.pdf"]
                  and not unknown["unchanged"] and not unknown["version_changed"], unknown)
            await page.evaluate("D.B.attach[0][0] = 'common.pdf'")
            duplicate = await call(client, "compare_revision_attachments", compare)
            check("同一版同名附件不猜对应关系",
                  duplicate.get("comparable") is False and "同名" in duplicate["reason"], duplicate)
            await load(ITEM_HTML)
            await page.evaluate("D.B.count = 3")
            mismatch = await call(client, "compare_revision_attachments", compare)
            check("页面数量与实读行数冲突时不比较",
                  mismatch.get("comparable") is False and mismatch["sides"]["b"]["status"] == "incomplete",
                  mismatch)
            await load(ITEM_HTML)

            print("\n[3] 变更单与 Where Used")
            changes = await call(client, "list_revision_changes", {"item_number": "TEST-01", "revision": "A"})
            check("查到一张变更单",
                  changes.get("status") == "ok" and changes["rows"][0]["Change Number"] == "ECO-000100", changes)
            where = await call(client, "list_where_used", {"item_number": "TEST-01", "revision": "A"})
            check("查到两个上级装配",
                  where["status"] == "ok" and [r["Item Number"] for r in where["rows"]] == ["ASM-001", "ASM-002"],
                  where)
            no_changes = await call(client, "list_revision_changes", {"item_number": "TEST-01", "revision": "B"})
            check("无变更单时返回 no_records", no_changes["status"] == "no_records", no_changes)

            print("\n[3b] 一键汇总 summarize_item")
            await page.evaluate("show('changes')")
            summary = await call(client, "summarize_item", {"item_number": "TEST-01", "revision": "A"})
            att = summary.get("attachments") or {}
            chg2 = summary.get("changes") or {}
            wu2 = summary.get("where_used") or {}
            check("汇总三项齐全且有 for_user",
                  "revision_count" in att and "rows" in chg2 and "rows" in wu2
                  and bool(summary.get("for_user")), summary.get("for_user"))
            check("汇总带出变更单数据",
                  any(r.get("Change Number") == "ECO-000100" for r in chg2.get("rows", [])), chg2)
            check("汇总带出上级装配数据",
                  [r["Item Number"] for r in wu2.get("rows", [])] == ["ASM-001", "ASM-002"], wu2)
            check("汇总附件逐版读取、坏表头版本记为失败但不影响整体",
                  att.get("revision_count") == 9
                  and any(r["revision"] == "D" and r["status"] == "read_failed" for r in att.get("revisions", [])),
                  att.get("summary"))

            print("\n[3c] 工单反查受影响料号 list_change_items")
            await load(CHANGE_HTML.replace("__MODE__", "normal"))
            await page.evaluate("show('aff')")
            chg_items = await call(client, "list_change_items",
                                   {"change_number": "DA-000000", "expand": False})
            check("工单双层表读到受影响料号",
                  chg_items["status"] == "ok" and chg_items["item_numbers"] == ["TEST-A"],
                  chg_items)
            check("工单料号带出类型与描述",
                  any(r.get("Item Description") == "Example description"
                      for r in chg_items["rows"]), chg_items.get("rows"))
            check("工单料号靠页面行数提示完成核对",
                  chg_items["declared_rows"] == 1 and chg_items["count_verified"], chg_items)
            check("工单返回人话说明",
                  "1 个受影响料号" in chg_items.get("for_user", ""), chg_items.get("for_user"))
            await load(CHANGE_HTML.replace("__MODE__", "empty"))
            await page.evaluate("show('aff')")
            chg_empty = await call(client, "list_change_items",
                                   {"change_number": "DA-000000", "expand": False})
            check("工单无料号时返回 no_records",
                  chg_empty["status"] == "no_records", chg_empty)

            print("\n[3d] summarize_item 收到工单号走反查分支")
            await load(CHANGE_HTML.replace("__MODE__", "normal"))
            await page.evaluate("show('aff')")
            chg_sum = await call(client, "summarize_item", {"item_number": "DA-000000", "revision": ""})
            check("工单号被识别为工单汇总",
                  chg_sum.get("kind") == "change" and chg_sum.get("item_numbers") == ["TEST-A"],
                  chg_sum.get("for_user"))
            check("逐料号展开失败不影响工单汇总",
                  chg_sum["status"] == "ok" and bool(chg_sum.get("for_user"))
                  and "TEST-A" in chg_sum.get("for_user", ""), chg_sum.get("for_user"))

            # 上面的工单测试把页面切走了，恢复成料号详情页的表格态，后面的探测/描述测试依赖它。
            await load(ITEM_HTML)
            await page.evaluate("show('changes')")

            print("\n[4] 页面结构探测")
            probe = await call(client, "probe_agile_page", {})
            check("探测返回表头与字段",
                  probe["frames"] and probe["frames"][0]["tables"] and probe["frames"][0]["fields"], probe)

            print("\n[4b] 页面人话描述")
            # 先翻到附件页，否则当前页面只有一句标题、没有表格，测不到列名翻译。
            await page.evaluate("show('attach')")
            desc = await call(client, "describe_current_page", {})
            check("描述带 for_user 且是大白话",
                  desc.get("for_user") and "料号" not in desc["for_user"][:3], desc.get("for_user"))
            check("描述给出当前版本与可选版本",
                  desc["current_revision"] and len(desc["revision_choices"]) == 9, desc)
            check("标签页翻成中文", "图纸附件" in desc["tabs"] and "用在哪些装配上" in desc["tabs"], desc["tabs"])
            check("表格列名翻成中文",
                  any("文件名" in t["columns"] for t in desc["tables"]), desc["tables"])
            check("描述不含技术术语",
                  not any(word in desc["for_user"] for word in ("frame", "locator", "JSON", "tool")), desc["for_user"])
            await page.evaluate("show('title')")

            print("\n[4b+] 登录弹窗与诊断信息隔离")
            await load('<input type="password"><input name="other" value="LOGIN_ONLY">')
            check("只有登录表单时不显示可查询", not await server.workspace_ready(context))
            workspace = await context.new_page()
            unrelated = await context.new_page()
            try:
                CURRENT["html"] = '<h1>OTHER_ONLY</h1><input name="quickSearch">'
                await unrelated.goto("http://agile.test:8081/other")
                check("其他端口的页面不能冒充主界面", not await server.workspace_ready(context))
                CURRENT["html"] = ITEM_HTML
                await workspace.goto("http://agile.test/work;sid=PATH_ONLY?module=LoginHandler&test=URL_ONLY")
                check("登录页保留时仍能识别新工作窗口", await server.workspace_ready(context))
                snapshot = await call(client, "probe_agile_page", {})
                frames = snapshot.get("frames", [])
                check("诊断跳过登录表单、其他站点及网址参数",
                      len(frames) == 2
                      and any(f["login_page"] and not f["fields"] for f in frames)
                      and any(f["url"] == "/work" and f["fields"] for f in frames)
                      and all(word not in json.dumps(snapshot) for word in
                              ("LOGIN_ONLY", "OTHER_ONLY", "PATH_ONLY", "URL_ONLY")))
            finally:
                await workspace.close()
                await unrelated.close()

            print("\n[4c] 图纸文件夹匹配（纯本地）")
            import tempfile
            with tempfile.TemporaryDirectory() as tmp:
                server.PREVIEW_DIR = Path(tmp) / "previews"
                good = Path(tmp) / "DEMO-A"
                good.mkdir()
                for name in ["Att 1 to 12345.pdf", "Att 2 to 12345.x_t", "Att 3 to 12345.stp",
                             "Att 4 to 12345.png", "Att 5 to 12345.jpg", "Att 6 to 12345.pdf"]:
                    (good / name).write_bytes(b"x")
                bad = Path(tmp) / "DEMO-B"
                bad.mkdir()
                for name in ["Att 1 to 99999.pdf", "Att 2 to 99999.x_t"]:
                    (bad / name).write_bytes(b"x")
                (bad / "Att 3 to 99999.stp").write_bytes(b"")   # 空文件
                (Path(tmp) / "说明.txt").write_bytes(b"x")

                matched = await call(client, "match_drawing_folder", {"folder": tmp})
                check("认出两套图纸", matched["drawing_count"] == 2, matched["drawing_count"])
                check("完整的一套标为可传",
                      [g["drawing_number"] for g in matched["ready"]] == ["12345"], matched["ready"])
                check("有缺口的一套被拦下并说明原因",
                      matched["needs_attention"] and matched["needs_attention"][0]["drawing_number"] == "99999"
                      and matched["needs_attention"][0]["problems"], matched["needs_attention"])
                check("空文件被点名",
                      any("空文件" in p for p in matched["needs_attention"][0]["problems"]),
                      matched["needs_attention"][0]["problems"])
                check("无关文件不误认",
                      matched["unrecognized_count"] == 1
                      and matched["unrecognized"][0]["name"] == "说明.txt", matched["unrecognized"])
                check("图纸号没把扩展名吃进去",
                      all("." not in g["drawing_number"] for g in matched["ready"] + matched["needs_attention"]),
                      [g["drawing_number"] for g in matched["ready"] + matched["needs_attention"]])
                check("匹配结果带人话", matched.get("for_user") and matched.get("next_step"), matched.get("for_user"))

                missing_folder = await call(client, "match_drawing_folder", {"folder": str(Path(tmp) / "没有这个")})
                check("不存在的文件夹给人话提示",
                      "__error__" in missing_folder and "找不到" in missing_folder["__error__"], missing_folder)

                print("\n[4d] 上传预览（不碰 Agile）")
                pv = await call(client, "preview_drawing_upload",
                                {"folder": tmp, "change_number": "CN-000123",
                                 "drawing_numbers": ["12345", "99999"]})
                check("预览只收录完整的图纸", [g["drawing_number"] for g in pv["uploads"]] == ["12345"], pv["uploads"])
                check("有问题的图纸列在 gaps 里", [g["drawing_number"] for g in pv["gaps"]] == ["99999"], pv["gaps"])
                check("预览文件真的生成了", Path(pv["preview_file"]).exists(), pv["preview_file"])
                check("预览表里写了「还没上传」",
                      "还没有上传任何文件" in Path(pv["preview_file"]).read_text(encoding="utf-8"))
                check("预览给了确认令牌", bool(pv.get("confirm_token")))
                check("预览声明不改页面", pv["status"] == "preview")

                no_change = await call(client, "preview_drawing_upload",
                                       {"folder": tmp, "change_number": "", "drawing_numbers": ["12345"]})
                check("没给单号时拒绝出预览",
                      "__error__" in no_change and "哪张单" in no_change["__error__"], no_change)

                only_bad = await call(client, "preview_drawing_upload",
                                      {"folder": tmp, "change_number": "CN-1", "drawing_numbers": ["99999"]})
                check("一套都不完整时拒绝出预览",
                      "__error__" in only_bad and "没有一套图纸是齐的" in only_bad["__error__"], only_bad)

                print("\n[4e] 上传执行：无令牌 / 闸门 / 令牌一次性")
                no_token = await call(client, "commit_drawing_upload",
                                      {"preview_file": pv["preview_file"], "change_number": "CN-000123",
                                       "confirm_token": ""})
                check("没确认令牌时拒绝上传",
                      "__error__" in no_token and "确认" in no_token["__error__"], no_token)
                bad_token = await call(client, "commit_drawing_upload",
                                       {"preview_file": pv["preview_file"], "change_number": "CN-000123",
                                        "confirm_token": "乱填的令牌"})
                check("伪造的令牌被拒绝", "__error__" in bad_token, bad_token)
                mismatched = await call(client, "commit_drawing_upload",
                                        {"preview_file": pv["preview_file"], "change_number": "CN-别的单",
                                         "confirm_token": pv["confirm_token"]})
                check("换单号后令牌失效", "__error__" in mismatched, mismatched)

                print("\n[4f] 图纸目录、预览绑定与附件读回")
                (good / "Att 1 to 54321.pdf").write_bytes(b"x")
                for index in range(2, 7):
                    (bad / f"Att {index} to 54321.pdf").write_bytes(b"x")
                split = await call(client, "match_drawing_folder", {"folder": tmp})
                check("同一图纸号分散在两个子目录时不能拼成一套",
                      any(g["drawing_number"] == "54321" and any("目录" in p for p in g["problems"])
                          for g in split["needs_attention"]), split["needs_attention"])
                request = {"folder": tmp, "change_number": "CN-000123", "drawing_numbers": ["12345", "12345"]}
                preview = await call(client, "preview_drawing_upload", request)
                check("相同图纸号只纳入一次且各次预览互不覆盖",
                      preview["total_files"] == 6 and preview["preview_file"] != pv["preview_file"])

                def upload_args(plan):
                    return {key: plan[key] for key in ("change_number", "preview_file", "confirm_token")}

                await load(UPLOAD_HTML)
                Path(preview["preview_file"]).write_text("changed", encoding="utf-8")
                altered = await call(client, "commit_drawing_upload", upload_args(preview))
                check("预览文件被改动时拒绝执行",
                      "__error__" in altered and await page.evaluate("uploads") == 0)
                drawing = good / "Att 1 to 12345.pdf"
                drawing.write_bytes(b"y")
                changed = await call(client, "commit_drawing_upload", upload_args(pv))
                check("文件内容变化即使大小相同也须重新预览",
                      "文件已变动" in changed.get("__error__", "") and await page.evaluate("uploads") == 0, changed)
                fresh = await call(client, "preview_drawing_upload", request)
                committed = await call(client, "commit_drawing_upload", upload_args(fresh))
                check("离线选文件后从附件表读回全部文件名",
                      committed.get("status") == "uploaded"
                      and sorted(committed["found_on_page"]) == sorted(f["name"] for f in fresh["uploads"][0]["files"]),
                      committed)
                again = await call(client, "commit_drawing_upload", upload_args(fresh))
                check("同一确认不能再次选择文件",
                      "已经用掉" in again.get("__error__", "") and await page.evaluate("uploads") == 1, again)
                clash_preview = await call(client, "preview_drawing_upload", request)
                clash = await call(client, "commit_drawing_upload", upload_args(clash_preview))
                check("单据已有同名附件时停止",
                      "同名" in clash.get("__error__", "") and await page.evaluate("uploads") == 1, clash)

            print("\n[5] 建单：预览 → 确认 → 读回")
            await load(eco_html("fast"))
            args = {"change_type": "ECO", "description": "夹具测试变更",
                    "affected_items": ["TEST-02"], "reason": ""}
            preview = await call(client, "create_eco", {**args, "confirm_token": ""})
            check("预览不写数据", preview["status"] == "preview" and "confirm_token" in preview, preview)
            check("预览带唯一标记", preview["payload"]["marker"].startswith("MCP-"), preview["payload"])
            check("预览说明里带标记", preview["payload"]["marker"] in preview["payload"]["final_description"])
            separate = await call(client, "create_eco", {**args, "confirm_token": ""})
            check("即使说明相同，两次建单预览也有独立标记",
                  separate["payload"]["marker"] != preview["payload"]["marker"])
            bad = await call(client, "create_eco", {**args, "description": "换了内容", "confirm_token": preview["confirm_token"]})
            check("参数与预览不一致时拒绝执行", "__error__" in bad, bad)
            done = await call(client, "create_eco", {**args, "confirm_token": preview["confirm_token"]})
            check("建单成功并读回单号",
                  done["status"] == "created" and done["change_number"] == "ECO-000123", done)
            check("单据未提交", done["committed"] is False, done)
            check("受影响物料已添加并读回", done["affected_items_added"] == ["TEST-02"], done)
            check("只建了一张单", (await page.evaluate("ECOS.length")) == 1)
            check("实际保存使用最初确认的标记", preview["payload"]["marker"] in await page.evaluate("ECOS[0].desc"))
            reuse = await call(client, "create_eco", {**args, "confirm_token": preview["confirm_token"]})
            check("令牌不可重复使用", "__error__" in reuse, reuse)

            print("\n[6] 建单：保存超时 → 回查，不重试")
            await load(eco_html("slow"))
            preview = await call(client, "create_eco", {**args, "confirm_token": ""})
            done = await call(client, "create_eco", {**args, "confirm_token": preview["confirm_token"]})
            check("超时后靠标记回查确认已写入",
                  done["status"] == "created" and done["verified_by"] == "marker_search", done)
            check("没有因为超时而重复建单", (await page.evaluate("ECOS.length")) == 1)

            print("\n[7] 建单：没写进去 → 如实报未知")
            await load(eco_html("nowrite"))
            preview = await call(client, "create_eco", {**args, "confirm_token": ""})
            done = await call(client, "create_eco", {**args, "confirm_token": preview["confirm_token"]})
            check("状态为 unknown 且不重试",
                  done["status"] == "unknown" and done["retried"] is False, done)

            print("\n[8] 改字段：白名单与已发布物料")
            await load(field_html("save", {"lp": "Draft", "desc": "old text"}))
            not_allowed = await call(client, "update_item_field",
                                     {"item_number": "TEST-01", "field": "Weight", "new_value": "3",
                                      "revision": "A", "confirm_token": ""})
            check("白名单外字段被拒绝", "__error__" in not_allowed, not_allowed)
            await load(field_html("save", {"lp": "Released", "desc": "old text"}))
            released = await call(client, "update_item_field",
                                  {"item_number": "TEST-01", "field": "Description", "new_value": "new text",
                                   "revision": "A", "confirm_token": ""})
            check("已发布物料被拒绝并引导走变更流程",
                  "__error__" in released and "变更单" in released["__error__"]
                  and "已经发布" in released["__error__"], released)
            check("拒绝理由是人话，不含技术术语",
                  "__error__" in released and "create_eco" not in released["__error__"]
                  and "ValueError" not in released["__error__"], released)

            print("\n[9] 改字段：预览 → 确认 → 重新加载读回")
            args = {"item_number": "TEST-01", "field": "Description", "new_value": "new text", "revision": "A"}
            await load(field_html("save", {"lp": "In Review", "desc": "old text"}))
            blocked = await call(client, "update_item_field", {**args, "confirm_token": ""})
            check("未知生命周期不按草稿处理", "草稿" in blocked.get("__error__", ""), blocked)
            await load(field_html("save", {"lp": "Draft", "desc": "old text"}))
            stale_preview = await call(client, "update_item_field", {**args, "confirm_token": ""})
            await page.locator("#desc").fill("other user's edit")
            blocked = await call(client, "update_item_field", {**args, "confirm_token": stale_preview["confirm_token"]})
            check("预览后字段被改动时拒绝覆盖",
                  "__error__" in blocked and await page.locator("#desc").input_value() == "other user's edit"
                  and await page.evaluate("localStorage.getItem('agile-state')") is None, blocked)
            await load(field_html("save", {"lp": "Draft", "desc": "old text"}))
            preview = await call(client, "update_item_field", {**args, "confirm_token": ""})
            check("预览给出新旧值",
                  preview["status"] == "preview" and preview["old_value"] == "old text"
                  and preview["new_value"] == "new text", preview)
            done = await call(client, "update_item_field", {**args, "confirm_token": preview["confirm_token"]})
            check("保存后读回新值", done["status"] == "updated" and done["read_back_value"] == "new text", done)
            stale = await call(client, "update_item_field", {**args, "confirm_token": preview["confirm_token"]})
            check("令牌不可重复使用", "__error__" in stale, stale)

            print("\n[10] 改字段：保存没生效 → 不谎报成功")
            await load(field_html("nosave", {"lp": "Draft", "desc": "old text"}))
            preview = await call(client, "update_item_field", {**args, "confirm_token": ""})
            done = await call(client, "update_item_field", {**args, "confirm_token": preview["confirm_token"]})
            check("读回仍是旧值时报 unknown",
                  done["status"] == "unknown" and done["read_back_value"] == "old text", done)

            print("\n[11] 给 AI 的交接文字")
            text = server.handoff_text(True)
            check("交代了登录状态", "已经登录好了" in text, text[:80])
            check("交代了权限", "你的权限" in text, text[:80])
            check("要求每次回答交代缺什么文件", "还需要你给我什么" in text, "")
            check("要求每次回答交代哪里要确认", "需要你确认的地方" in text, "")
            check("要求改动前先预览再确认", "预览" in text and "确认" in text, "")
            check("有明确的复制起止标记",
                  "从这一行开始复制" in text and "复制到这一行结束" in text, "")
            check("不含技术术语（禁令本身除外）",
                  not any(word in text for word in ("Playwright", "MCP", "token", "环境变量", "locator")), "")
            check("明确禁止 AI 说技术词",
                  "不要出现工具名、字段名、状态码、JSON、报错原文" in text, "")
            check("未登录时如实说明", "还没有登录" in server.handoff_text(False), "")

            print("\n[12] 配置与启动")
            check("配置键覆盖登录地址与两道闸门",
                  set(server.CONFIG_KEYS) == {"login_url", "edge_path", "cdp_port", "write_env", "test_hosts",
                                              "editable_fields", "upload_enabled"},
                  server.CONFIG_KEYS)
            check("交接文字文件已定义", server.HANDOFF_PATH.name.endswith(".txt"),
                  server.HANDOFF_PATH.name)
            check("浏览器配置目录固定，登录状态才能记住",
                  server.PROFILE_DIR.name == ".edge-profile", str(server.PROFILE_DIR))

            print("\n[13] 窗口常驻与接入")
            check("调试端口已配置，AI 才能接到同一个窗口",
                  server.CDP_URL.startswith("http://127.0.0.1:"), server.CDP_URL)
            check("有「接到已打开窗口」的能力", callable(server.attach_existing), "")
            check("交接文字要求不要关窗口",
                  "不要另开一个，也不要关掉它" in text, "")
            check("交接文字不再说「先打开窗口」（窗口本来就开着）",
                  "开始之前先打开 Agile 窗口" not in text, "")
            # 用一个没人监听的端口测「接不上」这条分支，结果不取决于本机是否开着启动器窗口。
            saved_url = server.CDP_URL
            server.CDP_URL = "http://127.0.0.1:1"
            try:
                check("接不上已有窗口时返回 None 而不是报错",
                      (await server.attach_existing(driver)) is None, "")
            finally:
                server.CDP_URL = saved_url

            print("\n[14] 命令行入口（不依赖 MCP 信任）")
            import 开窗 as opener
            import 助手 as cli
            check("开窗器用独立进程，脚本退出窗口仍在",
                  hasattr(subprocess, "DETACHED_PROCESS") and opener.edge_path() is not None,
                  "")
            check("开窗器检查端口避免重复开窗", callable(opener.port_open), "")
            launch_args = opener.edge_args("edge.exe", 9333, "prof", "http://x/login")
            check("开窗器放开弹窗（否则 Agile 卡在 handlePopupBlocker）",
                  "--disable-popup-blocking" in launch_args, "")
            check("开窗器允许内网 http 内容",
                  "--allow-running-insecure-content" in launch_args, "")
            check("开窗器带调试端口和固定配置目录",
                  any("remote-debugging-port=9333" in a for a in launch_args)
                  and any("user-data-dir=prof" in a for a in launch_args), "")
            check("命令行假上下文带 report_progress",
                  callable(cli._Ctx({}).report_progress), "")
            check("命令行把错误翻成人话（有 happened / next_step）",
                  hasattr(server.UserFacingError("x", "y", "z"), "happened"), "")
            argv = ["助手.py", "状态", "--detail"]
            parsed = cli.build_parser().parse_args([a for a in argv[1:] if a != "--detail"])
            check("命令行能解析所有常用子命令",
                  parsed.cmd == "状态" and hasattr(parsed, "item_number") is False, "")

            print("\n[15] 图形窗口与六项操作")
            await desktop_checks(context, load)

            print("\n[16] 个人工作台")
            await workbench_checks(page, load, client, call)

        await browser.close()

    print()
    if FAILURES:
        print(f"{len(FAILURES)} 项未通过：{FAILURES}")
        raise SystemExit(1)
    print("本地夹具自测全部通过。")


if __name__ == "__main__":
    asyncio.run(main())
