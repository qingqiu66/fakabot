"""发货链路测试：预留防超卖 / 过期释放 / 卡密池自动发货 / 缺货转人工 / 风控上限。

用法: python test_delivery.py
用临时数据库，不需要 Telegram token、不需要真实支付。
"""
import asyncio
import os
import shutil
import tempfile
import time
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="fakabot-delivery-"))
os.environ["DB_PATH"] = str(_TMP / "test.db")
os.environ["ADMIN_TG_ID"] = "10001"
os.environ["PAYMENT_ENABLED"] = "0"

from aiohttp import web  # noqa: E402
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

import admin_auth  # noqa: E402
import admin_web  # noqa: E402
import db  # noqa: E402
import http_server  # noqa: E402
import runtime  # noqa: E402
from config import ADMIN_TG_ID  # noqa: E402

PASSED = []


def ok(label: str) -> None:
    PASSED.append(label)
    print(f"[PASS] {label}")


def avail(pid: int) -> int:
    return db.available_of(db.get_product(pid))


async def main() -> None:
    db.get_conn()
    app = http_server.create_app()
    client = TestClient(TestServer(app))
    await client.start_server()
    ck = {admin_web.COOKIE_NAME: admin_auth.make_session(ADMIN_TG_ID)}
    user = db.upsert_user(30001, "buyer", "买家")

    # ---------- 1. 人工商品：下单预留、防超卖 ----------
    p = db.get_product(1)
    before = avail(1)
    o1 = db.place_order(user["id"], p, 5, round(p["price"] * 5, 2), p["currency"])
    assert o1 and o1["delivery_mode"] == "manual"
    assert avail(1) == before - 5, "下单应预留库存"
    o_big = db.place_order(user["id"], p, before, 999.0, p["currency"])
    assert o_big is None, "超过可售库存必须建单失败"
    ok("下单预留库存，超量建单被拒（防超卖）")

    # ---------- 2. 过期释放 ----------
    conn = db.get_conn()
    conn.execute("UPDATE orders SET created_at = ? WHERE id = ?", (int(time.time() * 1000) - 3600_000, o1["id"]))
    conn.commit()
    expired = db.expire_pending_orders(15)
    assert [e["id"] for e in expired] == [o1["id"]]
    assert db.get_order(o1["id"])["status"] == "expired"
    assert avail(1) == before, "过期后库存必须还回去"
    ok("超时订单转 expired 并释放预留库存")

    # ---------- 3. 面板建自动发货商品 + 导入卡密 ----------
    r = await client.post(
        "/admin/products/new",
        data={"name": "自动卡密商品", "description": "池", "category_id": "1", "flow_gb": "",
              "days": "7", "price": "3.00", "stock": "0", "active": "1", "delivery_mode": "auto"},
        cookies=ck, allow_redirects=False,
    )
    assert r.status == 302 and "/pool" in r.headers["Location"], r.headers.get("Location")
    pid = max(p["id"] for p in db.list_all_products())
    assert db.get_product(pid)["delivery_mode"] == "auto"
    ok("面板新增商品可设为自动发货（建完直接跳卡密池）")

    r = await client.post(
        f"/admin/products/{pid}/pool/import",
        data={"items": "CODE-A\nCODE-B\r\nCODE-B\n\n  \nCODE-C"}, cookies=ck, allow_redirects=False,
    )
    assert r.status == 302
    counts = db.inventory_counts(pid)
    assert counts["available"] == 3, counts          # 重复行被跳过
    assert avail(pid) == 3
    ok("导入卡密：去重、空行忽略，库存即时同步")

    # 自动发货商品不允许用补货按钮改库存
    r = await client.post(f"/admin/products/{pid}/stock", data={"delta": "10"}, cookies=ck, allow_redirects=False)
    assert "/pool" in r.headers["Location"] and "k=bad" in r.headers["Location"]
    ok("自动商品拒绝手动补货（库存只来自卡密池）")

    # ---------- 4. 自动发货：付款即出卡 ----------
    p_auto = db.get_product(pid)
    o2 = db.place_order(user["id"], p_auto, 2, 6.0, "USD")
    assert o2["delivery_mode"] == "auto"
    assert db.inventory_counts(pid)["reserved"] == 2
    assert avail(pid) == 1
    r = await client.post(
        f"/admin/orders/{o2['id']}/paid",
        data={"actual": "6.00", "tx": "0xauto"}, cookies=ck, allow_redirects=False,
    )
    assert r.status == 302
    o2 = db.get_order(o2["id"])
    assert o2["status"] == "delivered", dict(o2)
    assert "CODE-A" in o2["delivery_content"] and "CODE-B" in o2["delivery_content"]
    assert o2["delivery_by"].startswith("tg")
    counts = db.inventory_counts(pid)
    assert counts == {"available": 1, "reserved": 0, "sold": 2, "void": 0}, counts
    ok("确认收款后自动发货：卡密转已售、订单转已发货、内容按序编号")

    r = await client.get(f"/admin/orders/{o2['id']}", cookies=ck)
    html = await r.text()
    assert "自动发货" in html and "CODE-A" in html
    ok("订单详情显示发货方式与已发内容")

    # ---------- 5. 缺货转人工（付款在过期之后、库存已清空） ----------
    o3 = db.place_order(user["id"], db.get_product(pid), 1, 3.0, "USD")
    assert o3 is not None
    conn = db.get_conn()
    conn.execute("UPDATE orders SET created_at = ? WHERE id = ?", (int(time.time() * 1000) - 3600_000, o3["id"]))
    conn.commit()
    db.expire_pending_orders(15)              # 过期 → 预留的那条还回卡密池
    assert db.get_order(o3["id"])["status"] == "expired"
    db.inventory_void_available(pid)          # 管理员把剩下的作废，池子空了
    assert avail(pid) == 0
    db.mark_order_paid(o3["id"], 3.0, "0xempty", "tg1")   # 客户过期后仍付了钱
    assert db.auto_deliver(o3["id"]) is None, "没有卡密时不能发货"
    assert db.get_order(o3["id"])["status"] == "paid", "缺货时应停在已支付等人工"
    ok("卡密不足：订单停在已支付并记录日志，等人工补发")

    # ---------- 6. 风控上限 ----------
    runtime.set_many({"max_pending_orders": "2", "max_unpaid_per_hour": "8"})
    p2 = db.get_product(1)
    made = [db.place_order(user["id"], p2, 1, p2["price"], p2["currency"]) for _ in range(2)]
    assert all(made)
    stats = db.user_pending_stats(user["id"])
    assert stats["pending"] >= 2
    assert stats["pending"] >= runtime.max_pending_orders()
    ok("待付单统计可用于限流（handler 据此拦截新单）")

    # ---------- 7. 卡密池页面与作废/删除 ----------
    r = await client.get(f"/admin/products/{pid}/pool", cookies=ck)
    assert r.status == 200 and "卡密池" in await r.text()
    r = await client.post(f"/admin/products/{pid}/pool/void", cookies=ck, allow_redirects=False)
    assert r.status == 302
    ok("卡密池页面可访问，清空未售出可用")

    await client.close()
    print(f"\n[PASS] 全部 {len(PASSED)} 项通过")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    finally:
        shutil.rmtree(_TMP, ignore_errors=True)
