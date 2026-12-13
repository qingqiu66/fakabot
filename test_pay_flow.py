"""本地支付闭环测试（无需 Telegram token，无需真实 USDT）。

验证: 创建订单 -> mock 网关收款 -> 回调验签 -> 订单转 paid。
用法: python test_pay_flow.py
"""
import asyncio

import aiohttp
from aiohttp import web

import db
import epusdt
import http_server
import mock_epusdt
from config import HTTP_HOST, HTTP_PORT


def setup_db():
    db.get_conn()
    u = db.upsert_user(99999, "tester", "Tester")
    cat = db.list_categories()[0]
    p = db.list_products(cat["id"])[0]
    amount = round(p["price"], 2)
    order = db.create_order(u["id"], p["id"], p["name"], 1, amount, p["currency"])
    return order


async def main() -> None:
    order = setup_db()
    print(f"本地订单: #{order['id']} {order['order_no']} status={order['status']}")

    # 起 bot 的回调服务
    app = http_server.create_app()
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, HTTP_HOST, HTTP_PORT)
    await site.start()

    # 起 mock 网关
    mapp = web.Application()
    mapp.router.add_post(
        "/api/v1/order/create-transaction", mock_epusdt.create_transaction
    )
    mapp.router.add_post("/mock/pay/{order_id}", mock_epusdt.mock_pay)
    mrunner = web.AppRunner(mapp)
    await mrunner.setup()
    msite = web.TCPSite(mrunner, "127.0.0.1", 8080)
    await msite.start()

    notify_url = f"http://{HTTP_HOST}:{HTTP_PORT}/epusdt/notify"
    redirect_url = f"http://{HTTP_HOST}:{HTTP_PORT}/paid"

    # 1) 创建网关订单
    resp = await epusdt.create_order(
        order["order_no"], 100.0, notify_url, redirect_url, fiat="USD"
    )
    print("create-transaction:", resp)
    assert resp["status_code"] == 200, resp
    data = resp["data"]
    db.create_payment(
        order["id"], "bepusdt", data["trade_id"], data["token"], 100.0, data["actual_amount"]
    )

    # 2) 模拟到账 -> 网关回调 bot
    async with aiohttp.ClientSession() as s:
        async with s.post(
            f"http://127.0.0.1:8080/mock/pay/{order['order_no']}"
        ) as r:
            pr = await r.json()
    print("mock pay:", pr)
    assert pr["notify_status"] == 200, pr

    # 3) 验证订单已转 paid
    updated = db.get_order(order["id"])
    pay = db.get_payment_by_order(order["id"])
    print(
        f"订单状态: {updated['status']} | 支付状态: {pay['status']} | 实收 USDT: {pay['actual_amount']}"
    )
    assert updated["status"] == "paid"
    assert pay["status"] == "paid"
    print("[PASS] pay flow test passed")


if __name__ == "__main__":
    asyncio.run(main())
