"""管理后台测试：ML-DSA token + 密码 + Web 登录流程。

用法: python test_admin.py
用临时数据库，避免面板里改过的密码覆盖 .env 默认值。
"""
import asyncio
import os
import shutil
import tempfile
import time
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="fakabot-admin-"))
os.environ["DB_PATH"] = str(_TMP / "test.db")
os.environ["ADMIN_TG_ID"] = "10001"
os.environ["ADMIN_PASSWORD"] = "admin-test-pw"

import admin_auth  # noqa: E402
import admin_web  # noqa: E402
import db  # noqa: E402
from aiohttp import web  # noqa: E402
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402
from config import ADMIN_PASSWORD, ADMIN_TG_ID  # noqa: E402


async def main() -> None:
    db.get_conn()

    # 1. 链接 token（短随机串，存 DB）
    token = admin_auth.make_link_token(ADMIN_TG_ID)
    print("link token:", token)
    assert admin_auth.verify_link_token(token) == ADMIN_TG_ID
    assert admin_auth.verify_link_token("bad-token") is None
    print("[PASS] link token")

    # 2. 会话（短 token + ML-DSA 签名存 DB）
    session_token = admin_auth.make_session(ADMIN_TG_ID)
    assert admin_auth.verify_session(session_token) == ADMIN_TG_ID
    assert len(session_token) < 100  # cookie 短，避免 4096 限制
    print("[PASS] session (short cookie + ML-DSA sig in DB)")

    # 3. 密码（scrypt）
    assert admin_auth.verify_password(ADMIN_PASSWORD)
    assert not admin_auth.verify_password("wrong-pass")
    print("[PASS] password")

    # 3. Web 登录流程
    app = web.Application()
    admin_web.setup_routes(app)
    client = TestClient(TestServer(app))
    await client.start_server()

    r = await client.get(f"/admin/login?token={token}")
    text = await r.text()
    assert r.status == 200 and "管理后台登录" in text
    print("[PASS] login page")

    r = await client.post(
        "/admin/login",
        data={"token": token, "password": ADMIN_PASSWORD},
        allow_redirects=False,
    )
    assert r.status == 302 and r.headers.get("Location") == "/admin"
    print("[PASS] login submit -> redirect, Set-Cookie:", r.headers.getall("Set-Cookie", [])[:1])

    # 用 session token 访问面板（等价于登录后设置的那个 cookie）
    session_cookie = admin_auth.make_session(ADMIN_TG_ID)
    r = await client.get(
        "/admin", cookies={admin_web.COOKIE_NAME: session_cookie}
    )
    text = await r.text()
    print("dashboard status:", r.status)
    assert r.status == 200 and ("概览" in text or "最近订单" in text)
    print("[PASS] dashboard")

    r = await client.post(
        "/admin/login", data={"token": token, "password": "bad"}
    )
    assert r.status == 401
    print("[PASS] wrong password rejected")

    r = await client.get("/admin/login?token=invalid")
    assert r.status == 400
    print("[PASS] invalid link rejected")

    # 4. 登录链接：同时只允许一条 + 24 小时过期
    fresh = admin_auth.make_link_token(ADMIN_TG_ID)
    assert db.count_admin_links(ADMIN_TG_ID) == 1, db.count_admin_links(ADMIN_TG_ID)
    left = admin_auth.link_expires_at(fresh) - time.time()
    assert 23.9 * 3600 <= left <= 24 * 3600 + 60, left
    print("[PASS] 新链接默认 24 小时后过期，库里只有一条")

    newer = admin_auth.make_link_token(ADMIN_TG_ID)
    assert admin_auth.verify_link_token(fresh) is None, "发新链接后，旧链接必须立刻失效"
    assert admin_auth.verify_link_token(newer) == ADMIN_TG_ID
    assert db.count_admin_links(ADMIN_TG_ID) == 1, "同时只能存在一条"
    print("[PASS] 再发一次 /admin：旧链接失效，只剩新的这一条")

    r = await client.get(f"/admin/login?token={fresh}")
    assert r.status == 400, r.status
    r = await client.get(f"/admin/login?token={newer}")
    assert r.status == 200 and "管理后台登录" in await r.text()
    print("[PASS] 旧链接打开是 400「链接无效」，新链接正常")

    # 过期的链接（手改时间戳模拟 24 小时后）
    conn = db.get_conn()
    conn.execute("UPDATE admin_links SET expires_at = ?", (int(time.time()) - 60,))
    conn.commit()
    assert admin_auth.verify_link_token(newer) is None
    r = await client.get(f"/admin/login?token={newer}")
    assert r.status == 400
    print("[PASS] 超过 24 小时自动失效")

    # 重发链接不会踢掉已经登录的会话（会话和链接是两套）
    live = admin_auth.make_session(ADMIN_TG_ID)
    admin_auth.make_link_token(ADMIN_TG_ID)
    assert admin_auth.verify_session(live) == ADMIN_TG_ID
    print("[PASS] 重发链接不影响已登录的会话（否则每次刷新都得重新登录）")

    logs = [lg["action"] for lg in db.recent_logs(30)]
    assert "admin.link" in logs, logs[:10]
    print("[PASS] 每次签发登录链接都写进 admin_logs（谁、什么时候过期）")

    await client.close()
    print("[PASS] admin panel flow passed")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    finally:
        shutil.rmtree(_TMP, ignore_errors=True)
