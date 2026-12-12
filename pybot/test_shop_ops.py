"""优惠券 / 到货提醒与售罄下架 / 售后工单 测试。

用法: python test_shop_ops.py
临时数据库，不需要 Telegram token。
"""
import asyncio
import os
import shutil
import tempfile
import time
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="fakabot-shop-"))
os.environ["DB_PATH"] = str(_TMP / "test.db")
os.environ["ADMIN_TG_ID"] = "10001"
os.environ["PAYMENT_ENABLED"] = "0"

from aiohttp import web  # noqa: E402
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


async def main() -> None:
    db.get_conn()
    app = http_server.create_app()
    client = TestClient(TestServer(app))
    await client.start_server()
    ck = {admin_web.COOKIE_NAME: admin_auth.make_session(ADMIN_TG_ID)}
    u1 = db.upsert_user(40001, "a", "甲")
    u2 = db.upsert_user(40002, "b", "乙")
    p = db.get_product(1)
    subtotal = round(p["price"] * 2, 2)          # 9.00

    # ---------- 1. 优惠券：建券 / 校验 / 下单核销 ----------
    r = await client.post(
        "/admin/coupons/new",
        data={"code": "save10", "kind": "percent", "value": "10", "min_amount": "5",
              "product_id": "", "max_uses": "10", "per_user": "1", "days": "0"},
        cookies=ck, allow_redirects=False,
    )
    assert r.status == 302
    cp = db.get_coupon_by_code("SAVE10")
    assert cp and cp["code"] == "SAVE10", "券码应统一大写"
    ok("面板创建优惠券（券码自动大写）")

    coupon, discount, err = db.validate_coupon("save10", u1["id"], p["id"], subtotal)
    assert coupon and abs(discount - 0.9) < 1e-9 and not err, (discount, err)
    o1 = db.place_order(u1["id"], p, 2, round(subtotal - discount, 2), p["currency"],
                        coupon=coupon, discount=discount)
    assert o1 and o1["coupon_code"] == "SAVE10" and abs(o1["discount"] - 0.9) < 1e-9
    assert abs(o1["amount"] - 8.1) < 1e-9
    assert db.get_coupon_by_code("SAVE10")["used_count"] == 1
    ok("下单核销：金额按折扣计算、券用量 +1")

    _, _, err = db.validate_coupon("SAVE10", u1["id"], p["id"], subtotal)
    assert err == "你已用过这张券了", err
    _, disc2, err2 = db.validate_coupon("SAVE10", u2["id"], p["id"], subtotal)
    assert not err2 and disc2 > 0
    ok("每人次数限制生效，他人仍可用")

    _, _, err3 = db.validate_coupon("SAVE10", u2["id"], p["id"], 3.0)
    assert "满" in err3, err3
    ok("最低订单金额门槛生效")

    # 订单过期 → 券退回
    conn = db.get_conn()
    conn.execute("UPDATE orders SET created_at = ? WHERE id = ?",
                 (int(time.time() * 1000) - 3600_000, o1["id"]))
    conn.commit()
    db.expire_pending_orders(15)
    assert db.get_coupon_by_code("SAVE10")["used_count"] == 0, "过期订单应把券还回去"
    ok("订单过期自动退还优惠券")

    # ---------- 2. 立减券 + 商品范围 ----------
    r = await client.post(
        "/admin/coupons/new",
        data={"code": "MINUS2", "kind": "amount", "value": "2", "min_amount": "0",
              "product_id": str(p["id"]), "max_uses": "0", "per_user": "1", "days": "0"},
        cookies=ck, allow_redirects=False,
    )
    assert r.status == 302
    c2, d2, e2 = db.validate_coupon("MINUS2", u2["id"], p["id"], 4.5)
    assert c2 and abs(d2 - 2) < 1e-9, (d2, e2)
    other = db.list_products(db.list_categories()[1]["id"])[0]
    _, _, e3 = db.validate_coupon("MINUS2", u2["id"], other["id"], 10.0)
    assert "不适用" in e3, e3
    ok("立减券与商品限定生效")

    # ---------- 3. 到货提醒 ----------
    assert db.watch_stock(p["id"], 90001)
    assert not db.watch_stock(p["id"], 90001), "重复订阅应忽略"
    watchers = [w["tg_id"] for w in db.stock_watchers(p["id"])]
    assert watchers == [90001]
    restock = db.after_restock(p["id"])
    assert restock["watch"] == [90001], restock
    assert db.stock_watchers(p["id"]) == [], "通知后应清空订阅"
    ok("到货订阅：去重、补货后取出并清空")

    # ---------- 4. 售罄自动下架 / 到货自动上架 ----------
    pid = db.create_product(1, "自动+自动下架", "", None, 3, 2.0, 0, 1, delivery_mode=db.DELIVERY_AUTO)
    db.update_product(pid, auto_off_soldout=1)
    db.inventory_import(pid, ["K1"], "tg1")
    order = db.place_order(u1["id"], db.get_product(pid), 1, 2.0, "USD")
    db.mark_order_paid(order["id"], 2.0, "0xk", "tg1")
    assert db.auto_deliver(order["id"], "tg1")
    assert db.maybe_auto_off(pid, "tg1") is True
    assert db.get_product(pid)["active"] == 0, "售罄应自动下架"
    ok("自动发货商品售罄 → 自动下架")

    db.inventory_import(pid, ["K2"], "tg1")
    restock = db.after_restock(pid, "tg1")
    assert restock["relisted"] is True and db.get_product(pid)["active"] == 1
    ok("补货 → 自动重新上架")

    # ---------- 5. 售后工单 ----------
    r = await client.post("/admin/tickets/1/update",
                          data={"status": "resolved", "note": "已补发"}, cookies=ck, allow_redirects=False)
    assert r.status == 404 or r.status == 302   # 没有工单时先建一条
    tid = db.create_ticket(order["id"], u1["id"], "redeliver", "码无效，麻烦补发", by="user")
    r = await client.post(f"/admin/tickets/{tid}/update",
                          data={"status": "processing", "note": "已联系供应商"}, cookies=ck, allow_redirects=False)
    assert r.status == 302
    tk = db.get_ticket(tid)
    assert tk["status"] == "processing" and tk["admin_note"] == "已联系供应商"
    assert db.ticket_counts().get("processing") == 1
    assert [t["id"] for t in db.user_tickets(u1["id"])] == [tid]
    ok("售后工单：创建、面板改状态与备注、用户可查")

    r = await client.get("/admin/tickets", cookies=ck)
    assert r.status == 200 and "售后工单" in await r.text()
    r = await client.get("/admin/coupons", cookies=ck)
    assert r.status == 200 and "优惠券" in await r.text()
    ok("优惠券 / 售后工单页面可访问")

    await client.close()
    print(f"\n[PASS] 全部 {len(PASSED)} 项通过")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    finally:
        shutil.rmtree(_TMP, ignore_errors=True)
