"""面板「环境」页：BOT_TOKEN / 管理员 / 代理 / 监听 / 检查间隔 可在 web 里改。

用法: python test_env.py
"""
import asyncio
import os
import shutil
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="fakabot-env-"))
os.environ["DB_PATH"] = str(_TMP / "test.db")
os.environ["ADMIN_TG_ID"] = "10001"
os.environ["PAYMENT_ENABLED"] = "0"
os.environ["ADMIN_PASSWORD"] = "admin-test-pw"
os.environ["BOT_TOKEN"] = "111111:from-env-token"

from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

import admin_auth  # noqa: E402
import admin_web  # noqa: E402
import db  # noqa: E402
import http_server  # noqa: E402
import runtime  # noqa: E402
import service  # noqa: E402
import updater  # noqa: E402
from config import ADMIN_TG_ID  # noqa: E402

PASSED = []


def ok(label: str) -> None:
    PASSED.append(label)
    print(f"[PASS] {label}")


async def main() -> None:
    db.get_conn()
    app = http_server.create_app()
    client = TestClient(TestServer(app))
    await client.start_server()
    ck = {admin_web.COOKIE_NAME: admin_auth.make_session(ADMIN_TG_ID)}

    # ---------- 1. 默认值来自 .env ----------
    assert runtime.admin_tg_id() == ADMIN_TG_ID
    assert runtime.bot_token() == "111111:from-env-token"
    assert runtime.http_port() == 8899
    assert runtime.update_check_minutes() == 5
    assert runtime.base_url().startswith("http://")
    ok("没在面板改过时，全部回落到 .env")

    # ---------- 2. 面板页 ----------
    r = await client.get("/admin/env", cookies=ck)
    html = await r.text()
    assert r.status == 200
    for needle in ("BOT_TOKEN（留空＝不改）", "管理员 Telegram ID", "Telegram 代理",
                   "监听地址", "监听端口", "自动检查更新的间隔", "保存并重启", "仅重启"):
        assert needle in html, needle
    assert "from-env-token" not in html, "token 不能明文回显"
    assert "111111" not in html or "…" in html
    ok("环境页渲染完整，BOT_TOKEN 只显示掩码不回显明文")

    # ---------- 3. 保存 ----------
    r = await client.post(
        "/admin/env",
        data={
            "bot_token": "222222:new-token-value",
            "admin_tg_id": "10001",
            "proxy_url": "socks5://127.0.0.1:1080",
            "http_host": "0.0.0.0",
            "http_port": "9000",
            "update_check_minutes": "15",
        },
        cookies=ck, allow_redirects=False,
    )
    assert r.status == 302 and "k=ok" in r.headers["Location"], r.headers["Location"]
    assert runtime.bot_token() == "222222:new-token-value"
    assert runtime.proxy_url() == "socks5://127.0.0.1:1080"
    assert runtime.http_host() == "0.0.0.0"
    assert runtime.http_port() == 9000
    assert runtime.update_check_minutes() == 15
    ok("面板改完立刻写进库（runtime 读到的是新值）")

    r = await client.get("/admin/env", cookies=ck)
    assert "面板" in await r.text()
    ok("改过的项在页面上标成「面板」，看得出覆盖了 .env")

    # ---------- 4. 检查间隔真的影响更新循环 ----------
    assert updater.interval() == 15 * 60
    runtime.set_value("env_update_check_minutes", "0")
    assert runtime.update_check_minutes() == 0
    runtime.set_value("env_update_check_minutes", "5")
    ok("更新检查间隔跟着设置走（15 分钟 → 900 秒，0 ＝ 关闭）")

    # ---------- 5. 校验 ----------
    r = await client.post("/admin/env", data={"http_port": "0"}, cookies=ck, allow_redirects=False)
    assert r.status == 302 and "k=bad" in r.headers["Location"]
    r = await client.post("/admin/env", data={"admin_tg_id": "abc"}, cookies=ck, allow_redirects=False)
    assert r.status == 302 and "k=bad" in r.headers["Location"]
    r = await client.post("/admin/env", data={"update_check_minutes": "99999"}, cookies=ck, allow_redirects=False)
    assert r.status == 302 and "k=ok" in r.headers["Location"]
    assert runtime.update_check_minutes() == 1440, "超范围要夹到 1440，不能存个天文数字"
    runtime.set_value("env_update_check_minutes", "5")
    ok("端口 / 管理员 ID / 间隔都有校验（越界夹紧，非法直接拒绝）")

    # BOT_TOKEN 留空 = 不改
    before = runtime.bot_token()
    r = await client.post("/admin/env", data={"bot_token": ""}, cookies=ck, allow_redirects=False)
    assert runtime.bot_token() == before
    ok("BOT_TOKEN 留空保存 = 不动它（不会把 token 清成空）")

    # ---------- 6. 重启钩子 ----------
    calls = []
    original = service.schedule_restart
    service.schedule_restart = lambda *a, **k: calls.append(1)
    try:
        r = await client.post("/admin/env", data={"restart": "1"}, cookies=ck, allow_redirects=False)
        assert r.status == 302 and "k=ok" in r.headers["Location"]
        assert len(calls) == 1, calls
        r = await client.post("/admin/restart", cookies=ck, allow_redirects=False)
        assert r.status == 302 and len(calls) == 2, calls
    finally:
        service.schedule_restart = original
    ok("「保存并重启」和「仅重启」都会触发重启钩子（真进程不会被测试杀掉）")

    logs = [lg["action"] for lg in db.recent_logs(40)]
    assert "env.save" in logs and "service.restart" in logs
    ok("改环境 / 重启都写 admin_logs")

    # ---------- 7. 改管理员 ID 立即生效 ----------
    r = await client.post("/admin/env", data={"admin_tg_id": "20002"}, cookies=ck, allow_redirects=False)
    assert r.status == 302
    assert runtime.admin_tg_id() == 20002
    r = await client.get("/admin", cookies=ck, allow_redirects=False)
    assert r.status == 302 and "/admin/login" in r.headers["Location"], "旧 admin 的会话应当被拒"
    new_ck = {admin_web.COOKIE_NAME: admin_auth.make_session(20002)}
    r = await client.get("/admin", cookies=new_ck)
    assert r.status == 200
    ok("改了管理员 ID 立刻生效：旧 ID 的会话进不来，新 ID 能进")

    # 非法值回落 .env，避免把自己锁死
    db.set_setting("env_admin_tg_id", "0")
    assert runtime.admin_tg_id() == ADMIN_TG_ID
    db.set_setting("env_admin_tg_id", "20002")
    ok("ID 填 0 会回落到 .env 的值（不会把自己锁在门外）")

    # ---------- 8. 一键安装/卸载脚本 ----------
    for name in ("install.sh", "uninstall.sh", "deploy.sh"):
        p = Path(name)
        assert p.exists(), name
        raw = p.read_bytes()
        assert b"\r\n" not in raw, f"{name} 有 CRLF，Linux 上会报 syntax error"
        assert raw.startswith(b"#!"), f"{name} 缺 shebang"
    ok("install.sh / uninstall.sh / deploy.sh 存在、有 shebang、是 LF 换行")

    await client.close()
    print(f"\n[PASS] 全部 {len(PASSED)} 项通过")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    finally:
        shutil.rmtree(_TMP, ignore_errors=True)
