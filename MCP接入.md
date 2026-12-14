# MCP 接入说明

这份文档说明如何把本项目作为一个 MCP 服务接到任意 AI 客户端（agent）。
本项目只提供**工具层**：读 Agile 页面、查关联、做本地预览。它不含大模型，
也不决定用哪个 AI——那是客户端的事。这种分层叫「模型无关的工具层」，
好处是换客户端不用改工具。

## 一、这套服务是什么

- 协议：标准 MCP（Model Context Protocol），传输方式为 stdio。
- 服务名：`agile-plm`。
- 工具数：14 个（见下文）。
- 依赖：本机 Python 虚拟环境 + Playwright + 一个专用 Edge 浏览器资料。
- 网络：**工具层不需要外网**。只有客户端的大模型需要联网（那部分与本项目无关）。
- 数据：查询是只读的，只读取页面上已显示的修订版、附件和关联，不下载附件。
  写操作（建单、改字段、上传）默认关闭，且必须预览、确认、核对后才执行。

## 二、在客户端里配置

在客户端的 MCP 配置文件（例如 WorkBuddy 的 `~/.workbuddy/mcp.json`、
Claude Desktop 的 `claude_desktop_config.json`）里加入一项。
把下面的路径换成本机项目的实际路径：

```json
{
  "mcpServers": {
    "agile-plm": {
      "command": "C:\\path\\to\\agile-plm-mcp\\.venv\\Scripts\\python.exe",
      "args": ["C:\\path\\to\\agile-plm-mcp\\agile_plm_mcp.py"]
    }
  }
}
```

配置后需要在客户端界面里**信任 / 启用**这个服务，并**重启客户端会话**——
MCP 工具只在会话启动时加载。启用成功后，客户端应能看到 14 个工具。

自检：在项目目录运行下面这条命令，能连上服务并列出工具，说明配置没问题
（只握手、不调用工具、不打开浏览器）：

```
.\.venv\Scripts\python.exe -X utf8 -B ..\..\work\probe_mcp.py
```

（若 `work\probe_mcp.py` 不在，见文末「自检脚本」。）

## 三、第一次使用

1. 对客户端说「打开 Agile」，或双击项目里的 `启动助手.cmd` 用图形窗口登录。
2. **登录必须由本人完成**，在专用 Edge 里输入账号密码。本工具不接触、不保存账号密码。
3. 登录状态会记住，之后一般不用每次重登。
4. 然后用自然语言提问即可，例如「查一下料号 XXX 各版本的附件」。

> 为避免多人同时操作同一浏览器导致页面串位，请不要在多个客户端/窗口同时发起查询。

## 四、14 个工具

只读工具（安全，可随意调用）：

| 工具名 | 作用 | 示例提问 |
| --- | --- | --- |
| `open_agile` | 打开专用 Edge，等你登录 | 「打开 Agile，我登录一下」 |
| `describe_current_page` | 描述当前页面能做什么 | 「我现在在看什么」 |
| `list_revision_attachments` | 查料号各修订版的附件 | 「查料号 XXX 各版本有哪些附件」 |
| `summarize_item` | **一次查全**：附件 + 变更单 + 上级装配；也收工单号 | 「把 XXX 相关的都列出来」「工单 DA-XXX 改了哪些料号及其关联」 |
| `list_change_items` | **工单反查**：列出工单影响了哪些料号 | 「工单 DA-XXX 改了哪些料号」 |
| `compare_revision_attachments` | 比较两版附件的新增/移除/升版 | 「比较 XXX 的 A 版和 B 版附件」 |
| `list_revision_changes` | 查某版本关联的变更单 | 「XXX 的 B 版关联了哪些变更单」 |
| `list_where_used` | 查用在哪些上级装配 | 「XXX 用在哪些上级装配里」 |
| `probe_agile_page` | 导出页面结构（校准用） | 「把当前页面结构导出来」 |
| `match_drawing_folder` | 本地检查图纸齐不齐 | 「检查我选的图纸文件夹」 |
| `preview_drawing_upload` | 本地生成上传对照表 | 「生成上传预览给我看」 |

写操作（默认关闭，需在获准的测试环境、经预览和明确确认后才执行）：

| 工具名 | 作用 | 安全闸门 |
| --- | --- | --- |
| `commit_drawing_upload` | 确认后上传图纸 | 需预览文件 + 确认令牌 + 15 分钟内 + 哈希校验，只增不删 |
| `create_eco` | 建未提交的 ECO | 默认关闭，需环境变量开启 |
| `update_item_field` | 改物料字段 | 默认关闭，需预览确认 |

## 五、返回值约定

每个工具都返回结构化结果，并额外带两个给人看的字段：

- `for_user`：一段中文摘要，客户端可以直接念给用户。
- `next_step`：建议的下一步动作。

查询类结果里，附件/表格项通常带 `status` 字段：`ok`（读到）、`no_attachments`（页面明确为空）、
`incomplete`（读到但无法确认完整）、`read_failed`（读取失败，见 `reason`）。
**客户端应如实展示失败，不要把 `read_failed` 说成成功。**

## 六、换环境时要改什么

- **换电脑**：整目录复制过去，重新建 `.venv` 并装 `requirements.txt`，改配置里的两个路径。
- **换客户端**：只改客户端的 MCP 配置文件，工具本体不动。
- **Agile 页面改版导致读不到**：用 `probe_agile_page` 导出结构，按 README「已适配的网页结构」一节校准表头/标签。
  README 已记录本部署遇到过的几种特殊表格结构。

## 七、已知边界

- 图形窗口只提供查询和本地预览，**没有真正的上传入口**。
- 生产系统的写操作尚未真机验证，默认关闭。
- Agile 的附件面板偶发加载不稳定（某修订版时有时无）；工具已做多次重试和文字兜底，
  兜底结果会明确标注「文字提取·未核对」，客户端应提示人工确认。
- 离线测试通过 ≠ 真实 Agile 验证通过。真机结果以 README 验证栏为准。

## 附：自检脚本

若需要，可新建 `work\probe_mcp.py`（放在项目上一级目录的 `work` 下），内容如下：

```python
import asyncio
from mcp import StdioServerParameters, ClientSession
from mcp.client.stdio import stdio_client

SERVER = r"<项目绝对路径>\agile_plm_mcp.py"
PYTHON = r"<项目绝对路径>\.venv\Scripts\python.exe"

async def main():
    params = StdioServerParameters(command=PYTHON, args=[SERVER])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            print("tool_count:", len(tools.tools))
            for t in tools.tools:
                print(" -", t.name)

if __name__ == "__main__":
    asyncio.run(main())
```
