"""Desktop and MCP launch settings. Only connect to an explicitly selected local endpoint."""
import os
from pathlib import Path
import socket


def normalize_path(value):
    return Path(os.path.expandvars(value.strip().strip('"'))).expanduser()


def edge_path():
    """An explicit override must be valid. Never execute a file found in the working directory."""
    override = os.environ.get("AGILE_EDGE_PATH", "").strip()
    if override:
        exe = normalize_path(override)
        if exe.is_absolute() and exe.name.lower() == "msedge.exe" and exe.is_file():
            return str(exe)
        return None
    roots = [os.getenv(k) for k in ("ProgramFiles(x86)", "ProgramW6432", "ProgramFiles", "LOCALAPPDATA")]
    roots += [r"C:\Program Files (x86)", r"C:\Program Files", Path.home() / "AppData/Local"]
    for root in dict.fromkeys(roots):
        if root and Path(root).is_absolute():
            exe = Path(root) / "Microsoft/Edge/Application/msedge.exe"
            if exe.is_file():
                return str(exe)
    return None


def port_open(port):
    if not port or not 1 <= port <= 65535:
        return False
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(.3)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def configured_port(profile):
    # Edge started with --remote-debugging-port=0 publishes its chosen port in this
    # profile. Never search other browser profiles or probe a range of local ports.
    explicit = os.getenv("AGILE_CDP_PORT", "").strip()
    if explicit:
        try:
            return int(explicit) if 1 <= int(explicit) <= 65535 else 0
        except ValueError:
            return 0
    try:
        lines = (profile / "DevToolsActivePort").read_text(encoding="ascii").splitlines()
        if len(lines) >= 2 and lines[1].startswith("/devtools/browser/") and port_open(int(lines[0])):
            return int(lines[0])
    except (OSError, ValueError):
        pass
    return 9333


def launch_error(exc):
    """Map specific errors before inspecting generic Chromium output, which includes flags."""
    text = str(exc).lower()
    if isinstance(exc, FileNotFoundError) or any(x in text for x in (
            "executable doesn't exist", "executable does not exist", "not found at", "enoent", "winerror 2")):
        return "找不到 Edge 程序。", "请检查安装位置，或在助手设置中指定 msedge.exe 的完整路径。"
    if isinstance(exc, PermissionError) or any(x in text for x in (
            "permission denied", "access is denied", "eacces", "winerror 5", "blocked by policy")):
        return "系统拒绝启动 Edge 或访问助手目录。", "请检查运行权限和公司的应用限制。"
    if any(x in text for x in ("processsingleton", "singletonlock", "profile in use",
                               "user data directory is already in use", "profile appears to be in use",
                               "opening in existing browser session", "用户数据目录已被使用")):
        return "助手的 Edge 资料目录正被占用。", "请先连接原来的专用窗口，核对端口。必要时只关闭占用该目录的窗口。"
    if any(x in text for x in ("eaddrinuse", "address already in use", "winerror 10048")):
        return "助手的本机连接端口已被占用。", "请检查专用窗口与助手是否使用同一端口。"
    return "Edge 启动失败，未能确认原因。", "请核对 Edge 路径、运行权限和助手目录的写入权限。"
