"""bot 的 HTTP 回调服务：接收 EPUSDT / Bepusdt 到账异步通知。"""
import logging
from pathlib import Path

from aiohttp import web

import db
import epusdt
from admin_web import setup_routes

STATIC_DIR = Path(__file__).resolve().parent / "static"

_bot = None


def set_bot(bot) -> None:
    global _bot
    _bot = bot


async def notify(request: web.Request) -> web.Response:
    try:
        data = await request.json()
    except Exception:
        data = dict(await request.post())

    params = {k: v for k, v in data.items()}
    if not epusdt.verify_sign(params):
        return web.Response(text="sign error", status=400)

    order_no = str(params.get("order_id", ""))
    try:
        order = db.get_order_by_no(order_no)
        if not order:
            return web.Response(text="order not found", status=404)

        status = str(params.get("status", ""))
        if status == "2":  # 支付成功
            actual = params.get("actual_amount")
            block_tx = str(params.get("block_transaction_id", ""))
            db.mark_payment_paid(order["id"], actual, block_tx)
            db.update_order_status(order["id"], "paid")
            await notify_user_paid(order["id"], actual)
        elif status == "3":  # 支付超时
            db.update_order_status(order["id"], "expired")
        # status 1（等待支付）忽略
    except Exception:
        logging.exception("notify error")
        return web.Response(text="error", status=500)

    return web.Response(text="success")


async def notify_user_paid(order_id: int, actual) -> None:
    if not _bot:
        return
    user = db.get_user_by_order(order_id)
    if not user:
        return
    txt = f"✅ <b>支付成功！</b>\n\n订单 <b>#{order_id}</b> 已收到 USDT 付款"
    if actual not in (None, ""):
        txt += f"（{actual} USDT）"
    txt += "。\n\n📦 自动发货功能下一步接入，稍后通知你。"
    try:
        await _bot.send_message(user["tg_id"], txt, parse_mode="HTML")
    except Exception as e:
        logging.warning("send notify fail: %s", e)


def create_app() -> web.Application:
    app = web.Application()
    app.router.add_post("/epusdt/notify", notify)
    setup_routes(app)
    app.router.add_static("/static/", STATIC_DIR)
    return app
