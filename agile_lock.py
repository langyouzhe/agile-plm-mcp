"""跨进程操作锁：同一个专用 Edge 连接同一时间只允许一个操作。

同一进程内的并发仍由 asyncio.Lock 串行化；文件锁负责多个 MCP 客户端、桌面窗口和
命令行入口之间的互斥。进程退出或崩溃时，操作系统会自动释放文件锁。
"""
import asyncio
import os
import tempfile
import time
from pathlib import Path

try:
    import msvcrt
except ImportError:  # pragma: no cover - 非 Windows 平台
    msvcrt = None

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows 平台
    fcntl = None


class LockBusy(RuntimeError):
    """另一个进程正在使用同一 Agile 浏览器窗口。"""


def _state_dir():
    """固定的当前用户状态目录；临时目录只作为最后的后备。"""
    override = os.getenv("AGILE_LOCK_DIR")
    if override:
        path = Path(override).expanduser()
        if _writable_dir(path):
            return path
        raise OSError(f"AGILE_LOCK_DIR 指定的锁目录不可写：{path}")
    if os.name == "nt":
        base = os.getenv("LOCALAPPDATA")
        candidates = [Path(base) / "agile-plm"] if base else []
    else:
        base = os.getenv("XDG_STATE_HOME")
        candidates = [Path(base) / "agile-plm"] if base else [Path.home() / ".local" / "state" / "agile-plm"]
    # 受限运行环境可能不能写用户目录，退回项目目录或系统临时目录。
    candidates.append(Path(__file__).resolve().parent / ".agile-locks")
    candidates.append(Path(tempfile.gettempdir()) / "agile-plm")
    for candidate in candidates:
        if _writable_dir(candidate):
            return candidate
    raise OSError("找不到可写的锁文件目录，请设置 AGILE_LOCK_DIR。")


def _writable_dir(path):
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / f".write-test-{os.getpid()}"
        probe.write_bytes(b"")
        probe.unlink()
        return True
    except OSError:
        return False


def lock_path_for_port(port):
    """按专用 Edge 的连接端口生成固定锁文件。

    同一台电脑上的多个项目副本默认都会接入同一个端口，因此共享这把锁。
    """
    return _state_dir() / f"browser-{int(port)}.lock"


class ProcessLock:
    """异步上下文管理器：进程内互斥 + 系统文件锁。"""

    def __init__(self, path, *, timeout=3.0, poll=0.2):
        self.path = Path(path)
        self.timeout = max(0.0, float(timeout))
        self.poll = max(0.02, float(poll))
        self._local = asyncio.Lock()
        self._stream = None

    async def __aenter__(self):
        await self._local.acquire()
        try:
            await self._acquire_file()
        except BaseException:
            self._local.release()
            raise
        return self

    async def __aexit__(self, exc_type, exc, tb):
        try:
            self._release_file()
        finally:
            self._local.release()
        return False

    def _open(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        stream = open(self.path, "a+b")
        try:
            stream.seek(0, os.SEEK_END)
            if stream.tell() == 0:
                # Windows 的字节范围锁要求目标位置存在；至少写入一个字节。
                stream.write(b"\0")
                stream.flush()
        except BaseException:
            stream.close()
            raise
        self._stream = stream

    def _try_lock(self):
        stream = self._stream
        if stream is None:
            return False
        stream.seek(0)
        try:
            if msvcrt is not None:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            elif fcntl is not None:
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            else:
                raise RuntimeError("当前系统不支持文件锁。")
        except OSError:
            return False
        return True

    async def _acquire_file(self):
        self._open()
        try:
            deadline = time.monotonic() + self.timeout
            while not self._try_lock():
                if time.monotonic() >= deadline:
                    raise LockBusy("另一个进程正在使用同一 Agile 浏览器窗口。")
                await asyncio.sleep(self.poll)
        except BaseException:
            self._release_file()
            raise

    def _release_file(self):
        stream, self._stream = self._stream, None
        if stream is None:
            return
        try:
            stream.seek(0)
            if msvcrt is not None:
                try:
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                except OSError:
                    pass
            elif fcntl is not None:
                try:
                    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
                except OSError:
                    pass
        finally:
            stream.close()
