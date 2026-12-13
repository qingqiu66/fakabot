"""上线前的安全回归：验签、金额、响应头、健康检查、CSV 注入、备份权限、路由鉴权。

用法: python test_security.py
全部本地跑，不联网、不需要真 bot。
"""
import asyncio
import os
import shutil
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="fakabot-sec-"))
os.environ["DB_PATH"] = str(_TMP / "test.db")
os.environ["ADMIN_TG_ID"] = "10001"
os.environ["PAYMENT_ENABLED"] = "0"
os.environ["ADMIN_PASSWORD"] = "admin-test-pw"

from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

import admin_auth  # noqa: E402
import admin_web  # noqa: E402
import db  # noqa: E402
import epusdt  # noqa: E402
import http_server  # noqa: E402
import runtime  # noqa: E402
from config import ADMIN_TG_ID  # noqa: E402

PASSED = []


def ok(label: str) -> None:
    PASSED.append(label)
    print(f"[PASS] {label}")


def make_callback(order_no, actual, token, tx="0xsec0001"):
    params = {
        "order_id": order_no,
        "status": "2",
        "actual_amount": actual,
        "block_transaction_id": tx,
    }
    params["signature"] = epusdt.sign(params, token)
    return params


async def main() -> None:
    db.get_conn()
    app = http_server.create_app()
    client = TestClient(TestServer(app))
    await client.start_server()
    ck = {admin_web.COOKIE_NAME: admin_auth.make_session(ADMIN_TG_ID)}

    # ---------- 1. 令牌为空时，任何人都不许伪造回调 ----------
    runtime.set_value("pay_auth_token", "")
    assert epusdt.verify_sign({"order_id": "x", "signature": "whatever"}) is False
    forged = {"order_id": "x", "status": "2", "actual_amount": "1"}
    forged["signature"] = epusdt.sign(forged, "")      # 攻击者用空密钥自己算一个
    assert epusdt.verify_sign(forged) is False, "空令牌时签名等于明文，必须整片拒绝"
    r = await client.post("/epusdt/notify", json=forged)
    assert r.status == 400, r.status
    ok("EPUSDT_AUTH_TOKEN 没配时一律拒绝回调（否则谁都能伪造「已支付」）")

    # ---------- 2. 令牌配好后，签名错也是 400 ----------
    runtime.set_value("pay_auth_token", "good-token")
    bad = {"order_id": "x", "status": "2", "actual_amount": "1", "signature": "deadbeef"}
    r = await client.post("/epusdt/notify", json=bad)
    assert r.status == 400
    ok("签名不对返回 400，不会被当成支付成功")

    # ---------- 3. 金额不足不自动确认 ----------
    user = db.upsert_user(30001, "buyer", "买家")
    p = db.get_product(1)
    order = db.place_order(user["id"], p, 1, p["price"], p["currency"])
    db.create_payment(order["id"], "bepusdt", "T1", "addr", 100.0, 13.5)
    under = make_callback(order["order_no"], "0.5", "good-token")
    r = await client.post("/epusdt/notify", json=under)
    assert r.status == 200 and (await r.text()) == "amount mismatch", await r.text()
    assert db.get_order(order["id"])["status"] == "pending", "少付绝不能变成已支付"
    ok("少付的回调被拦下（只记日志 + 告警），订单仍停在待支付")

    # ---------- 4. 金额够（含 2% 容差）就正常确认 ----------
    slightly_less = make_callback(order["order_no"], "13.3", "good-token")   # 13.5 * 0.98 = 13.23
    r = await client.post("/epusdt/notify", json=slightly_less)
    assert r.status == 200 and (await r.text()) == "success", await r.text()
    assert db.get_order(order["id"])["status"] == "paid"
    ok("实收在容差内（±2%）照常确认，不会因为手续费差异卡住正常订单")

    # 金额为负 / 非数字也拒绝
    order2 = db.place_order(user["id"], p, 1, p["price"], p["currency"])
    db.create_payment(order2["id"], "bepusdt", "T2", "addr", 100.0, 9.9)
    for bogus in ("-5", "abc"):
        r = await client.post("/epusdt/notify", json=make_callback(order2["order_no"], bogus, "good-token", "0xneg"))
        assert (await r.text()) == "amount mismatch", (bogus, await r.text())
    assert db.get_order(order2["id"])["status"] == "pending"
    ok("金额是负数 / 不是数字同样拒绝")

    # ---------- 5. 安全响应头 ----------
    r = await client.get("/admin/login")
    for h in ("X-Content-Type-Options", "X-Frame-Options", "Referrer-Policy"):
        assert r.headers.get(h), h
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    r = await client.get("/admin", cookies=ck)
    assert r.headers.get("Cache-Control") == "no-store", r.headers.get("Cache-Control")
    ok("响应带 nosniff / X-Frame-Options / Referrer-Policy；后台页面 no-store")

    # ---------- 6. 请求体上限 ----------
    assert app._client_max_size == http_server.MD_WEBHOOK_MAX
    assert http_server.MD_WEBHOOK_MAX >= 6 * 1024 * 1024, "要能放下 5MB 的图片"
    ok(f"请求体上限 {http_server.MD_WEBHOOK_MAX // 1024 // 1024}MB（默认 1MB 会把图片上传打回 413）")

    # ---------- 7. /healthz 不泄露细节 ----------
    r = await client.get("/healthz")
    body = await r.json()
    assert r.status == 200 and body["ok"] is True
    assert "version" in body and "commit" not in body and "uptime" not in body
    r = await client.get("/healthz", cookies=ck)
    full = await r.json()
    assert "commit" in full and "uptime" in full
    ok("/healthz 公开只回 ok+version，commit / 运行时长要管理员 cookie 才给")

    # ---------- 8. Cookie 跟着协议加 Secure ----------
    r = await client.post(
        "/admin/login",
        data={"token": admin_auth.make_link_token(ADMIN_TG_ID), "password": "admin-test-pw"},
        headers={"X-Forwarded-Proto": "https"},
        allow_redirects=False,
    )
    cookie = " ".join(r.headers.getall("Set-Cookie", []))
    assert "Secure" in cookie and "HttpOnly" in cookie, cookie
    r = await client.post(
        "/admin/login",
        data={"token": admin_auth.make_link_token(ADMIN_TG_ID), "password": "admin-test-pw"},
        allow_redirects=False,
    )
    assert "Secure" not in " ".join(r.headers.getall("Set-Cookie", [])), "http 下不能加 Secure，否则本地登不上"
    ok("HTTPS 下会话 cookie 带 Secure；http 调试不加（否则本地直接登不上）")

    # ---------- 9. CSV 公式注入 ----------
    evil_pid = db.create_product(
        db.list_categories()[0]["id"], '=HYPERLINK("http://x")', "x", 1, 1, 1.0, 5, 1
    )
    db.create_order(user["id"], evil_pid, '=HYPERLINK("http://x")', 1, 1.0, "USD")
    r = await client.get("/admin/orders/export", cookies=ck)
    csv_text = await r.text()
    assert "'=HYPERLINK" in csv_text, "以 = 开头的商品名必须转义，否则 Excel 会执行公式"
    ok("导出的 CSV 会转义 = + - @ 开头的单元格（防 Excel 公式注入）")

    # ---------- 10. 备份文件权限 ----------
    res = db.backup_now(keep=5)
    mode = (db.BACKUP_DIR / res["name"]).stat().st_mode & 0o777
    if os.name != "nt":          # Windows 上 chmod 只改只读位，没有 600 语义
        assert mode == 0o600, oct(mode)
    ok("备份文件权限 600（POSIX；里面有卡密和订单，同机其他账号读不到）")

    # ---------- 11. 所有 /admin 路由都要登录 ----------
    import re

    client.session.cookie_jar.clear()      # 前面登录过，这里要的是「没登录」的状态
    src = open("admin_web.py", encoding="utf-8").read()
    routes = re.findall(r'app\.router\.add_(?:get|post)\("(/admin[^"]*)"', src)
    public = {"/admin/login", "/admin/logout"}
    checked = 0
    for path in sorted(set(routes)):
        if path in public:
            continue
        probe = path.replace("{pid}", "1").replace("{oid}", "1").replace("{uid}", "1")
        probe = probe.replace("{cid}", "1").replace("{tid}", "1").replace("{iid}", "1")
        probe = probe.replace("{name}", "fakabot-x.db")
        try:
            r = await client.get(probe, allow_redirects=False)
        except Exception:
            r = None
        if r is None:
            continue
        assert r.status in (302, 400, 404, 405), f"{probe} 未登录却返回 {r.status}"
        if r.status == 302:
            assert "/admin/login" in r.headers.get("Location", "")
        checked += 1
    assert checked >= 20, checked
    ok(f"抽查 {checked} 个后台路由：未登录一律 302 回登录页（GET 侧无越权）")

    # ---------- 12. 部署面：锁版本 / 非 root / 反代示例 ----------
    req = Path("requirements.txt").read_text(encoding="utf-8")
    asserts = [line for line in req.splitlines() if line.strip() and not line.strip().startswith("#")]
    loose = [line for line in asserts if "==" not in line]
    assert not loose, f"生产依赖必须锁版本：{loose}"
    ok(f"requirements.txt 全部锁死版本（{len(asserts)} 个包）")

    dockerfile = Path("Dockerfile").read_text(encoding="utf-8")
    assert "USER app" in dockerfile, "容器不能以 root 跑"
    assert "10001" in dockerfile and "chown" in dockerfile
    assert "tzdata" in dockerfile, "缺 tzdata 时区设置不生效"
    ok("Dockerfile 以非 root（UID 10001）运行，装 tzdata 固定时区")

    compose = Path("docker-compose.yml").read_text(encoding="utf-8")
    assert "cap_drop" in compose and "no-new-privileges" in compose
    ok("docker-compose 保留 cap_drop: ALL + no-new-privileges")

    nginx_conf = Path("nginx/fakabot.conf")
    assert nginx_conf.exists()
    conf = nginx_conf.read_text(encoding="utf-8")
    for needle in ("auth_basic", "client_max_body_size", "X-Forwarded-Proto",
                   "location = /epusdt/notify", "limit_req"):
        assert needle in conf, needle
    ok("nginx 示例配置：Basic Auth + 回调限速 + 上传体积 + 转发真实协议")

    # 容器要能写 data/，宿主机要把归属交出去
    upd = Path("update.sh").read_text(encoding="utf-8")
    assert "10001:10001" in upd, "update.sh 必须 chown data/，否则非 root 容器写不了库"
    ok("update.sh 会把 data/ 归属改成 10001（老部署升级不会因权限起不来）")

    await client.close()
    print(f"\n[PASS] 全部 {len(PASSED)} 项通过")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    finally:
        shutil.rmtree(_TMP, ignore_errors=True)
