"""Telegram 推送：支付通知 / 发货通知（bot 回调服务与管理面板共用）。

bot 实例由 main.py 启动后注入（http_server.set_bot 会转给它）；
没有 bot 时所有发送静默失败 —— 面板单独跑测试也不报错。
"""
import logging

import text as t
from config import ADMIN_TG_ID

_bot = None


def set_bot(bot) -> None:
    global _bot
    _bot = bot


def has_bot() -> bool:
    return _bot is not None


async def send(tg_id: int, html: str) -> bool:
    if _bot is None or not tg_id:
        logging.info("tg 通知跳过（未注入 bot 或 tg_id 为空）")
        return False
    try:
        await _bot.send_message(
            tg_id, html, parse_mode="HTML", disable_web_page_preview=True
        )
        # 推送落在了聊天最底部 → 之前那条菜单不再是"最新"，下次点它要删掉重发
        t.mark_stale(tg_id)
        return True
    except Exception as exc:  # noqa: BLE001
        logging.warning("tg 发送失败 tg=%s: %s", tg_id, exc)
        return False


async def send_admin(html: str) -> bool:
    return await send(ADMIN_TG_ID, html)


def delivery_message(order, content: str) -> str:
    """发给买家的发货通知。"""
    body = t.esc(content or "").strip() or "（管理员未填写发货内容，请稍后联系客服）"
    return (
        "📦 <b>你的订单已发货</b>\n\n"
        f"订单号：<code>{t.esc(order['order_no'])}</code>\n"
        f"商品：{t.esc(order['product_name'])} × {order['qty']}\n"
        f"金额：{t.money(order['amount'], order['currency'])}\n\n"
        f"<b>发货内容</b>\n<pre>{body}</pre>\n"
        "请核对信息，如有问题直接回复本消息联系客服。"
    )


def paid_message(order, actual=None) -> str:
    head = "✅ <b>收款已确认</b>\n\n"
    tail = "\n\n📦 正在为你备货，发货后会再通知一次。"
    extra = f"（实收 {actual} USDT）" if actual not in (None, "") else ""
    return (
        head
        + f"订单号：<code>{t.esc(order['order_no'])}</code>\n"
        + f"商品：{t.esc(order['product_name'])} × {order['qty']}\n"
        + f"金额：{t.money(order['amount'], order['currency'])}{extra}"
        + tail
    )


def admin_paid_message(order, admin_url: str) -> str:
    return (
        "💰 <b>新支付订单，等待发货</b>\n\n"
        f"订单号：<code>{t.esc(order['order_no'])}</code>\n"
        f"商品：{t.esc(order['product_name'])} × {order['qty']}\n"
        f"金额：{t.money(order['amount'], order['currency'])}\n\n"
        f'<a href="{admin_url}">👉 打开管理面板发货</a>'
    )


def refund_message(order) -> str:
    """退款后发给买家。"""
    amount = (
        order["refund_amount"]
        if "refund_amount" in order.keys() and order["refund_amount"] is not None
        else order["amount"]
    )
    reason = order["refund_reason"] if "refund_reason" in order.keys() else ""
    tail = f"\n原因：{t.esc(reason)}" if reason else ""
    return (
        "↩️ <b>订单已退款</b>\n\n"
        f"订单号：<code>{t.esc(order['order_no'])}</code>\n"
        f"商品：{t.esc(order['product_name'])} × {order['qty']}\n"
        f"退款金额：{t.money(amount, order['currency'])}"
        + tail
        + "\n\n如对退款有疑问，直接回复本消息联系客服。"
    )


def support_reply(text: str) -> str:
    """客服回复转发给买家。"""
    return "💬 <b>客服回复</b>\n\n" + t.esc(text) + "\n\n直接回复这条消息可以继续说。"
