@echo off
setlocal
chcp 65001 >nul
set "mode=--verify"
if /i "%~1"=="--start" set "mode=--start"
if /i "%~1"=="--setup" set "mode=--setup"
if /i "%~1"=="--interactive" set "mode=--interactive"
if /i "%~1"=="--agent" set "mode=--agent"
title Agile PLM 助手
if "%mode%"=="--verify" title Agile PLM 本机查询
if "%mode%"=="--agent" title Agile MCP 接入 Agent
pushd "%~dp0" || exit /b 1
set "runtime=.venv\Scripts\python.exe"
set "status=0"
if "%mode%"=="--interactive" echo 正在准备 Agile 助手，请稍候……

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
if "%mode%"=="--setup" goto run
if exist "agile_config.json" goto run
if defined AGILE_LOGIN_URL goto run
"%runtime%" -X utf8 agile_plm_mcp.py --setup
if errorlevel 1 goto setup_failed

:run
if "%mode%"=="--interactive" goto interactive
if "%mode%"=="--agent" goto agent
if "%mode%"=="--verify" (
    set "AGILE_VERIFY_LOG=%TEMP%\agile-verify-%RANDOM%-%RANDOM%.log"
    echo 正在启动本机查询。打开 Edge 后，请在浏览器里登录。
)
"%runtime%" -X utf8 agile_plm_mcp.py %mode%
goto result

:interactive
"%runtime%" -X utf8 助手.py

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

:result
set "status=%errorlevel%"
if "%status%"=="0" goto finish
echo.
echo 本次运行已结束。可先查看上方最后一条提示，再决定是否重试。
if "%mode%"=="--verify" echo 本次日志位置 "%AGILE_VERIFY_LOG%"
goto finish

:cancelled
echo 已取消安装。准备好后可重新双击启动文件。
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
if "%mode%"=="--interactive" if "%status%"=="0" exit /b 0
echo.
echo 按任意键关闭此窗口。
pause >nul
exit /b %status%
