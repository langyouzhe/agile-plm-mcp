@echo off
setlocal
chcp 65001 >nul
title Agile PLM MCP
pushd "%~dp0" || exit /b 1
set "runtime=.venv\Scripts\python.exe"
set "status=0"

if not exist "%runtime%" goto install
"%runtime%" -X utf8 -B check_env.py
if not errorlevel 1 goto configured
echo.
echo 已安装的查询组件缺失或版本不符，正在自动更新……
goto dependencies

:install
echo.
echo 首次使用需要准备 Python 环境，并下载查询组件。
echo 文件将放在本目录的 .venv 文件夹，安装成功后可以重复使用。
choice /c YN /n /m "现在安装？输入 Y 安装，N 退出。 [Y/N] "
if errorlevel 2 goto cancelled
if errorlevel 1 goto prepare
goto cancelled

:prepare
if exist "%runtime%" goto dependencies
py -3.12 -V >nul 2>&1
if not errorlevel 1 (
    py -3.12 -m venv .venv
    goto check_env
)
python -c "import sys; sys.exit(sys.version_info[:2] != (3, 12))" >nul 2>&1
if errorlevel 1 goto no_python
python -m venv .venv

:check_env
if errorlevel 1 goto install_failed
if not exist "%runtime%" goto install_failed

:dependencies
echo 正在安装组件，请等待安装结果……
"%runtime%" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto install_failed
echo 正在核对运行环境……
"%runtime%" -X utf8 -B check_env.py
if errorlevel 1 goto install_failed

:configured
if /i "%~1"=="--setup" goto setup
if exist "agile_config.json" goto agent
if defined AGILE_LOGIN_URL goto agent
:setup
"%runtime%" -X utf8 -B agile_plm_mcp.py --setup
if errorlevel 1 goto setup_failed

:agent
"%runtime%" -X utf8 -B mcp_probe.py
if errorlevel 1 goto agent_failed
"%runtime%" -X utf8 -B agent_config.py
if errorlevel 1 goto agent_failed
goto finish

:agent_failed
echo.
echo MCP 服务自检或配置生成没有完成，请把上面的提示发给维护者。
set "status=4"
goto finish

:cancelled
echo 已取消安装。准备好后可重新运行接入脚本。
set "status=1"
goto finish

:no_python
echo 未找到 Python 3.12。请安装该版本，或请维护者帮你准备本目录的 .venv。
set "status=3"
goto finish

:install_failed
echo 环境准备未完成。请先查看上面的安装错误，检查 Python 环境和软件源的网络连接，然后重试。
set "status=3"
goto finish

:setup_failed
echo 设置未完成。重新双击可以再次进入设置。
set "status=2"

:finish
popd
if /i "%~1"=="--no-pause" exit /b %status%
echo.
echo 按任意键关闭此窗口。
pause >nul
exit /b %status%
