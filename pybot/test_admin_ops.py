"""管理面板作业流程测试：手动发货 / 手动收款 / 改状态 / 备注 / 删除 / 支付配置 / 连通性测试。

用法: python test_admin_ops.py
用临时数据库，不碰 data/fakabot.db，不需要 Telegram token。
"""
import asyncio
import os
import shutil
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="fakabot-ops-"))
os.environ["DB_PATH"] = str(_TMP / "test.db")
os.environ["ADMIN_TG_ID"] = "10001"
os.environ["PAYMENT_ENABLED"] = "0"
os.environ["EPUSDT_URL"] = "http://127.0.0.1:18080"
os.environ["EPUSDT_AUTH_TOKEN"] = "test-token"
os.environ["HTTP_PORT"] = "18899"

from aiohttp import web  # noqa: E402
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

import admin_auth  # noqa: E402
import admin_web  # noqa: E402
import db  # noqa: E402
import epusdt  # noqa: E402
import http_server  # noqa: E402
import mock_epusdt  # noqa: E402
import notify  # noqa: E402
import runtime  # noqa: E402
from config import ADMIN_TG_ID  # noqa: E402

PASSED = []


def ok(label: str) -> None:
    PASSED.append(label)
    print(f"[PASS] {label}")


def new_order(tg_id: int = 20002) -> dict:
    user = db.upsert_user(tg_id, "buyer", "Buyer")
    cat = db.list_categories()[0]
    p = db.list_products(cat["id"])[0]
    return db.create_order(user["id"], p["id"], p["name"], 2, round(p["price"] * 2, 2), p["currency"])


async def main() -> None:
    db.get_conn()

    app = web.Application()
    admin_web.setup_routes(app)
    client = TestClient(TestServer(app))
    await client.start_server()
    ck = {admin_web.COOKIE_NAME: admin_auth.make_session(ADMIN_TG_ID)}

    # ---------- 手动发货 ----------
    order = new_order()
    pid = order["product_id"]
    stock_before = db.get_product(pid)["stock"]

    r = await client.get(f"/admin/orders/{order['id']}", cookies=ck)
    text = await r.text()
    assert r.status == 200 and "手动发货" in text and "deliverContent" in text, r.status
    ok("订单详情页有手动发货表单")

    r = await client.post(
        f"/admin/orders/{order['id']}/deliver",
        data={"content": "eSIM 激活码 ABC-123\n激活链接 https://x.test/e/1", "notify": "1", "deduct": "1"},
        cookies=ck, allow_redirects=False,
    )
    assert r.status == 302, r.status
    o = db.get_order(order["id"])
    assert o["status"] == "delivered" and "ABC-123" in o["delivery_content"], dict(o)
    assert o["delivered_at"] and o["delivery_by"].startswith("tg"), dict(o)
    assert db.get_product(pid)["stock"] == stock_before - 2, "首次发货应扣库存"
    ok("手动发货：写内容 + 转已发货 + 扣库存 + 记录操作人")

    r = await client.post(
        f"/admin/orders/{order['id']}/deliver",
        data={"content": "补充说明：二维码已重发"}, cookies=ck, allow_redirects=False,
    )
    o = db.get_order(order["id"])
    assert o["delivery_content"] == "补充说明：二维码已重发"
    assert db.get_product(pid)["stock"] == stock_before - 2, "重复发货不重复扣库存"
    ok("重新编辑发货内容不重复扣库存")

    r = await client.get(f"/admin/orders/{order['id']}", cookies=ck)
    text = await r.text()
    assert "补充说明：二维码已重发" in text and "重发 Telegram 通知" in text
    ok("已发货内容回显 + 重发通知按钮")

    # 空内容发货被拦下
    order2 = new_order(20003)
    r = await client.post(
        f"/admin/orders/{order2['id']}/deliver", data={"content": ""},
        cookies=ck, allow_redirects=False,
    )
    assert r.status == 302 and "k=bad" in r.headers["Location"], r.headers.get("Location")
    ok("空发货内容被拒绝（带失败原因跳回）")

    # ---------- 手动确认收款 ----------
    r = await client.post(
        f"/admin/orders/{order2['id']}/paid",
        data={"actual": "9.00", "tx": "0xmanualtx"}, cookies=ck, allow_redirects=False,
    )
    assert r.status == 302
    o = db.get_order(order2["id"])
    assert o["status"] == "paid" and o["paid_at"], dict(o)
    pay = db.get_payment_by_order(order2["id"])
    assert pay and pay["provider"] == "manual" and pay["status"] == "paid", dict(pay or {})
    assert pay["block_tx"] == "0xmanualtx"
    ok("手动确认收款：转已支付 + 落人工流水")

    # ---------- 改状态 / 备注 ----------
    r = await client.post(
        f"/admin/orders/{order2['id']}/status", data={"status": "refunded"},
        cookies=ck, allow_redirects=False,
    )
    assert db.get_order(order2["id"])["status"] == "refunded"

    r = await client.post(
        f"/admin/orders/{order2['id']}/status", data={"status": "hacked"},
        cookies=ck, allow_redirects=False,
    )
    assert "k=bad" in r.headers["Location"], "非法状态必须被拒绝"
    ok("改状态：合法值生效、非法值拒绝")

    await client.post(
        f"/admin/orders/{order2['id']}/note", data={"note": "客户走线下转账"},
        cookies=ck, allow_redirects=False,
    )
    assert db.get_order(order2["id"])["admin_note"] == "客户走线下转账"
    ok("订单备注")

    # ---------- 支付配置 ----------
    r = await client.get("/admin/pay", cookies=ck)
    text = await r.text()
    assert r.status == 200 and "网关地址" in text and "对接令牌" in text and "测试连接" in text
    ok("支付配置页可访问")

    r = await client.post(
        "/admin/pay/save",
        data={
            "enabled": "1", "url": "http://127.0.0.1:18080/", "token": "new-secret-token",
            "trade_type": "usdt.trc20", "fiat": "CNY", "rate": "7.3",
            "notify_url": "https://demo.test/epusdt/notify",
            "redirect_url": "https://demo.test/paid", "expire": "20",
        },
        cookies=ck, allow_redirects=False,
    )
    assert r.status == 302
    cfg = runtime.pay_config()
    assert cfg["enabled"] is True
    assert cfg["url"] == "http://127.0.0.1:18080", cfg["url"]  # 尾部斜杠被规范掉
    assert cfg["token"] == "new-secret-token"
    assert cfg["trade_type"] == "usdt.trc20"
    assert cfg["fiat"] == "CNY" and abs(cfg["rate"] - 7.3) < 1e-9
    assert cfg["expire_minutes"] == 20
    assert cfg["notify_url"].endswith("/epusdt/notify")
    ok("保存支付配置即时生效（URL/令牌/网络/法币/汇率/有效期）")

    # ---- 交易网络改成多选：勾了哪些就只有哪些 ----
    r = await client.post(
        "/admin/pay/save",
        data=[("enabled", "1"), ("url", "http://127.0.0.1:18080"),
              ("trade_types", "usdt.bep20"), ("trade_types", "usdt.trc20"),
              ("fiat", "USD"), ("rate", "7.2"), ("expire", "15")],
        cookies=ck, allow_redirects=False,
    )
    assert r.status == 302
    cfg = runtime.pay_config()
    assert cfg["trade_types"] == ["usdt.bep20", "usdt.trc20"], cfg["trade_types"]
    assert cfg["trade_type_label"] == "BSC (BEP20)"
    import keyboards as kb_mod
    rows = kb_mod.pay_methods_kb(1, cfg["trade_types"]).inline_keyboard
    codes = [b.callback_data.rsplit(":", 1)[-1] for row in rows for b in row if (b.callback_data or "").startswith("paydo:")]
    assert codes == ["usdt.bep20", "usdt.trc20"], codes
    ok("交易网络多选：保存勾选项，bot 支付键盘只出现勾选的网络")

    r = await client.post(
        "/admin/pay/save",
        data=[("enabled", "1"), ("url", "http://127.0.0.1:18080"), ("fiat", "USD"), ("rate", "7.2")],
        cookies=ck, allow_redirects=False,
    )
    assert "k=bad" in r.headers.get("Location", ""), "一个网络都不勾必须被拒绝"
    assert runtime.pay_config()["trade_types"] == ["usdt.bep20", "usdt.trc20"], "拒绝时不能改掉原配置"
    ok("不勾任何网络被拒绝，原配置保持不变")

    # 留空令牌 = 不修改；勾选清空 = 删掉 DB 值回落到 .env
    await client.post(
        "/admin/pay/save",
        data={"enabled": "1", "url": "http://127.0.0.1:18080", "token": "",
              "trade_type": "usdt.trc20", "fiat": "CNY", "rate": "7.3", "expire": "20"},
        cookies=ck, allow_redirects=False,
    )
    assert runtime.pay_config()["token"] == "new-secret-token", "留空不应清掉令牌"

    await client.post(
        "/admin/pay/save",
        data={"enabled": "1", "url": "http://127.0.0.1:18080", "clear_token": "1",
              "trade_type": "usdt.trc20", "fiat": "CNY", "rate": "7.3", "expire": "20"},
        cookies=ck, allow_redirects=False,
    )
    assert runtime.pay_config()["token"] == "test-token", "清空后应回落到 .env 的令牌"
    ok("令牌留空保留、勾选清空回落 .env")

    # 非法 URL 被拦
    r = await client.post(
        "/admin/pay/save", data={"url": "ftp://bad", "fiat": "USD", "rate": "7"},
        cookies=ck, allow_redirects=False,
    )
    assert "k=bad" in r.headers["Location"]
    ok("非法网关地址被拒绝")

    # ---------- 网关连通性测试（mock 网关） ----------
    mapp = web.Application()
    mapp.router.add_post("/api/v1/order/create-transaction", mock_epusdt.create_transaction)
    mrunner = web.AppRunner(mapp)
    await mrunner.setup()
    msite = web.TCPSite(mrunner, "127.0.0.1", 18080)
    await msite.start()

    await client.post(
        "/admin/pay/save",
        data={"enabled": "1", "url": "http://127.0.0.1:18080", "token": "test-token",
              "trade_type": "usdt.bep20", "fiat": "USD", "rate": "7.2", "expire": "15",
              "notify_url": "http://127.0.0.1:18899/epusdt/notify"},
        cookies=ck, allow_redirects=False,
    )
    r = await client.post("/admin/pay/test", cookies=ck, allow_redirects=False)
    loc = r.headers.get("Location", "")
    assert r.status == 302 and "k=ok" in loc, loc
    ok("网关连通性测试：签名下单探针通过")

    await client.post(
        "/admin/pay/save",
        data={"enabled": "1", "url": "http://127.0.0.1:18099", "token": "test-token",
              "trade_type": "usdt.bep20", "fiat": "USD", "rate": "7.2", "expire": "15"},
        cookies=ck, allow_redirects=False,
    )
    r = await client.post("/admin/pay/test", cookies=ck, allow_redirects=False)
    assert "k=bad" in r.headers.get("Location", ""), "连不上的网关必须报失败"
    ok("网关连不上时报失败")

    await mrunner.cleanup()

    # ---------- 商品：快速补货 ----------
    before = db.get_product(pid)["stock"]
    r = await client.post(f"/admin/products/{pid}/stock", data={"delta": "25"},
                          cookies=ck, allow_redirects=False)
    assert r.status == 302 and db.get_product(pid)["stock"] == before + 25
    ok("商品快速补货")

    # ---------- 用户封禁 ----------
    uid = db.upsert_user(20002, "buyer", "Buyer")["id"]
    r = await client.post(f"/admin/users/{uid}/ban", cookies=ck, allow_redirects=False)
    assert r.status == 302 and db.is_banned(20002) is True
    r = await client.get("/admin/users", cookies=ck)
    assert "已封禁" in await r.text()
    await client.post(f"/admin/users/{uid}/ban", cookies=ck, allow_redirects=False)
    assert db.is_banned(20002) is False
    ok("用户封禁 / 解封")

    # ---------- 删除订单 ----------
    r = await client.post(f"/admin/orders/{order2['id']}/delete", cookies=ck, allow_redirects=False)
    assert r.status == 302 and db.get_order(order2["id"]) is None
    assert db.get_payment_by_order(order2["id"]) is None, "订单流水应一起删掉"
    ok("删除订单连带删流水")

    # ---------- Telegram 通知（假 bot，验证文案与收件人） ----------
    class FakeBot:
        def __init__(self):
            self.sent = []

        async def send_message(self, chat_id, text, **kw):
            self.sent.append({"chat_id": chat_id, "text": text, "kw": kw})

    fake = FakeBot()
    notify.set_bot(fake)

    order3 = new_order(20009)
    await client.post(
        f"/admin/orders/{order3['id']}/deliver",
        data={"content": "卡密 X-9 / 激活码 ABC", "notify": "1"},
        cookies=ck, allow_redirects=False,
    )
    assert fake.sent, "发货后应给买家发 Telegram"
    last = fake.sent[-1]
    assert last["chat_id"] == 20009 and "卡密 X-9" in last["text"], last
    assert "<pre>" in last["text"] and last["kw"].get("parse_mode") == "HTML"
    ok("手动发货 → Telegram 通知买家（含发货内容）")

    before = len(fake.sent)
    r = await client.post(f"/admin/orders/{order3['id']}/notify", cookies=ck, allow_redirects=False)
    assert r.status == 302 and len(fake.sent) == before + 1
    ok("重发发货通知")

    # ---------- 网关回调：验签 + 双通知 + 落地页 ----------
    app2 = http_server.create_app()
    client2 = TestClient(TestServer(app2))
    await client2.start_server()

    order4 = new_order(20010)
    db.create_payment(order4["id"], "bepusdt", "T123", "TAddr", order4["amount"], 5.0)
    cb = {
        "trade_id": "T123",
        "order_id": order4["order_no"],
        "amount": order4["amount"],
        "actual_amount": "5.0",
        "token": "TAddr",
        "block_transaction_id": "0xabc",
        "status": "2",
    }
    cb["signature"] = epusdt.sign(cb)
    before = len(fake.sent)
    r = await client2.post("/epusdt/notify", json=cb)
    assert r.status == 200 and (await r.text()) == "success"
    assert db.get_order(order4["id"])["status"] == "paid"
    texts = [m["text"] for m in fake.sent[before:]]
    assert any("收款已确认" in t for t in texts), texts
    assert any("新支付订单" in t for t in texts), "管理员应收到待发货提醒"
    ok("网关回调：验签通过 → 转已支付 → 通知买家 + 通知管理员")

    bad = dict(cb)
    bad["actual_amount"] = "999"
    r = await client2.post("/epusdt/notify", json=bad)
    assert r.status == 400
    ok("网关回调篡改金额被验签拦下")

    r = await client2.get("/paid")
    assert r.status == 200 and "支付页面已完成" in await r.text()
    ok("支付完成落地页 /paid")

    await client2.close()
    notify.set_bot(None)

    # ---------- 页面冒烟 + 操作日志 ----------
    for path in ("/admin", "/admin/products", "/admin/orders", "/admin/orders?status=delivered",
                 "/admin/users", "/admin/pay", "/admin/settings", "/admin/categories"):
        r = await client.get(path, cookies=ck)
        assert r.status == 200, (path, r.status)
    ok("全部页面 200")

    logs = db.recent_logs(50)
    actions = {row["action"] for row in logs}
    for expect in ("order.deliver", "order.paid", "order.status", "order.note",
                   "pay.config", "pay.test", "product.stock", "user.ban", "order.delete"):
        assert expect in actions, (expect, actions)
    ok("操作日志覆盖全部动作")

    r = await client.get("/admin/settings", cookies=ck)
    assert "操作日志" in await r.text()
    ok("设置页展示操作日志")

    # ---------- 支付完成落地页 ----------
    r = await client.get("/admin/not-exist-page", cookies=ck, allow_redirects=False)
    assert r.status == 404
    ok("未知路径 404")

    await client.close()
    print(f"\n[PASS] 全部 {len(PASSED)} 项通过")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    finally:
        shutil.rmtree(_TMP, ignore_errors=True)
