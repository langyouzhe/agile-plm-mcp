# 更新记录

本项目当前版本号定义在 [agile_version.py](agile_version.py)。发布前同步更新这里和该文件；此前版本的变更记录见 Git 提交历史。

## 1.1.0（2026-12-16）

### 版本与更新

- 新增 `agile_version.py`，MCP 握手会显示项目版本号；服务入口支持 `--version`（输出 `agile-plm 1.1.0`）。
- `mcp_probe.py` 的握手自检增加版本核对：服务返回的版本与项目版本不一致时自检失败。
- 新增 `check_env.py`，按 `requirements.txt` 精确核对已安装组件；已有运行环境但组件缺失或版本不符时，启动脚本自动执行 `pip install -r requirements.txt` 并复核。
- 新增 `更新.cmd`：在 Git 工作副本中执行 `git pull --ff-only`，成功后调用 `启动助手.cmd --agent`；无法更新时给出改用 ZIP 覆盖的提示，不强制覆盖本地文件。
- 新增自测，检查 MCP 服务版本使用项目版本、操作锁互斥与释放后可重新获取。

### 操作与工作台

- 新增跨进程操作锁 `agile_lock.py`：同一个专用 Edge 连接（默认端口 9333，`AGILE_CDP_PORT` 可调）同一时间只允许一个操作进程；其他入口等待约 3 秒（`AGILE_LOCK_TIMEOUT` 可调），仍被占用时提示忙碌，避免同时翻页或切换版本。
- `query_workbench` 传入 `change_number` 时，即使该工单不在当前筛选条件或分页结果中，也会单独读取工单详情；`drawings=true` 时继续核对附件。
- 自测补充「单号不在当前筛选结果时仍核对详情」的回归场景。

### 文档

- [README.md](README.md) 和 [MCP接入.md](MCP接入.md) 增加当前版本、更新步骤、版本查看方式、跨进程锁行为和工作台 `change_number` 说明。
- 醒目提示：查询结果会经 AI 客户端发给其配置的大模型服务，可能离开本机；MCP 服务自身不访问外网。请按公司数据管理规定使用。
