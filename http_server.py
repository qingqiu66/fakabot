"""bot 的 HTTP 回调服务：接收 EPUSDT / Bepusdt 到账异步通知 + 管理后台。

回调验签用的令牌是 runtime 里的当前值（管理面板可改），不是 .env 常量。
"""
import logging
from pathlib import Path

from aiohttp import web

import db
import epusdt
import media
import notify
import runtime
import version
from admin_web import setup_routes
from config import ADMIN_BASE_URL, HTTP_HOST, HTTP_PORT

STATIC_DIR = Path(__file__).resolve().parent / "static"

_bot = None


def set_bot(bot) -> None:
    global _bot
    _bot = bot
    notify.set_bot(bot)


def admin_url(path: str = "/admin") -> str:
    base = ADMIN_BASE_URL or f"http://{HTTP_HOST}:{HTTP_PORT}"
    return f"{base.rstrip('/')}{path}"


async def notify_paid(request: web.Request) -> web.Response:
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
            # 网关会重试同一个回调：只有第一次（pending → paid）才发通知，
            # 重复回调只补流水、不重复戳买家和管理员。
            was_paid = order["status"] in ("paid", "delivered", "refunded")
            updated = db.mark_order_paid(
                order["id"], actual, block_tx, by="gateway", provider="bepusdt"
            )
            if updated is None:
                owner = db.payment_tx_owner(block_tx, exclude_order_id=order["id"])
                if owner is not None:
                    # 同一笔链上交易想核销第二个订单：不确认，立刻告警，等人工核账
                    logging.warning("回调交易号重复：%s 已核销订单 #%s", block_tx, owner)
                    await notify.send_admin(
                        "🚨 <b>疑似一笔钱付两个订单</b>\n\n"
                        f"回调交易号：<code>{block_tx}</code>\n"
                        f"该交易已核销订单 #{owner}\n"
                        f"现在又要求核销订单 #{order['id']}（{order['order_no']}）\n\n"
                        "已拒绝自动确认，请到链上核对后手工处理。"
                    )
                    return web.Response(text="duplicate tx", status=200)
                logging.info("回调忽略：订单 %s 当前状态 %s", order_no, order["status"])
                return web.Response(text="ignored")
            if not was_paid:
                await notify_user_paid(order["id"], actual)
                await auto_deliver_if_needed(order["id"])
            elif order["status"] == "paid":
                # 上次自动发货没发成（卡密池空过），回调重试时补一次，仍然不发重复通知
                await auto_deliver_if_needed(order["id"])
            else:
                logging.info("重复回调：订单 %s 已是 %s", order_no, order["status"])
        elif status == "3":  # 支付超时
            # 迟到的超时回调不能把已经付款的单打回 expired
            if order["status"] == "pending" and order["paid_at"] is None:
                db.update_order_status(order["id"], "expired")
                db.release_order_stock(order["id"])
            else:
                logging.info("超时回调忽略：订单 %s 当前状态 %s", order_no, order["status"])
        # status 1（等待支付）忽略
    except Exception:
        logging.exception("notify error")
        return web.Response(text="error", status=500)

    return web.Response(text="success")


async def auto_deliver_if_needed(order_id: int) -> None:
    """自动发货商品：付款确认后立刻发卡密；发不出就保持 paid 并提醒管理员补货。"""
    order = db.get_order(order_id)
    if not order or order["delivery_mode"] != db.DELIVERY_AUTO:
        return
    if order["status"] != "paid":  # 已发货 / 已退款 / 未付款都不要再走一遍
        return
    result = db.auto_deliver(order_id, by="auto")
    user = db.get_user_by_order(order_id)
    if result:
        if user:
            await notify.send(user["tg_id"], notify.delivery_message(result["order"], result["content"]))
        left = db.available_of(db.get_product(order["product_id"]))
        off = db.maybe_auto_off(order["product_id"], "auto")
        tail = ""
        if left == 0:
            tail = "\n\n⚠️ <b>卡密池已空</b>，该商品现在缺货"
            tail += "，已按设置自动下架。" if off else "，记得补卡密。"
        else:
            tail = f"\n卡密池剩余 {left} 条"
            threshold = runtime.low_stock_threshold()
            if threshold and left <= threshold and db.low_stock_gate(order["product_id"]):
                await notify.send_admin(
                    "📉 <b>库存告急</b>\n\n"
                    f"商品：{order['product_name']}\n"
                    f"可用卡密：{left} 条（预警线 {threshold}）\n"
                    f'<a href="{admin_url(f"/admin/products/{order["product_id"]}/pool")}">👉 去补卡密</a>'
                )
        await notify.send_admin(
            "🚀 <b>自动发货完成</b>\n\n"
            f"订单：<code>{order['order_no']}</code>\n"
            f"商品：{order['product_name']} × {order['qty']}\n"
            f"已发出 {len(result['payloads'])} 条卡密"
            + tail
            + f'\n\n<a href="{admin_url(f"/admin/products/{order["product_id"]}/pool")}">👉 打开卡密池</a>'
        )
        return
    # 卡密池空了：转人工，并提醒补货
    await notify.send_admin(
        "⚠️ <b>自动发货失败，需人工处理</b>\n\n"
        f"订单：<code>{order['order_no']}</code>\n"
        f"商品：{order['product_name']} × {order['qty']}\n"
        f'<a href="{admin_url(f"/admin/orders/{order_id}")}">👉 去订单详情补发</a>'
    )
    if user:
        await notify.send(
            user["tg_id"],
            notify.paid_message(order, None) + "\n\n📦 卡密正在补货，稍后由人工为你发货。",
        )


async def notify_user_paid(order_id: int, actual) -> None:
    order = db.get_order(order_id)
    user = db.get_user_by_order(order_id)
    if not order or not user:
        return
    await notify.send(user["tg_id"], notify.paid_message(order, actual))
    # 同时戳管理员：钱到了，该发货了
    await notify.send_admin(notify.admin_paid_message(order, admin_url(f"/admin/orders/{order_id}")))


PAID_PAGE = """<!doctype html>
<html lang="zh-CN" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>支付完成 · FakaBot</title>
<link rel="stylesheet" href="/static/tokens.css">
<style>
  body{display:grid;place-items:center;min-height:100dvh;padding:24px}
  .card{max-width:360px;padding:28px 24px;border-radius:16px;background:var(--surface);
        box-shadow:inset 0 0 0 1px var(--line-2);text-align:center}
  h1{margin:0 0 8px;font-size:22px;font-weight:600;letter-spacing:-.01em}
  p{margin:0;font-size:15px;color:var(--ink-2);line-height:1.6}
  .mark{font-size:44px;line-height:1;margin-bottom:12px}
</style>
</head>
<body>
  <div class="card">
    <div class="mark">✅</div>
    <h1>支付页面已完成</h1>
    <p>回到 Telegram 查看订单状态即可，到账后会自动通知你发货信息。</p>
  </div>
</body>
</html>"""


async def paid_page(request: web.Request) -> web.Response:
    return web.Response(text=PAID_PAGE, content_type="text/html")


async def root(request: web.Request) -> web.Response:
    raise web.HTTPFound("/admin")


async def healthz(request: web.Request) -> web.Response:
    """给 docker healthcheck / 监控用的健康检查：DB 读得出来才算健康。"""
    payload = {
        "ok": True,
        "version": version.__version__,
        "commit": version.short(version.local_sha()),
        "uptime": version.uptime_seconds(),
    }
    try:
        row = db.get_conn().execute("SELECT COUNT(*) AS c FROM products").fetchone()
        payload["products"] = row["c"] if row else 0
    except Exception as exc:  # noqa: BLE001 - 库坏了就是不健康
        logging.exception("healthz db check failed")
        payload.update({"ok": False, "error": type(exc).__name__})
        return web.json_response(payload, status=503)
    return web.json_response(payload)


def create_app() -> web.Application:
    app = web.Application()
    app.router.add_post("/epusdt/notify", notify_paid)
    app.router.add_get("/paid", paid_page)
    app.router.add_get("/healthz", healthz)
    app.router.add_get("/", root)
    setup_routes(app)
    app.router.add_static("/static/", STATIC_DIR)
    # 商品图片上传目录（aiohttp 要求目录存在，否则注册路由就抛错）
    media.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    app.router.add_static("/uploads/", media.UPLOAD_DIR, show_index=False)
    return app
