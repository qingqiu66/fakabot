"""本地 mock BEpusdt 网关：无链上环境时测试支付闭环。

接口:
    POST /api/v1/order/create-transaction   创建订单（返回假收款地址）
    POST /mock/pay/{order_id}               模拟到账并回调 notify_url
"""
import time
import uuid

import aiohttp
from aiohttp import web

import epusdt

_orders: dict = {}


async def create_transaction(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except Exception:
        body = dict(await request.post())

    if not epusdt.verify_sign(body):
        return web.json_response(
            {"status_code": 400, "message": "sign error", "data": None}, status=400
        )

    order_id = str(body["order_id"])
    amount = float(body["amount"])  # 法币金额（USD）
    fiat = body.get("fiat", "USD")
    trade_id = f"T{int(time.time())}{uuid.uuid4().hex[:6]}"
    address = f"TMock{uuid.uuid4().hex[:28]}"
    actual = round(amount, 6)  # mock: 1 USDT ≈ 1 USD

    _orders[order_id] = {
        "trade_id": trade_id,
        "order_id": order_id,
        "amount": amount,
        "fiat": fiat,
        "actual_amount": actual,
        "token": address,
        "notify_url": body.get("notify_url", ""),
    }

    return web.json_response(
        {
            "status_code": 200,
            "message": "success",
            "data": {
                "fiat": fiat,
                "trade_id": trade_id,
                "order_id": order_id,
                "amount": f"{amount:.2f}",
                "actual_amount": f"{actual}",
                "token": address,
                "expiration_time": int(time.time()) + 600,
                "status": 1,
                "payment_url": f"http://127.0.0.1:8080/pay/{trade_id}",
            },
        }
    )


async def mock_pay(request: web.Request) -> web.Response:
    order_id = request.match_info["order_id"]
    rec = _orders.get(order_id)
    if not rec:
        return web.json_response({"error": "order not found"}, status=404)

    cb = {
        "trade_id": rec["trade_id"],
        "order_id": order_id,
        "amount": rec["amount"],
        "actual_amount": rec["actual_amount"],
        "token": rec["token"],
        "block_transaction_id": f"mocktx{uuid.uuid4().hex[:20]}",
        "status": 2,
    }
    cb["signature"] = epusdt.sign(cb)

    notify_url = rec["notify_url"]
    async with aiohttp.ClientSession() as s:
        async with s.post(
            notify_url, json=cb, timeout=aiohttp.ClientTimeout(total=10)
        ) as r:
            status = r.status
            text = await r.text()

    return web.json_response(
        {"mock_pay": "ok", "notify_status": status, "notify_resp": text}
    )


def run(host: str = "127.0.0.1", port: int = 8080) -> None:
    app = web.Application()
    app.router.add_post("/api/v1/order/create-transaction", create_transaction)
    app.router.add_post("/mock/pay/{order_id}", mock_pay)
    print(f"🧪 mock BEpusdt 网关: http://{host}:{port}")
    web.run_app(app, host=host, port=port)


if __name__ == "__main__":
    run()
