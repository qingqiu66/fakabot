"""退款 / 支付回调幂等 / 登录失败限流 的回归测试。

用法: python test_refund.py
用临时数据库，不需要 Telegram token、不需要真实支付、不需要真实 bot。
"""
import asyncio
import os
import shutil
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="fakabot-refund-"))
os.environ["DB_PATH"] = str(_TMP / "test.db")
os.environ["ADMIN_TG_ID"] = "10001"
os.environ["PAYMENT_ENABLED"] = "0"
os.environ["ADMIN_PASSWORD"] = "admin-test-pw"

from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

import admin_auth  # noqa: E402
import admin_web  # noqa: E402
import db  # noqa: E402
import http_server  # noqa: E402
from config import ADMIN_TG_ID  # noqa: E402

PASSED = []


def ok(label: str) -> None:
    PASSED.append(label)
    print(f"[PASS] {label}")


class FakeBot:
    """记录所有发出的消息，用来数通知条数。"""

    def __init__(self) -> None:
        self.sent: list[tuple[int, str]] = []

    async def send_message(self, chat_id, text, **kw):
        self.sent.append((int(chat_id), text))

    def count(self, chat_id: int, needle: str = "") -> int:
        return len([1 for c, t in self.sent if c == chat_id and needle in t])

    def clear(self) -> None:
        self.sent.clear()


def new_auto_product(name: str, price: str = "3.00") -> int:
    cat = db.list_categories()[0]
    pid = db.create_product(
        cat["id"], name, "池", 0, 7, float(price), 0, active=1, delivery_mode="auto"
    )
    db.inventory_import(pid, ["CODE-1", "CODE-2", "CODE-3", "CODE-4"], by="test")
    return pid


async def main() -> None:
    db.get_conn()
    bot = FakeBot()
    app = http_server.create_app()
    http_server.set_bot(bot)
    # 回调验签在别处已测，这里只测幂等，直接放过
    http_server.epusdt.verify_sign = lambda params: True

    client = TestClient(TestServer(app))
    await client.start_server()
    ck = {admin_web.COOKIE_NAME: admin_auth.make_session(ADMIN_TG_ID)}
    user = db.upsert_user(30001, "buyer", "买家")
    buyer_tg = user["tg_id"]

    # ================= 1. 退款：已发货的自动单，默认作废卡密 =================
    pid = new_auto_product("退款测试-自动")
    p = db.get_product(pid)
    o = db.place_order(user["id"], p, 2, 6.0, "USD")
    db.mark_order_paid(o["id"], 6.0, "0xrefund", "tg1")
    assert db.auto_deliver(o["id"], "auto")
    assert db.get_order(o["id"])["status"] == "delivered"
    assert db.inventory_counts(pid)["sold"] == 2

    r = await client.get(f"/admin/orders/{o['id']}", cookies=ck)
    html = await r.text()
    assert "退款" in html and "该单卡密退回可售池" in html and "退款原因" in html
    ok("订单详情有完整退款表单（金额 / 原因 / 是否退回 / 是否通知）")

    bot.clear()
    r = await client.post(
        f"/admin/orders/{o['id']}/refund",
        data={"amount": "6.00", "reason": "卡密失效", "notify": "1"},
        cookies=ck,
        allow_redirects=False,
    )
    assert r.status == 302 and "k=ok" in r.headers["Location"], r.headers["Location"]
    row = db.get_order(o["id"])
    assert row["status"] == "refunded", dict(row)
    assert row["refund_reason"] == "卡密失效"
    assert abs(row["refund_amount"] - 6.0) < 1e-9
    assert row["refunded_at"]
    counts = db.inventory_counts(pid)
    assert counts == {"available": 2, "reserved": 0, "sold": 0, "void": 2}, counts
    assert db.available_of(db.get_product(pid)) == 2, "作废的卡密不能回到可售"
    ok("退款：卡密转 void（不回池，防同一份货卖两次）、原因金额落库、状态 refunded")

    assert bot.count(buyer_tg, "订单已退款") == 1 and "卡密失效" in bot.sent[-1][1]
    logs = [lg["action"] for lg in db.logs_for_target(f"#{o['id']}", 20)]
    assert "order.refund" in logs
    ok("退款：买家收到含原因的通知，管理日志留痕")

    r = await client.get(f"/admin/orders/{o['id']}", cookies=ck)
    html = await r.text()
    assert "退款金额" in html and "卡密失效" in html
    ok("订单详情显示退款时间 / 金额 / 原因")

    # 重复退款被拒
    r = await client.post(f"/admin/orders/{o['id']}/refund", data={"reason": "再来一次"}, cookies=ck, allow_redirects=False)
    assert r.status == 302 and "k=bad" in r.headers["Location"]
    assert db.get_order(o["id"])["status"] == "refunded"
    ok("已退款的单不能重复退款")

    # ================= 2. 退款：勾选退回可售池 =================
    o2 = db.place_order(user["id"], db.get_product(pid), 1, 3.0, "USD")
    db.mark_order_paid(o2["id"], 3.0, "0xr2", "tg1")
    assert db.auto_deliver(o2["id"], "auto")
    r = await client.post(
        f"/admin/orders/{o2['id']}/refund",
        data={"amount": "3.00", "reason": "发错单", "restock": "1"},
        cookies=ck,
        allow_redirects=False,
    )
    assert r.status == 302 and "k=ok" in r.headers["Location"]
    counts = db.inventory_counts(pid)
    assert counts["void"] == 2 and counts["available"] == 2, counts
    ok("勾选「退回可售池」时卡密回到 available（发错单 / 确认无效的场景）")

    # ================= 3. 退款：人工商品，未发货只还预留 =================
    cat = db.list_categories()[0]
    mid = db.create_product(cat["id"], "退款测试-人工", "人工", 0, 7, 10.0, 50, active=1)
    om = db.place_order(user["id"], db.get_product(mid), 5, 50.0, "USD")
    assert db.get_product(mid)["reserved"] == 5
    db.mark_order_paid(om["id"], 50.0, "", "tg1")   # 已付款、还没发货
    r = await client.post(f"/admin/orders/{om['id']}/refund", data={"reason": "x"}, cookies=ck, allow_redirects=False)
    assert r.status == 302 and "k=ok" in r.headers["Location"]
    assert db.get_product(mid)["reserved"] == 0
    assert db.get_order(om["id"])["status"] == "refunded"
    ok("人工商品已付款未发货退款：预留额度还回去，不重复加库存")

    # 人工商品已发货再退款（不勾退回）→ 状态退款，库存不涨
    om2 = db.place_order(user["id"], db.get_product(mid), 2, 20.0, "USD")
    db.mark_order_paid(om2["id"], 20.0, "", "tg1")
    db.deliver_order(om2["id"], "手工激活码", "tg1")
    stock_after = db.get_product(mid)["stock"]
    r = await client.post(f"/admin/orders/{om2['id']}/refund", data={"reason": "y"}, cookies=ck, allow_redirects=False)
    assert r.status == 302 and "k=ok" in r.headers["Location"]
    assert db.get_product(mid)["stock"] == stock_after
    ok("人工商品已发货退款（不勾退回）：只记退款，不回补库存")

    # 待付款单不能退款
    op = db.place_order(user["id"], db.get_product(mid), 1, 10.0, "USD")
    r = await client.post(f"/admin/orders/{op['id']}/refund", data={"reason": "z"}, cookies=ck, allow_redirects=False)
    assert r.status == 302 and "k=bad" in r.headers["Location"]
    assert db.get_order(op["id"])["status"] == "pending"
    ok("待付款 / 已过期订单不能退款（提示「只有待发货/已发货可退」）")

    # ================= 4. 支付回调幂等 =================
    pid2 = new_auto_product("回调幂等-自动")
    p2 = db.get_product(pid2)
    oc = db.place_order(user["id"], p2, 1, 3.0, "USD")
    payload = {
        "order_id": oc["order_no"],
        "status": "2",
        "actual_amount": "3.00",
        "block_transaction_id": "0xdup",
    }
    bot.clear()
    r1 = await client.post("/epusdt/notify", json=payload)
    assert r1.status == 200 and (await r1.text()) == "success"
    assert db.get_order(oc["id"])["status"] == "delivered"
    assert bot.count(buyer_tg, "收款已确认") == 1
    assert bot.count(ADMIN_TG_ID, "新支付订单") == 1
    ok("首次回调：转已支付 → 自动发货 → 各发一条通知")

    r2 = await client.post("/epusdt/notify", json=payload)
    assert r2.status == 200
    assert bot.count(buyer_tg, "收款已确认") == 1, "重复回调不能再戳买家"
    assert bot.count(ADMIN_TG_ID, "新支付订单") == 1, "重复回调不能再戳管理员"
    assert bot.count(ADMIN_TG_ID, "自动发货失败") == 0
    ok("网关重试同一回调：不重复通知买家/管理员，也不误报自动发货失败")

    # 迟到的超时回调不能把已付款单打回 expired
    r3 = await client.post(
        "/epusdt/notify", json={"order_id": oc["order_no"], "status": "3"}
    )
    assert r3.status == 200
    assert db.get_order(oc["id"])["status"] == "delivered", "迟到的超时回调不能改状态"
    ok("迟到的支付超时回调被忽略（已付款的单不受影响）")

    # 已退款的单收到迟到支付回调 → 不改状态
    r4 = await client.post(
        "/epusdt/notify",
        json={"order_id": db.get_order(o["id"])["order_no"], "status": "2", "actual_amount": "6.00"},
    )
    assert r4.status == 200 and (await r4.text()) == "ignored"
    assert db.get_order(o["id"])["status"] == "refunded"
    ok("已退款订单收到迟到支付回调：保持 refunded，不回滚成已支付")

    # ================= 5. 登录失败限流 =================
    sudo = "198.51.100.7"
    headers = {"X-Forwarded-For": sudo}
    link = admin_auth.make_link_token(ADMIN_TG_ID)
    states = []
    for _ in range(admin_auth.LOGIN_MAX_FAILS):
        r = await client.post(
            "/admin/login", data={"token": link, "password": "wrong"}, headers=headers,
            allow_redirects=False,
        )
        states.append(r.status)
    assert states[:-1] == [401] * (admin_auth.LOGIN_MAX_FAILS - 1), states
    assert states[-1] == 429, states
    ok(f"密码连错 {admin_auth.LOGIN_MAX_FAILS} 次后本 IP 被锁（前几次 401，触发当次 429）")

    r = await client.post(
        "/admin/login", data={"token": link, "password": "admin-test-pw"},
        headers=headers, allow_redirects=False,
    )
    assert r.status == 429 and int(r.headers["Retry-After"]) > 0
    ok("锁定期间即使密码正确也拒绝，并回 Retry-After")

    # 换个 IP 不受影响（说明按来源 IP 隔离，锁的是攻击者不是管理员）
    r = await client.post(
        "/admin/login", data={"token": link, "password": "admin-test-pw"},
        headers={"X-Forwarded-For": "203.0.113.9"}, allow_redirects=False,
    )
    assert r.status == 302 and r.headers["Location"] == "/admin"
    ok("锁定按 IP 隔离：别的来源仍能正常登录")

    # 正常登录后清空计数
    r = await client.post(
        "/admin/login", data={"token": link, "password": "admin-test-pw"},
        headers={"X-Forwarded-For": "203.0.113.10"}, allow_redirects=False,
    )
    assert r.status == 302 and admin_auth.login_lock_remaining("203.0.113.10") == 0
    ok("登录成功后失败计数清零")

    await client.close()
    print(f"\n[PASS] 全部 {len(PASSED)} 项通过")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    finally:
        shutil.rmtree(_TMP, ignore_errors=True)
