# Agile PLM MCP

> **定位：可行性验证（PoC），不是生产方案。**
> 它靠识别网页结构工作，Agile 页面一改版就会失效。要上生产，底下应该换成稳定的接口
> （AIS / Agile Integration Services、Agile SDK，或只读数据库视图），MCP 只是最上面一层。

在本机 Edge 登录 Oracle Agile PLM，通过 MCP 按料号读取当前账号可见的修订版和附件元数据。实际页面的控件、字段和分页方式可能因部署而异，请将首次查询与网页结果对照。

## 只读与安全边界

- **只读**：只读取页面上已经显示出来的修订版和附件表，不下载附件，不向 Agile 写入任何数据。
- **不存登录态**：每次启动都开一个全新的 Edge 上下文（`accept_downloads=False`），登录由你本人在浏览器里完成，程序不接触账号密码。
- **登录地址不写死在代码里**：通过环境变量 `AGILE_LOGIN_URL` 传入。
- **不绕过权限**：能读到多少完全取决于当前 Agile 账号本身能看到什么。

## Windows 本机验证

需要 Python 3.12 和 Microsoft Edge。在 PowerShell 中进入本目录，执行：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:AGILE_LOGIN_URL = Read-Host "Agile 登录页面地址"
.\verify_agile.cmd
```

在新开的 Edge 中登录，再到命令行输入料号。结果按修订版列出附件名及可见的文件版本。状态 `unread` 表示该版本未能读取，原因写在 `reason` 字段里。输入 `/exit` 结束。

## MCP 工具

客户端以 stdio 启动本目录 .venv 中的 Python，参数为 `agile_revision_mcp.py` 的绝对路径，并传入 `AGILE_LOGIN_URL`。先调用 `open_agile`，登录后再调用 `list_revision_attachments(item_number)`。

`agile_bom_mcp.py` 为单独的虚构 BOM 教学示例。

## 日志

运行时进度和错误只写 **stderr**（stdout 是 JSON-RPC 通道，不能占用）。设置环境变量 `AGILE_VERIFY_LOG` 指向一个文件路径，可另外存一份带时间戳的日志。
