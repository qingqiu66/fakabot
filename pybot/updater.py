"""版本检查 + 更新请求。

分工（有意为之）：

- **容器里只做两件事**：查远端最新 commit、写一个「请更新」的请求文件。
  容器不执行 `git pull`，更不碰 docker —— 把 docker.sock 挂进容器等于把宿主机 root 交出去。
- **真正拉代码并重建**由宿主机上的 `autoupdate.sh` 做（5 分钟一轮，或 cron）。

远端版本走 GitHub API，因为运行镜像里没有 git 二进制。
"""
from __future__ import annotations

import asyncio
import json
import logging
import subprocess
import time
from pathlib import Path

import aiohttp

import db
from config import (
    BASE_DIR,
    DB_PATH,
    GITHUB_BRANCH,
    GITHUB_REPO,
    GITHUB_TOKEN,
    UPDATE_CHECK_MINUTES,
)

log = logging.getLogger("fakabot.update")

# 检查间隔（秒）：默认 5 分钟
INTERVAL = max(60, int(UPDATE_CHECK_MINUTES or 5) * 60)
API = "https://api.github.com/repos/{repo}/commits/{branch}"
REQUEST_FILE = Path(DB_PATH).parent / "update.request"

# admin_settings 里用的 key
K_LOCAL = "update_local_sha"
K_REMOTE = "update_remote_sha"
K_CHECKED = "update_checked_at"
K_AVAILABLE = "update_available"
K_NOTIFIED = "update_notified_sha"
K_ERROR = "update_error"


def short(sha: str) -> str:
    s = str(sha or "")
    return s[:7] if s else "未知"


# ---------------- 版本 ----------------

def local_sha() -> str:
    """当前跑的是哪个 commit。

    构建时 `update.sh` 会把 `git rev-parse HEAD` 写进 `.build-info` 并 COPY 进镜像；
    本机直接跑源码时退回到 `git rev-parse`。
    """
    info = BASE_DIR / ".build-info"
    try:
        if info.exists():
            sha = info.read_text(encoding="utf-8").strip().split()[0]
            if sha:
                return sha
    except Exception:  # noqa: BLE001
        pass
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


async def remote_sha(timeout: int = 10) -> tuple[str, str]:
    """远端分支最新 commit。返回 (sha, 错误信息)。"""
    url = API.format(repo=GITHUB_REPO, branch=GITHUB_BRANCH)
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "fakabot-updater",
    }
    if GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {GITHUB_TOKEN}"
    try:
        client_timeout = aiohttp.ClientTimeout(total=timeout)
        async with aiohttp.ClientSession(timeout=client_timeout) as sess:
            async with sess.get(url, headers=headers) as resp:
                if resp.status != 200:
                    return "", f"GitHub 返回 {resp.status}"
                data = await resp.json()
        sha = str((data or {}).get("sha") or "")
        if not sha:
            return "", "GitHub 响应里没有 sha"
        return sha, ""
    except asyncio.TimeoutError:
        return "", "检查超时"
    except Exception as exc:  # noqa: BLE001
        return "", f"{type(exc).__name__}: {exc}"


# ---------------- 状态 ----------------

def status() -> dict:
    """面板要展示的全部内容（纯读，不联网）。"""
    local = db.get_setting(K_LOCAL) or local_sha()
    remote = db.get_setting(K_REMOTE) or ""
    checked = db.get_setting(K_CHECKED) or ""
    avail = db.get_setting(K_AVAILABLE)
    try:
        checked_ms = int(checked) if checked else 0
    except ValueError:
        checked_ms = 0
    return {
        "local": local,
        "local_short": short(local),
        "remote": remote,
        "remote_short": short(remote),
        "checked_at": checked_ms,
        "available": None if avail in (None, "") else avail == "1",
        "error": db.get_setting(K_ERROR) or "",
        "interval": INTERVAL,
        "pending": pending_request(),
        "repo": GITHUB_REPO,
        "branch": GITHUB_BRANCH,
    }


async def check(notify_admin: bool = False) -> dict:
    """查一次远端并落库。返回 status()。"""
    local = local_sha()
    sha, err = await remote_sha()
    now = int(time.time() * 1000)

    if local:
        db.set_setting(K_LOCAL, local)
    db.set_setting(K_CHECKED, str(now))
    if err:
        db.set_setting(K_ERROR, err)
        log.warning("检查更新失败: %s", err)
        return status()

    db.delete_setting(K_ERROR)
    db.set_setting(K_REMOTE, sha)
    avail = bool(local) and sha != local
    db.set_setting(K_AVAILABLE, "1" if avail else "0")

    if avail and notify_admin and db.get_setting(K_NOTIFIED) != sha:
        db.set_setting(K_NOTIFIED, sha)
        try:
            import notify as notify_mod
            await notify_mod.send_admin(
                "🚀 <b>有新版本可更新</b>\n\n"
                f"当前：<code>{short(local)}</code>\n"
                f"远端：<code>{short(sha)}</code>\n\n"
                "在宿主机跑 <code>./update.sh</code>，"
                "或到面板「设置 → 版本与更新」点「立即更新」。"
            )
        except Exception:  # noqa: BLE001 - 通知失败不影响检查结果
            log.exception("新版本通知发送失败")
    return status()


async def check_loop() -> None:
    """每 INTERVAL 秒查一次。失败不退出，下一轮继续。"""
    if UPDATE_CHECK_MINUTES <= 0:
        log.info("自动更新检查已关闭（UPDATE_CHECK_MINUTES=0）")
        return
    # 启动后先等 30 秒，别和启动日志抢
    await asyncio.sleep(30)
    while True:
        try:
            st = await check(notify_admin=True)
            if st["available"]:
                log.info("发现新版本 %s（当前 %s）", st["remote_short"], st["local_short"])
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - 一轮失败不能停掉循环
            log.exception("更新检查循环异常")
        await asyncio.sleep(INTERVAL)


# ---------------- 更新请求（给宿主机守护进程看的） ----------------

def request_update(by: str = "admin") -> dict:
    """写一个请求文件。宿主机上的 autoupdate.sh 看到就会拉代码重建。"""
    payload = {
        "at": int(time.time() * 1000),
        "by": str(by or "admin"),
        "local": local_sha(),
        "remote": db.get_setting(K_REMOTE) or "",
    }
    try:
        REQUEST_FILE.parent.mkdir(parents=True, exist_ok=True)
        REQUEST_FILE.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        log.warning("写更新请求失败: %s", exc)
        return {"ok": False, "error": str(exc), **payload}
    db.log_action("update.request", "system", f"{by} 请求更新", by)
    return {"ok": True, **payload}


def pending_request() -> dict | None:
    try:
        if REQUEST_FILE.exists():
            data = json.loads(REQUEST_FILE.read_text(encoding="utf-8") or "{}")
            return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001 - 文件坏了当没有
        pass
    return None


def clear_request() -> None:
    try:
        REQUEST_FILE.unlink(missing_ok=True)
    except Exception:  # noqa: BLE001
        pass
