"""检查当前 Python 环境是否与 requirements.txt 中的版本完全一致。

只使用标准库。在项目目录运行：
    .\\.venv\\Scripts\\python.exe -X utf8 -B check_env.py

requirements.txt 只接受 name==version 行（可含空行和注释）。
退出码 0 表示全部已安装且版本一致；缺少、版本不符或无法解析时返回 1。
"""
import importlib.metadata
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REQUIREMENTS = ROOT / "requirements.txt"
PINNED = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)\s*==\s*(\S+)$")


def read_requirements(path):
    """返回 (name, version) 条目和解析错误信息。"""
    entries, errors = [], []
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        return [], [f"无法读取 {path}：{exc}"]
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        match = PINNED.fullmatch(line)
        if not match:
            errors.append(f"第 {number} 行无法识别（只支持 name==version）：{raw.strip()}")
            continue
        entries.append((match.group(1), match.group(2)))
    if not entries and not errors:
        errors.append(f"{path} 中没有 name==version 条目。")
    return entries, errors


def main():
    entries, errors = read_requirements(REQUIREMENTS)
    print(f"检查运行环境：{REQUIREMENTS}")
    problems = len(errors)
    for message in errors:
        print(f"  [错误] {message}")
    for name, required in entries:
        try:
            installed = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            print(f"  [缺失] {name}：需要 {required}，尚未安装")
            problems += 1
            continue
        except Exception as exc:
            print(f"  [错误] {name}：无法读取已安装版本（{type(exc).__name__}: {exc}）")
            problems += 1
            continue
        if installed != required:
            print(f"  [版本不符] {name}：需要 {required}，已安装 {installed}")
            problems += 1
        else:
            print(f"  [通过] {name} {installed}")
    if problems:
        print(f"运行环境需要更新：发现 {problems} 个问题。请运行：")
        print(f"  \"{sys.executable}\" -m pip install --disable-pip-version-check -r \"{REQUIREMENTS}\"")
        return 1
    print(f"运行环境一致：{len(entries)} 项依赖均符合 requirements.txt。")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
