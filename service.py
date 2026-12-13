"""进程级动作：重启自己。

容器里没有 docker 权限（也不该有），所以「重启服务」= 让进程退出，
靠 docker-compose 的 `restart: unless-stopped` 把它拉起来（约 2 秒）。
在宿主机直接 `python main.py` 跑的话，退出就是退出，需要自己再拉起来。
"""
import asyncio
import logging
import os
from pathlib import Path

# 退出前留一点时间把 HTTP 响应发回浏览器
RESTART_DELAY = 1.0


def in_docker() -> bool:
    return Path("/.dockerenv").exists() or os.getenv("FAKABOT_IN_DOCKER") == "1"


def schedule_restart(delay: float = RESTART_DELAY) -> None:
    """延迟几秒后退出进程。写日志是为了重启后能对上时间点。"""
    logging.warning("收到重启请求，%.0f 秒后退出进程", delay)
    try:
        loop = asyncio.get_event_loop()
        loop.call_later(delay, os._exit, 0)
    except Exception:  # noqa: BLE001 - 连事件循环都没有就直接退
        os._exit(0)
