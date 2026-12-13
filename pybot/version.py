"""版本信息：版本号 / 构建信息 / 运行时长。

`.build-info` 由 `update.sh` / `deploy.sh` 在构建前写入，随镜像一起进去：

    第 1 行：git commit（完整 sha）
    第 2 行：构建时间（epoch 秒）

容器里没有 git 也没有这个文件时（比如直接跑源码），退回 `git rev-parse`；
再退不到就显示「未知」，不编造。
"""
from __future__ import annotations

import platform
import subprocess
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

# 进程启动时间：用来算"已运行 X"（重启就会归零，这是期望行为）
STARTED_AT = time.time()


def _read_version() -> str:
    for name in ("VERSION", ".version"):
        f = BASE_DIR / name
        try:
            v = f.read_text(encoding="utf-8").strip()
            if v:
                return v
        except Exception:  # noqa: BLE001 - 没有就算了
            continue
    return "0.0.0"


__version__ = _read_version()


def _build_lines() -> list[str]:
    f = BASE_DIR / ".build-info"
    try:
        raw = f.read_text(encoding="utf-8").strip()
    except Exception:  # noqa: BLE001
        return []
    return [line.strip() for line in raw.splitlines() if line.strip()]


def local_sha() -> str:
    """当前跑的是哪个 commit。"""
    lines = _build_lines()
    if lines and lines[0]:
        return lines[0]
    try:
        out = subprocess.run(
            ["git", "-C", str(BASE_DIR), "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=5,
        )
        if out.returncode == 0:
            return out.stdout.strip()
    except Exception:  # noqa: BLE001 - 没装 git 也正常
        pass
    return ""


def build_time_ms() -> int:
    """镜像构建时间（毫秒）；读不到返回 0。"""
    lines = _build_lines()
    if len(lines) < 2:
        return 0
    raw = lines[1].strip()
    try:
        return int(float(raw) * 1000)
    except ValueError:
        # 也兼容 ISO 时间（手工写进 .build-info 的情况）
        try:
            from datetime import datetime
            return int(datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp() * 1000)
        except Exception:  # noqa: BLE001
            return 0


def short(sha: str) -> str:
    s = str(sha or "")
    return s[:7] if s else "未知"


def uptime_seconds() -> int:
    return max(0, int(time.time() - STARTED_AT))


def uptime_text() -> str:
    sec = uptime_seconds()
    if sec < 60:
        return f"{sec} 秒"
    if sec < 3600:
        return f"{sec // 60} 分钟"
    if sec < 86400:
        return f"{sec // 3600} 小时 {sec % 3600 // 60} 分钟"
    return f"{sec // 86400} 天 {sec % 86400 // 3600} 小时"


def build_time_text(fmt="%Y-%m-%d %H:%M") -> str:
    ms = build_time_ms()
    if not ms:
        return "未知"
    return time.strftime(fmt, time.localtime(ms / 1000))


def python_version() -> str:
    return platform.python_version()


def public_lines() -> list[str]:
    """所有人都能看：不暴露 commit，避免把"这次跑的是哪个版本"直接告诉外人。"""
    lines = [f"🤖 <b>FakaBot</b> v{__version__}"]
    built = build_time_text("%Y-%m-%d")
    if built != "未知":
        lines.append(f"构建 {built}")
    return lines


def admin_lines() -> list[str]:
    """管理员额外看：commit、构建时间、运行时长、Python 版本。"""
    sha = local_sha()
    return [
        f"commit <code>{short(sha)}</code>",
        f"构建 {build_time_text()}",
        f"已运行 {uptime_text()}",
        f"Python {python_version()}",
    ]
