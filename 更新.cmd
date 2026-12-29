@echo off
setlocal
chcp 65001 >nul
title Agile PLM MCP - 更新
pushd "%~dp0" || exit /b 1
set "status=0"

if not exist ".git" goto no_repo
where git >nul 2>&1
if errorlevel 1 goto no_git

echo 正在从 GitHub 更新项目（只快进，不会强制覆盖本地修改）……
git pull --ff-only
if errorlevel 1 goto pull_failed

echo.
echo 代码更新完成，正在检查运行环境并生成配置……
call "%~dp0接入Agent.cmd" --no-pause
if errorlevel 1 goto agent_failed
goto finish

:no_repo
echo.
echo 当前目录不是 Git 仓库（找不到 .git），脚本不会继续更新。
echo 为避免覆盖本地文件，请从 GitHub 下载最新压缩包，手动覆盖程序文件，
echo 并保留 .venv、.edge-profile、agile_config.json、agile-mcp-config.json、previews 和日志。
set "status=1"
goto finish

:no_git
echo.
echo 未找到 Git，无法自动更新。
echo 请先安装 Git 并重新打开此窗口，或从 GitHub 下载最新压缩包，手动覆盖程序文件，
echo 并保留 .venv、.edge-profile、agile_config.json、agile-mcp-config.json、previews 和日志。
set "status=1"
goto finish

:pull_failed
echo.
echo git pull --ff-only 没有成功，脚本不会强制覆盖本地修改，也不会继续执行。
echo 请检查网络连接、Git 登录信息，或本地是否有未提交的修改。
echo 可在项目目录手动运行 git pull --ff-only 查看详细提示后重试。
set "status=1"
goto finish

:agent_failed
echo.
echo 代码已更新，但环境准备、MCP 自检或配置生成没有完成。
echo 请查看上面的提示，修正后重新运行 接入Agent.cmd。
set "status=1"
goto finish

:finish
popd
if "%status%"=="0" exit /b 0
echo.
echo 按任意键关闭此窗口。
pause >nul
exit /b %status%
