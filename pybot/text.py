"""文案与渲染辅助。"""
import time

from aiogram.types import CallbackQuery, Message

STATUS_LABEL = {
    "pending": "⏳ 待支付",
    "paid": "💳 已支付",
    "delivered": "✅ 已发货",
    "expired": "⌛ 已过期",
    "refunded": "↩️ 已退款",
    "cancelled": "❌ 已取消",
}


def esc(s: str) -> str:
    return (
        s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    )


def money(amount: float, currency: str) -> str:
    if currency == "USD":
        return f"${amount:.2f}"
    if currency == "CNY":
        return f"¥{amount:.2f}"
    return f"{amount:.2f} {currency}"


def flow_label(gb) -> str:
    return "无限流量" if gb is None else f"{gb}GB"


def fmt_time(ms: int) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ms / 1000))


async def render(target, text: str, kb) -> None:
    """Callback 场景编辑原消息，命令场景发送新消息。"""
    if isinstance(target, CallbackQuery):
        try:
            await target.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
            return
        except Exception:
            pass
        await target.message.answer(text, reply_markup=kb, parse_mode="HTML")
    else:
        await target.answer(text, reply_markup=kb, parse_mode="HTML")
