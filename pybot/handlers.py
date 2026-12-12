"""所有命令与回调处理器。"""
import re

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, CallbackQuery

import db
import epusdt
import keyboards as kb
import runtime
import text as t
import admin_auth
from config import (
    ADMIN_BASE_URL,
    ADMIN_TG_ID,
    ADMIN_TOKEN_TTL_HOURS,
    HTTP_HOST,
    HTTP_PORT,
    NOTIFY_URL,
)

router = Router()

# 内存状态：user_id -> product_id（等待用户输入数量）
_pending_qty_input: dict[int, int] = {}


def _notify_url() -> str:
    return runtime.pay_config()["notify_url"] or NOTIFY_URL or (
        f"http://{HTTP_HOST}:{HTTP_PORT}/epusdt/notify"
    )


async def _blocked(target) -> bool:
    """封禁 / 休业拦截。返回 True 表示已经答复过，调用方直接 return。"""
    tg_id = target.from_user.id if target.from_user else 0
    if db.is_banned(tg_id):
        await t.render(target, "⛔ 你的账号已被暂停使用，如有疑问请联系管理员。", None)
        return True
    return False


# ---------- 展示 ----------

CLOSED_BANNER = "🚧 <b>店铺休业中</b>\n当前只可浏览，暂不接单。恢复后会立即开放下单。\n\n"


def _closed_notice() -> str:
    """休业提示：进店第一眼就要看到，不是等用户点到最后一步才被拦。"""
    if not runtime.shop_closed():
        return ""
    return CLOSED_BANNER


def _show_main(target):
    name = target.from_user.first_name if target.from_user else ""
    greeting = f"，{t.esc(name)}" if name else ""
    return (
        f"{_closed_notice()}"
        f"👋 你好{greeting}！\n\n"
        f"欢迎使用 <b>FakaBot</b> eSIM 发卡机器人。\n"
        f"全球 eSIM 流量套餐，即买即用，自动发货。\n\n"
        f"请选择下方功能 👇"
    )


async def show_main(target):
    await t.render(target, _show_main(target), kb.main_menu_kb())


async def show_categories(target):
    cats = db.list_categories()
    txt = (
        f"{_closed_notice()}"
        "🌍 选择国家 / 地区：\n\n"
        + "\n".join(f"• {t.esc(c['name'])}" for c in cats)
    )
    await t.render(target, txt, kb.categories_kb(cats))


async def show_products(target, category_id: int):
    cat = db.get_category(category_id)
    products = db.list_products(category_id)
    if not cat:
        return await show_categories(target)
    if not products:
        await t.render(
            target,
            f"{t.esc(cat['name'])} 暂无上架套餐。",
            kb.categories_kb(db.list_categories()),
        )
        return
    lines = []
    for p in products:
        lines.append(
            f"📶 <b>{t.esc(p['name'])}</b>\n"
            f"   流量 {t.flow_label(p['flow_gb'])} · {p['days']} 天 · {t.money(p['price'], p['currency'])}"
        )
    txt = (
        f"{_closed_notice()}"
        f"{t.esc(cat['name'])} 套餐列表：\n\n"
        + "\n\n".join(lines)
        + "\n\n点击套餐查看详情 👇"
    )
    await t.render(target, txt, kb.products_kb(category_id))


async def show_product(target, product_id: int):
    p = db.get_product(product_id)
    if not p:
        return await show_categories(target)
    avail = db.available_of(p)
    stock = f"{avail} 张" if avail > 0 else "缺货"
    mode = "🚀 自动发货" if p["delivery_mode"] == db.DELIVERY_AUTO else "🧑‍💻 人工发货"
    txt = (
        f"{_closed_notice()}"
        f"📶 <b>{t.esc(p['name'])}</b>\n\n"
        f"📝 {t.esc(p['description'])}\n"
        f"🌐 流量：{t.flow_label(p['flow_gb'])}\n"
        f"📅 有效期：{p['days']} 天\n"
        f"💰 价格：<b>{t.money(p['price'], p['currency'])}</b>\n"
        f"📦 库存：{stock}\n"
        f"🚚 发货：{mode}\n\n"
        f"点击「购买」开始下单 👇"
    )
    await t.render(target, txt, kb.product_detail_kb(product_id))


async def show_buy(target, product_id: int, qty: int = 1):
    p = db.get_product(product_id)
    if not p:
        return await show_main(target)
    if runtime.shop_closed():
        await target.answer("🚧 店铺休业中，暂不接单", show_alert=True)
        await t.render(
            target,
            f"{_closed_notice()}📶 <b>{t.esc(p['name'])}</b>\n\n"
            f"💰 价格：{t.money(p['price'], p['currency'])}\n\n"
            f"休业期间无法下单，恢复营业后再来即可。",
            kb.back_kb(),
        )
        return
    avail = db.available_of(p)
    if avail <= 0:
        await target.answer("该套餐已缺货", show_alert=True)
        await show_product(target, product_id)
        return
    if qty > avail:
        await target.answer(f"库存不足，最多 {avail} 张", show_alert=True)
        qty = avail
    txt = (
        f"🛒 <b>{t.esc(p['name'])}</b>\n\n"
        f"单价：{t.money(p['price'], p['currency'])}\n"
        f"数量：<b>{qty}</b>\n"
        f"合计：<b>{t.money(p['price'] * qty, p['currency'])}</b>\n"
        f"发货：{'🚀 自动发货' if p['delivery_mode'] == db.DELIVERY_AUTO else '🧑‍💻 人工发货'}\n\n"
        f"调整数量后点击「确认下单」👇"
    )
    await t.render(target, txt, kb.order_kb(product_id, qty))


async def confirm_order(target, product_id: int, qty: int):
    if await _blocked(target):
        return
    if runtime.shop_closed():
        await t.render(target, "🚧 店铺临时休业中，暂不接受新订单。", kb.main_menu_kb())
        return

    p = db.get_product(product_id)
    if not p:
        return await show_main(target)

    user = db.upsert_user(
        target.from_user.id, target.from_user.username, target.from_user.first_name
    )

    # 风控：待付单太多 → 先付掉旧的，别占库存
    stats = db.user_pending_stats(user["id"])
    if stats["pending"] >= runtime.max_pending_orders():
        await target.answer(
            f"你还有 {stats['pending']} 张待支付订单，先处理掉再下新单。", show_alert=True
        )
        return
    if stats["last_hour"] >= runtime.max_unpaid_per_hour():
        await target.answer("一小时内的未付款订单太多，请稍后再试。", show_alert=True)
        return

    avail = db.available_of(p)
    if avail <= 0:
        await target.answer("该套餐已缺货", show_alert=True)
        return
    if qty > avail:
        await target.answer(f"库存不足，最多 {avail} 张", show_alert=True)
        return

    amount = round(p["price"] * qty, 2)
    order = db.place_order(user["id"], p, qty, amount, p["currency"])
    if order is None:   # 并发抢同一份库存时这里会落空
        await target.answer("手慢了，库存刚被抢完，换一单试试。", show_alert=True)
        return
    cfg = runtime.pay_config()

    mode_line = "🚀 自动发货（付款后立刻出卡）" if order["delivery_mode"] == db.DELIVERY_AUTO else "🧑‍💻 人工发货（付款后由管理员发出）"

    # 测试模式：支付先不管，直接落库，不调网关
    if not cfg["enabled"]:
        txt = (
            f"✅ <b>订单已创建！</b>\n\n"
            f"订单号：<code>{order['order_no']}</code>\n"
            f"商品：{t.esc(order['product_name'])} × {order['qty']}\n"
            f"金额：<b>{t.money(order['amount'], order['currency'])}</b>\n"
            f"状态：{t.STATUS_LABEL[order['status']]}\n"
            f"发货：{mode_line} · 有效期 {runtime.order_expire_minutes()} 分钟\n\n"
            f"💳 当前为测试模式（管理面板「支付」页可开启真实网关）。\n"
            f"如需付款请联系管理员人工处理。"
        )
        await target.answer("订单已创建")
        await t.render(target, txt, kb.orders_kb())
        return

    # 展示支付网络选择
    txt = (
        f"🛒 <b>订单已创建</b>\n\n"
        f"订单号：<code>{order['order_no']}</code>\n"
        f"商品：{t.esc(order['product_name'])} × {order['qty']}\n"
        f"金额：<b>{t.money(order['amount'], order['currency'])}</b>\n"
        f"发货：{mode_line} · 请在 {runtime.order_expire_minutes()} 分钟内付款\n\n"
        f"请选择支付网络 👇"
    )
    await t.render(target, txt, kb.pay_methods_kb(order["id"]))


async def do_pay(target, order_id: int, trade_type: str):
    order = db.get_order(order_id)
    if not order:
        return await show_main(target)
    if order["status"] != "pending":
        await target.answer("该订单状态不允许支付", show_alert=True)
        return

    cfg = runtime.pay_config()
    fiat = cfg["fiat"]
    amount = runtime.to_fiat(order["amount"], order["currency"], fiat, cfg["rate"])
    notify_url = _notify_url()
    redirect_url = cfg["redirect_url"] or f"http://{HTTP_HOST}:{HTTP_PORT}/paid"

    try:
        resp = await epusdt.create_order(
            order["order_no"],
            amount,
            notify_url,
            redirect_url,
            fiat=fiat,
            trade_type=trade_type,
            name=order["product_name"],
        )
    except Exception as e:
        await t.render(
            target, f"❌ 创建支付订单失败：{t.esc(str(e))}", kb.orders_kb()
        )
        return

    if resp.get("status_code") != 200 or not resp.get("data"):
        msg = resp.get("message") or resp.get("raw") or "未知错误"
        await t.render(
            target, f"❌ 支付网关返回错误：{t.esc(str(msg))}", kb.orders_kb()
        )
        return

    data = resp["data"]
    trade_id = data.get("trade_id")
    address = data.get("token")
    usdt = data.get("actual_amount")
    payment_url = data.get("payment_url") or ""
    db.create_payment(order["id"], "bepusdt", trade_id, address, amount, usdt)

    txt = (
        f"🛒 <b>请支付 USDT</b>\n\n"
        f"订单号：<code>{order['order_no']}</code>\n"
        f"网络：{trade_type}\n"
        f"收款地址：<code>{address}</code>\n"
        f"应转金额：<b>{usdt} USDT</b>\n"
        f"折合：{t.money(amount, fiat)}\n"
        f"有效期：{cfg['expire_minutes']} 分钟\n\n"
        f"请用对应网络钱包向上述地址转账，链上确认后自动通知。\n"
        f"付款后点击下方「我已付款」刷新状态。"
    )
    if payment_url:
        txt += f"\n\n🧾 收银台：{payment_url}"
    await t.render(target, txt, kb.pay_kb(order["id"]))


async def pay_check(target, order_id: int):
    order = db.get_order(order_id)
    if not order:
        return await show_main(target)
    if order["status"] == "paid":
        await target.answer("✅ 支付成功，等待发货", show_alert=True)
        await show_orders(target)
        return
    if order["status"] == "delivered":
        await target.answer("✅ 已发货", show_alert=True)
        return
    await target.answer(
        "⏳ 尚未检测到账。请确认已转账，并等待链上确认后重试。", show_alert=True
    )


async def cancel_pay(target, order_id: int):
    order = db.get_order(order_id)
    if not order:
        return await show_main(target)
    if order["status"] == "pending":
        db.update_order_status(order_id, "cancelled")
    await target.answer("订单已取消")
    await show_main(target)


async def show_orders(target):
    user = db.upsert_user(
        target.from_user.id, target.from_user.username, target.from_user.first_name
    )
    orders = db.list_orders_by_user(user["id"], 10)
    if not orders:
        await t.render(
            target, "📦 你还没有订单。\n\n点击「选购套餐」开始下单 👇", kb.orders_kb()
        )
        return
    lines = []
    for o in orders:
        lines.append(
            f"<b>#{o['id']}</b> {t.esc(o['product_name'])} × {o['qty']}\n"
            f"   {t.money(o['amount'], o['currency'])} · "
            f"{t.STATUS_LABEL.get(o['status'], o['status'])} · {t.fmt_time(o['created_at'])}"
        )
    await t.render(target, "📦 我的订单：\n\n" + "\n\n".join(lines), kb.orders_kb())


# ---------- 命令 ----------

@router.message(CommandStart())
async def cmd_start(m: Message):
    db.upsert_user(m.from_user.id, m.from_user.username, m.from_user.first_name)
    if await _blocked(m):
        return
    await show_main(m)


@router.message(Command("menu"))
async def cmd_menu(m: Message):
    db.upsert_user(m.from_user.id, m.from_user.username, m.from_user.first_name)
    if await _blocked(m):
        return
    await show_main(m)


@router.message(Command("shop"))
async def cmd_shop(m: Message):
    db.upsert_user(m.from_user.id, m.from_user.username, m.from_user.first_name)
    if await _blocked(m):
        return
    await show_categories(m)


@router.message(Command("orders"))
async def cmd_orders(m: Message):
    db.upsert_user(m.from_user.id, m.from_user.username, m.from_user.first_name)
    if await _blocked(m):
        return
    await show_orders(m)


@router.message(Command("admin"))
async def cmd_admin(m: Message):
    if m.from_user.id != ADMIN_TG_ID:
        await m.answer("⛔ 无权限。")
        return
    token = admin_auth.make_link_token(m.from_user.id)
    base = ADMIN_BASE_URL or f"http://{HTTP_HOST}:{HTTP_PORT}"
    url = f"{base.rstrip('/')}/admin/login?token={token}"
    await m.answer(
        f"🛠️ <b>管理后台</b>\n\n"
        f"专属链接（{ADMIN_TOKEN_TTL_HOURS} 小时有效）：\n{url}\n\n"
        f"打开后输入访问密码即可进入。",
        parse_mode="HTML",
        disable_web_page_preview=True,
    )


@router.message(Command("help"))
async def cmd_help(m: Message):
    await m.answer(
        "❓ <b>使用帮助</b>\n\n"
        "<code>/start</code> — 开始 / 主菜单\n"
        "<code>/shop</code> — 选购 eSIM 套餐\n"
        "<code>/orders</code> — 我的订单\n"
        "<code>/admin</code> — 管理面板（仅管理员）\n"
        "<code>/help</code> — 本帮助\n\n"
        "选购流程：选择国家 → 选择套餐 → 购买 → 调整数量 → 确认下单 → 支付 USDT → 自动发货。",
        parse_mode="HTML",
    )


@router.message(F.text.regexp(r"^\d+$"))
async def on_qty_text(m: Message):
    pid = _pending_qty_input.pop(m.from_user.id, None)
    if pid is None:
        return
    qty = int(m.text)
    if qty < 1 or qty > 999:
        await m.answer("数量需在 1-999 之间，请重新输入")
        _pending_qty_input[m.from_user.id] = pid
        return
    await show_buy(m, pid, qty)


# ---------- 回调 ----------

@router.callback_query()
async def on_callback(c: CallbackQuery):
    data = c.data or ""
    try:
        await c.answer()
    except Exception:
        pass

    if c.from_user:
        db.upsert_user(c.from_user.id, c.from_user.username, c.from_user.first_name)
        if db.is_banned(c.from_user.id):
            await t.render(c, "⛔ 你的账号已被暂停使用，如有疑问请联系管理员。", None)
            return

    if data in ("menu:home", "cancel:order", "help"):
        if data == "help":
            await c.message.answer(
                "❓ <b>使用帮助</b>\n\n选购流程：选择国家 → 选择套餐 → 购买 → 调整数量 → 确认下单 → 支付 USDT。\n\n支付后到账自动发货。",
                parse_mode="HTML",
            )
            return
        await show_main(c)
        return

    if data == "orders:list":
        await show_orders(c)
        return

    if data == "qty:noop":
        return

    if data == "cat:root":
        await show_categories(c)
        return
    m = re.fullmatch(r"cat:(\d+)", data)
    if m:
        await show_products(c, int(m.group(1)))
        return

    m = re.fullmatch(r"prod:(\d+)", data)
    if m:
        await show_product(c, int(m.group(1)))
        return

    m = re.fullmatch(r"buy:(\d+)", data)
    if m:
        await show_buy(c, int(m.group(1)))
        return

    m = re.fullmatch(r"qty:(\d+):(\d+):(-?\d+)", data)
    if m:
        cur = int(m.group(2))
        delta = int(m.group(3))
        await show_buy(c, int(m.group(1)), max(1, min(cur + delta, 999)))
        return

    m = re.fullmatch(r"qtyinput:(\d+)", data)
    if m:
        _pending_qty_input[c.from_user.id] = int(m.group(1))
        await c.message.answer("✏️ 请输入数量（1-999）：")
        return

    m = re.fullmatch(r"confirm:(\d+):(\d+)", data)
    if m:
        await confirm_order(c, int(m.group(1)), int(m.group(2)))
        return

    m = re.fullmatch(r"paydo:(\d+):([a-z0-9._]+)", data)
    if m:
        await do_pay(c, int(m.group(1)), m.group(2))
        return

    m = re.fullmatch(r"pay:check:(\d+)", data)
    if m:
        await pay_check(c, int(m.group(1)))
        return

    m = re.fullmatch(r"cancelpay:(\d+)", data)
    if m:
        await cancel_pay(c, int(m.group(1)))
        return

    await show_main(c)
