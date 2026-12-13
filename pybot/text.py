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
    """渲染一屏。

    规则（"机器人消息永远保持在最下面"）：
    - 点的就是机器人最后一条消息 → 原地编辑，聊天不跳动；
    - 下面已经有别的消息了（用户发言 / 推送通知）→ 删掉被点的这条，
      把新内容发到最底部，聊天记录不会堆一串过期菜单。
    """
    msg = getattr(target, "message", None)   # 只有 CallbackQuery 带 message
    chat_id = getattr(getattr(msg, "chat", None), "id", None)
    mid = getattr(msg, "message_id", None)
    bot = getattr(target, "bot", None)

    if chat_id and mid and bot:
        if _last_ui.get(int(chat_id)) == int(mid):
            try:
                await msg.edit_text(text, reply_markup=kb, parse_mode="HTML")
                return
            except Exception:
                pass
        try:
            await msg.delete()
        except Exception:
            pass
        await _send_keep_last(bot, chat_id, text, kb)
        return

    if bot is not None and chat_id:          # 有 bot 有 chat 但拿不到原消息
        await _send_keep_last(bot, chat_id, text, kb)
        return

    sent = await target.answer(text, reply_markup=kb, parse_mode="HTML")
    remember(sent)


# chat_id -> 机器人最后一条"界面消息"的 id。
# 只在单实例内存里，重启后为空：第一次点旧消息会走"删掉重发"，不会错。
_last_ui: dict[int, int] = {}


def set_last_ui(chat_id, message_id) -> None:
    """登记「机器人最新的界面消息」。"""
    try:
        if chat_id and message_id:
            _last_ui[int(chat_id)] = int(message_id)
    except Exception:  # noqa: BLE001 - 记不住不影响主流程
        pass


def remember(message) -> None:
    """从一条 aiogram Message 里取 chat_id / message_id 登记。"""
    set_last_ui(
        getattr(getattr(message, "chat", None), "id", None),
        getattr(message, "message_id", None),
    )


def mark_stale(chat_id) -> None:
    """这个聊天里出现了更新的消息（用户发言 / 机器人推送），旧界面消息不再是最新。"""
    try:
        _last_ui.pop(int(chat_id), None)
    except Exception:  # noqa: BLE001
        pass


async def _send_keep_last(bot, chat_id: int, body: str, kb):
    """发一条新消息并登记为最新界面消息。"""
    sent = await bot.send_message(chat_id, body, reply_markup=kb, parse_mode="HTML")
    set_last_ui(chat_id, getattr(sent, "message_id", None))
    return sent
