"""所有命令与回调处理器。"""
import logging
import re
import time

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import BufferedInputFile, Message, CallbackQuery

import db
import epusdt
import keyboards as kb
import media
import notify
import payqr
import runtime
import text as t
import admin_auth
import updater
import version
import wording
from config import ADMIN_TOKEN_TTL_HOURS

router = Router()


def _admin_id() -> int:
    """管理员 TG ID：面板「设置 → 环境」可改，改完立即生效（不用重启）。"""
    return runtime.admin_tg_id()


def _base_url() -> str:
    """对外地址：面板「设置 → 环境 → 对外地址」优先，其次 .env，最后才用监听地址拼。"""
    return runtime.base_url()

# 内存状态：user_id -> product_id（等待用户输入数量）
_pending_qty_input: dict[int, int] = {}
# user_id -> (product_id, qty)（等待用户输入优惠券码）
_pending_coupon: dict[int, tuple[int, int]] = {}
# user_id -> (order_id, kind)（等待用户输入售后原因）
_pending_ticket: dict[int, tuple[int, str]] = {}


def _notify_url() -> str:
    return runtime.notify_url()


def _admin_url(path: str = "/admin") -> str:
    base = _base_url()
    return f"{base.rstrip('/')}{path}"


async def _blocked(target) -> bool:
    """封禁 / 休业拦截。返回 True 表示已经答复过，调用方直接 return。"""
    tg_id = target.from_user.id if target.from_user else 0
    if db.is_banned(tg_id):
        await t.render(target, "⛔ 你的账号已被暂停使用，如有疑问请联系管理员。", None)
        return True
    return False


# ---------- 展示 ----------


async def _send_photo_card(target, source, caption: str, markup, parse_mode: str = "HTML") -> bool:
    """发一张图 + caption + 键盘，成功就删掉上一条被点穿的消息。

    source 可以是图片 URL 字符串、BufferedInputFile、或 None。
    返回 True = 图发出去了（调用方不要再发文字，否则重复一条）。
    """
    if isinstance(source, str):
        source = media.photo_source(source)
    if source is None:
        return False
    bot = getattr(target, "bot", None)
    old = getattr(target, "message", None)   # 只有 CallbackQuery 有
    chat = old.chat if old is not None else getattr(target, "chat", None)
    if bot is None or chat is None:
        return False
    try:
        sent = await bot.send_photo(
            chat.id,
            source,
            caption=caption,
            reply_markup=markup,
            parse_mode=parse_mode,
        )
    except Exception as exc:  # noqa: BLE001 - 发不出去就退回文字
        logging.warning("send_photo 失败，退回文字: %s", exc)
        return False
    t.remember(sent)
    if old is not None:
        try:
            await old.delete()
        except Exception:  # noqa: BLE001 - 超过 48h / 无权限，留着也无妨
            pass
    return True


def _closed_notice() -> str:
    """休业提示：进店第一眼就要看到，不是等用户点到最后一步才被拦。"""
    if not runtime.shop_closed():
        return ""
    return wording.get("closed_banner")


def _show_main(target):
    name = target.from_user.first_name if target.from_user else ""
    return f"{_closed_notice()}{wording.welcome(t.esc(name))}\n"


async def show_main(target):
    await t.render(target, _show_main(target), kb.main_menu_kb())


async def show_categories(target):
    cats = db.list_categories()
    if not cats:
        # 还没建分类（新装就是空的）：别给买家看一个空列表
        await t.render(
            target,
            "🛒 小店里还没有上架的商品，过几天再来看看～",
            kb.main_menu_kb(),
        )
        return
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
    specs = db.specs_map([p["id"] for p in products])
    for p in products:
        children = specs.get(p["id"]) or []
        if children:
            low = min(c["price"] for c in children)
            lines.append(
                f"📶 <b>{t.esc(p['name'])}</b>（{len(children)} 个规格）\n"
                f"   {t.money(low, p['currency'])} 起 · 点进去选规格"
            )
        else:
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
    await t.render(target, txt, kb.products_kb_for(products, specs))


async def show_product(target, product_id: int):
    p = db.get_product(product_id)
    if not p:
        return await show_categories(target)

    # 主商品带规格 → 先选规格（每个规格是独立商品，库存/卡密池各自独立）
    specs = db.list_specs(product_id)
    if specs:
        lines = [f"{_closed_notice()}📶 <b>{t.esc(p['name'])}</b>"]
        if p["description"]:
            lines.append(f"📝 {t.esc(p['description'])}")
        lines.append("")
        for s in specs:
            left = db.available_of(s)
            tag = "缺货" if left <= 0 else f"{left} 张"
            label = s["spec_name"] or s["name"]
            lines.append(
                f"• <b>{t.esc(label)}</b> — {t.money(s['price'], s['currency'])} · {tag}"
            )
        lines.append("")
        lines.append("选一个规格看详情 👇")
        txt = "\n".join(lines)
        markup = kb.specs_kb(product_id, specs, has_detail=bool(p["full_description"]))
        images = db.product_images(p) or ([p["image_url"]] if p["image_url"] else [])
        if images and await _send_photo_card(target, images[0], txt, markup):
            return
        await t.render(target, txt, markup)
        return

    avail = db.available_of(p)
    stock = f"{avail} 张" if avail > 0 else "缺货"
    mode = "🚀 自动发货" if p["delivery_mode"] == db.DELIVERY_AUTO else "🧑‍💻 人工发货"
    spec_line = f"🏷 规格：{t.esc(p['spec_name'])}\n" if p["spec_name"] else ""
    txt = (
        f"{_closed_notice()}"
        f"📶 <b>{t.esc(p['name'])}</b>\n\n"
        f"📝 {t.esc(p['description'])}\n"
        f"{spec_line}"
        f"🌐 流量：{t.flow_label(p['flow_gb'])}\n"
        f"📅 有效期：{p['days']} 天\n"
        f"💰 价格：<b>{t.money(p['price'], p['currency'])}</b>\n"
        f"📦 库存：{stock}\n"
        f"🚚 发货：{mode}\n\n"
        f"点击「购买」开始下单 👇"
    )
    images = db.product_images(p) or ([p["image_url"]] if p["image_url"] else [])
    markup = kb.product_detail_kb(
        product_id,
        sold_out=avail <= 0,
        has_detail=bool(p["full_description"]),
        has_images=len(images) > 1,
        parent_id=p["parent_id"],
    )
    if images and await _send_photo_card(target, images[0], txt, markup):
        return
    await t.render(target, txt, markup)


async def show_gallery(target, product_id: int):
    """图集：主商品 / 规格的其余图片一次发出去。"""
    p = db.get_product(product_id)
    if not p:
        return await show_categories(target)
    images = db.product_images(p) or ([p["image_url"]] if p["image_url"] else [])
    if len(images) <= 1:
        await target.answer("这个商品只有一张图", show_alert=True)
        return
    bot = getattr(target, "bot", None)
    msg = getattr(target, "message", None)
    chat_id = msg.chat.id if msg is not None else getattr(target, "chat", None)
    chat_id = getattr(chat_id, "id", chat_id)
    if bot is None or not chat_id:
        return
    try:
        await bot.send_media_group(
            chat_id,
            [
                {"type": "photo", "media": _photo_url_or_id(u)}
                for u in images[:10]
            ],
        )
    except Exception as exc:  # noqa: BLE001 - 一张图坏掉不该整页报错
        logging.warning("图集发送失败: %s", exc)
        await target.answer("图片发送失败，稍后再试")
        return
    await target.answer("🖼 全部图片在上面 👆")


def _photo_url_or_id(url: str) -> str:
    """媒体组只吃 URL 或 file_id；本地上传的图换成公网地址。"""
    u = str(url or "").strip()
    if u.startswith("/uploads/"):
        base = _base_url()
        return f"{base.rstrip('/')}{u}"
    return u


async def show_product_detail(target, product_id: int):
    """商品长介绍（full_description）。图片卡上点「详情」进来。"""
    p = db.get_product(product_id)
    if not p:
        return await show_categories(target)
    body = (p["full_description"] or "").strip() or (p["description"] or "").strip()
    txt = (
        f"📄 <b>{t.esc(p['name'])}</b>\n\n"
        f"{t.esc(body) or '暂无更多说明'}\n\n"
        f"💰 {t.money(p['price'], p['currency'])} · 📦 {db.available_of(p)} 张"
    )
    await t.render(target, txt, kb.detail_back_kb(product_id))


async def show_buy(target, product_id: int, qty: int = 1, coupon_code: str = ""):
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

    user = db.upsert_user(
        target.from_user.id, target.from_user.username, target.from_user.first_name
    )
    subtotal = round(p["price"] * qty, 2)
    coupon, discount, coupon_err = None, 0.0, ""
    if coupon_code:
        coupon, discount, coupon_err = db.validate_coupon(
            coupon_code, user["id"], p["id"], subtotal
        )
        if coupon_err:
            coupon_code = ""
    total = round(subtotal - discount, 2)

    lines = [
        f"🛒 <b>{t.esc(p['name'])}</b>\n",
        f"单价：{t.money(p['price'], p['currency'])}",
        f"数量：<b>{qty}</b>",
        f"小计：{t.money(subtotal, p['currency'])}",
    ]
    if coupon:
        lines.append(f"🎟 券 <code>{t.esc(coupon['code'])}</code>：-{t.money(discount, p['currency'])}")
        lines.append(f"合计：<b>{t.money(total, p['currency'])}</b>")
    else:
        lines.append(f"合计：<b>{t.money(total, p['currency'])}</b>")
        if coupon_err:
            lines.append(f"\n⚠️ {t.esc(coupon_err)}")
    lines.append(f"\n发货：{'🚀 自动发货' if p['delivery_mode'] == db.DELIVERY_AUTO else '🧑‍💻 人工发货'}")
    lines.append("调整数量后点「确认下单」，有券可以点「🎟 用优惠券」👇")
    await t.render(
        target,
        "\n".join(lines),
        kb.order_kb(product_id, qty, coupon["code"] if coupon else "", discount),
    )


async def confirm_order(target, product_id: int, qty: int, coupon_code: str = ""):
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

    subtotal = round(p["price"] * qty, 2)
    coupon, discount = None, 0.0
    if coupon_code:
        coupon, discount, err = db.validate_coupon(coupon_code, user["id"], p["id"], subtotal)
        if err:
            await target.answer(f"优惠券不可用：{err}", show_alert=True)
            coupon = None
            discount = 0.0
    amount = round(subtotal - discount, 2)

    order = db.place_order(
        user["id"], p, qty, amount, p["currency"], coupon=coupon, discount=discount
    )
    if order is None:   # 并发抢同一份库存 / 券刚被用掉
        await target.answer("手慢了，库存或优惠券刚被用掉，回去再试一次。", show_alert=True)
        return
    cfg = runtime.pay_config()

    mode_line = "🚀 自动发货（付款后立刻出卡）" if order["delivery_mode"] == db.DELIVERY_AUTO else "🧑‍💻 人工发货（付款后由管理员发出）"

    # 测试模式：支付先不管，直接落库，不调网关
    if not cfg["enabled"]:
        coupon_line = (
            f"优惠券：<code>{t.esc(order['coupon_code'])}</code> -{t.money(order['discount'], order['currency'])}\n"
            if order["coupon_code"]
            else ""
        )
        txt = (
            f"✅ <b>订单已创建！</b>\n\n"
            f"订单号：<code>{order['order_no']}</code>\n"
            f"商品：{t.esc(order['product_name'])} × {order['qty']}\n"
            f"{coupon_line}"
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
    coupon_line = (
        f"优惠券：<code>{t.esc(order['coupon_code'])}</code> -{t.money(order['discount'], order['currency'])}\n"
        if order["coupon_code"]
        else ""
    )
    txt = (
        f"🛒 <b>订单已创建</b>\n\n"
        f"订单号：<code>{order['order_no']}</code>\n"
        f"商品：{t.esc(order['product_name'])} × {order['qty']}\n"
        f"{coupon_line}"
        f"金额：<b>{t.money(order['amount'], order['currency'])}</b>\n"
        f"发货：{mode_line} · 请在 {runtime.order_expire_minutes()} 分钟内付款\n\n"
        f"请选择支付网络 👇"
    )
    await t.render(target, txt, kb.pay_methods_kb(order["id"], cfg["trade_types"]))


async def do_pay(target, order_id: int, trade_type: str):
    order = db.get_order(order_id)
    if not order:
        return await show_main(target)
    if order["status"] != "pending":
        await target.answer("该订单状态不允许支付", show_alert=True)
        return

    cfg = runtime.pay_config()
    # 面板里把这个网络取消勾选后，旧消息上的按钮就不该再生效
    if trade_type not in cfg["trade_types"]:
        await target.answer("这个支付网络已关闭，请重新选支付方式", show_alert=True)
        return
    fiat = cfg["fiat"]
    amount = runtime.to_fiat(order["amount"], order["currency"], fiat, cfg["rate"])
    notify_url = _notify_url()
    redirect_url = cfg["redirect_url"] or _base_url() + "/paid"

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
        href = t.esc(payment_url).replace('"', "")
        txt += f'\n\n<a href="{href}">🧾 打开收银台</a>'

    markup = kb.pay_kb(order["id"])
    # 直接发二维码图：买家在 Telegram 里就能扫，不用跳浏览器
    png = payqr.address_png(address) if address else None
    if png and await _send_photo_card(
        target, BufferedInputFile(png, filename="pay-qr.png"), txt, markup
    ):
        return
    await t.render(target, txt, markup)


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


ORDERS_PAGE_SIZE = 10


async def show_orders(target, page: int = 1):
    """我的订单：每页 10 条，往老了翻。"""
    user = db.upsert_user(
        target.from_user.id, target.from_user.username, target.from_user.first_name
    )
    total = db.count_orders_by_user(user["id"])
    page = max(1, int(page or 1))
    pages = max(1, (total + ORDERS_PAGE_SIZE - 1) // ORDERS_PAGE_SIZE)
    page = min(page, pages)
    orders = db.list_orders_by_user(
        user["id"], ORDERS_PAGE_SIZE, offset=(page - 1) * ORDERS_PAGE_SIZE
    )
    if not orders:
        await t.render(
            target, "📦 你还没有订单。\n\n点击「选购套餐」开始下单 👇", kb.orders_kb()
        )
        return
    lines = []
    for o in orders:
        coupon = f" · 券 -{t.money(o['discount'], o['currency'])}" if o["discount"] else ""
        lines.append(
            f"<b>#{o['id']}</b> {t.esc(o['product_name'])} × {o['qty']}\n"
            f"   {t.money(o['amount'], o['currency'])}{coupon} · "
            f"{t.STATUS_LABEL.get(o['status'], o['status'])} · {t.fmt_time(o['created_at'])}"
        )
    head = "📦 我的订单"
    if pages > 1:
        head += f"（第 {page}/{pages} 页，共 {total} 单）"
    await t.render(
        target,
        head + "：\n\n" + "\n\n".join(lines) + "\n\n点订单号可以看详情或申请售后 👇",
        kb.my_orders_kb(orders, page=page, pages=pages),
    )


async def show_order_detail(target, order_id: int):
    order = db.get_order(order_id)
    user = db.upsert_user(
        target.from_user.id, target.from_user.username, target.from_user.first_name
    )
    if not order or order["user_id"] != user["id"]:
        await target.answer("订单不存在", show_alert=True)
        return
    ticket_rows = db.tickets_for_order(order_id)
    tickets = ""
    if ticket_rows:
        tickets = "\n\n🛠 你的售后单：\n" + "\n".join(
            f"· #{tk['id']} {db.TICKET_KIND_LABEL.get(tk['kind'], tk['kind'])}"
            f" · {db.TICKET_STATUS_LABEL.get(tk['status'], tk['status'])}"
            for tk in ticket_rows[:3]
        )
    content = ""
    if order["status"] == "delivered" and order["delivery_content"]:
        content = f"\n\n<pre>{t.esc(order['delivery_content'][:800])}</pre>"
    txt = (
        f"🧾 <b>订单 #{order['id']}</b>\n\n"
        f"订单号：<code>{order['order_no']}</code>\n"
        f"商品：{t.esc(order['product_name'])} × {order['qty']}\n"
        f"金额：{t.money(order['amount'], order['currency'])}"
        + (f"（券 {t.esc(order['coupon_code'])} -{t.money(order['discount'], order['currency'])}）" if order["coupon_code"] else "")
        + f"\n状态：{t.STATUS_LABEL.get(order['status'], order['status'])}\n"
        f"发货：{'自动' if order['delivery_mode'] == db.DELIVERY_AUTO else '人工'}\n"
        f"下单：{t.fmt_time(order['created_at'])}"
        f"{content}{tickets}"
    )
    can_aftercare = order["status"] in ("paid", "delivered")
    product = db.get_product(order["product_id"])
    can_rebuy = bool(product and product["active"])
    await t.render(target, txt, kb.order_view_kb(order_id, can_aftercare, can_rebuy))


async def rebuy(target, order_id: int):
    """再来一单：直接带着原商品和数量进下单页，省得重新翻菜单。"""
    order = db.get_order(order_id)
    user = db.upsert_user(
        target.from_user.id, target.from_user.username, target.from_user.first_name
    )
    if not order or order["user_id"] != user["id"]:
        await target.answer("订单不存在", show_alert=True)
        return
    product = db.get_product(order["product_id"])
    if not product or not product["active"]:
        await target.answer("这个套餐已经下架了，看看别的？", show_alert=True)
        await show_categories(target)
        return
    if runtime.shop_closed():
        await target.answer("🚧 店铺休业中，暂不接单", show_alert=True)
        return
    await show_buy(target, product["id"], max(1, int(order["qty"] or 1)))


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
    if m.from_user.id != _admin_id():
        await m.answer("⛔ 无权限。")
        return
    token = admin_auth.make_link_token(m.from_user.id)
    exp = admin_auth.link_expires_at(token)
    exp_text = time.strftime("%m-%d %H:%M", time.localtime(exp)) if exp else "24 小时后"
    base = _base_url()
    url = f"{base.rstrip('/')}/admin/login?token={token}"

    # 自动识别到的地址还是本机/内网 → 提醒（公网访问一次面板就会自动学好）
    hint = ""
    host = base.split("://")[-1].split("/")[0].split(":")[0]
    if host in ("127.0.0.1", "localhost") or host.startswith(("10.", "192.168.", "172.")):
        hint = (
            "\n\nℹ️ 这个地址是本机的，手机上打不开。"
            "用电脑浏览器打开一次面板（公网 IP 或域名那个），地址会自动记下来，再发 <code>/admin</code> 就对了。"
        )
    await m.answer(
        f"🛠️ <b>管理后台</b>\n\n"
        f"专属链接（到 <b>{exp_text}</b> 前有效）：\n{url}\n\n"
        f"⚠️ 这个链接同一时间只有一条：再发一次 <code>/admin</code>，上面这条立刻失效。\n"
        f"打开后输入访问密码即可进入。{hint}",
        parse_mode="HTML",
        disable_web_page_preview=True,
    )


@router.message(Command("help"))
async def cmd_help(m: Message):
    await m.answer(wording.get("help"), parse_mode="HTML", disable_web_page_preview=True)


@router.message(Command("version"))
async def cmd_version(m: Message):
    """版本信息：谁都能看版本号；管理员还能看到 commit / 构建时间 / 运行时长。"""
    lines = version.public_lines()
    if m.from_user and m.from_user.id == _admin_id():
        st = updater.status()
        extra = version.admin_lines()
        if st["remote_short"] != "未知":
            tail = ""
            if st["available"] is True:
                tail = "（有新版本）"
            elif st["available"] is False:
                tail = "（已是最新）"
            extra.append(f"远端 <code>{st['remote_short']}</code>{tail}")
        lines.append("")
        lines.extend(extra)
    await m.answer("\n".join(lines), parse_mode="HTML", disable_web_page_preview=True)


@router.message(F.text)
async def on_text(m: Message):
    """文本输入：优惠券码 / 售后原因 / 数量，按待输入状态分派。"""
    uid = m.from_user.id if m.from_user else 0
    text = (m.text or "").strip()
    if not text or text.startswith("/"):
        return
    # 用户说了话 → 机器人上一条菜单不再在底部，下次点它要删掉重发
    t.mark_stale(m.chat.id if m.chat else uid)

    # 管理员 reply 转发的客服消息 = 直接回复那个买家（要在普通分派之前拦）
    if uid == _admin_id() and _admin_reply_target(m):
        await handle_admin_support_reply(m)
        return

    pending_coupon = _pending_coupon.pop(uid, None)
    if pending_coupon:
        pid, qty = pending_coupon
        await show_buy(m, pid, qty, text)
        return

    pending_ticket = _pending_ticket.pop(uid, None)
    if pending_ticket:
        order_id, kind = pending_ticket
        if len(text) < 4:
            await m.answer("描述太短了，麻烦补充一下（至少 4 个字）")
            _pending_ticket[uid] = (order_id, kind)
            return
        ticket_id = db.create_ticket(order_id, _user_id(m), kind, text, by="user")
        order = db.get_order(order_id)
        await notify.send_admin(
            "🛠 <b>新的售后工单</b>\n\n"
            f"工单：<code>#{ticket_id}</code>\n"
            f"类型：{db.TICKET_KIND_LABEL.get(kind, kind)}\n"
            f"订单：<code>{order['order_no'] if order else order_id}</code>\n"
            f"原因：{t.esc(text)}\n"
            f'<a href="{_admin_url("/admin/tickets")}">👉 去处理</a>'
        )
        await m.answer(
            f"✅ 已提交售后工单 <b>#{ticket_id}</b>，管理员处理后会在这里回复你。",
            parse_mode="HTML",
        )
        return

    pid = _pending_qty_input.pop(uid, None)
    if pid is not None:
        if not text.isdigit():
            _pending_qty_input[uid] = pid
            await m.answer("请直接输入数字（1-999）")
            return
        qty = int(text)
        if qty < 1 or qty > 999:
            await m.answer("数量需在 1-999 之间，请重新输入")
            _pending_qty_input[uid] = pid
            return
        await show_buy(m, pid, qty)
        return

    # 没有待输入状态：当成咨询转给客服（双向联系）
    if uid and uid != _admin_id() and runtime.support_enabled():
        await _forward_to_support(m, "text", text)


@router.message(F.photo)
async def on_photo(m: Message):
    """买家发截图 → 直接转给客服。"""
    db.upsert_user(m.from_user.id, m.from_user.username, m.from_user.first_name)
    if await _blocked(m):
        return
    if m.chat:
        t.mark_stale(m.chat.id)
    if runtime.support_enabled():
        await _forward_to_support(m, "photo", (m.caption or "").strip())


@router.message()
async def on_other_message(m: Message):
    """贴纸 / 文件 / 语音这类：告诉买家发文字或截图，别让他石沉大海。"""
    if not m.from_user or m.from_user.id == _admin_id():
        return
    if (m.text or "").startswith("/"):
        return
    if m.chat:
        t.mark_stale(m.chat.id)
    if not runtime.support_enabled():
        await m.answer("😅 这个我处理不了，点菜单里的「💬 联系客服」找我。")
        return
    await _forward_to_support(m, "other", (m.caption or m.text or "").strip())
    await m.answer("📎 文件我这边看不太方便，能发文字描述或截图吗？已经先转给客服了。")


# ---------- 联系客服 ----------

# 限流：tg_id -> 最近发消息的时间戳；防刷屏打断客服
_support_hits: dict[int, list[float]] = {}
SUPPORT_RATE_LIMIT = 6          # 每窗口条数
SUPPORT_RATE_WINDOW = 60        # 秒


def _support_rate_ok(tg_id: int) -> bool:
    now = time.time()
    hits = [x for x in _support_hits.get(tg_id, []) if now - x < SUPPORT_RATE_WINDOW]
    if len(hits) >= SUPPORT_RATE_LIMIT:
        _support_hits[tg_id] = hits
        return False
    hits.append(now)
    _support_hits[tg_id] = hits
    return True


def _support_header(user) -> str:
    uname = f"@{user['username']}" if user["username"] else "无用户名"
    return (
        "📨 <b>客服消息</b>\n\n"
        f"用户：{t.esc(user['first_name'] or '')}（{t.esc(uname)}）\n"
        f"TG：<code>{user['tg_id']}</code> · 内部 #{user['id']}\n\n"
    )


async def show_support(target):
    """客服入口：招呼语 + 客服时间 + 常见问题 + 外部客服 + 留言。"""
    if not runtime.support_enabled():
        await t.render(target, "客服暂未开放，稍后再试。", kb.main_menu_kb())
        return
    lines = [wording.get("support_intro")]
    span = runtime.support_hours()
    if span:
        start, end = span
        lines.append(f"🕘 客服时间：{start:02d}:00–{end:02d}:00（服务器时间）")
    if not runtime.support_online():
        lines.append(wording.get("support_offline"))
    lines.append("有事先看上面的常见问题；没有的话，直接把问题发过来就行（文字或截图都可以）。")
    await t.render(
        target,
        "\n\n".join(lines),
        kb.support_kb(
            runtime.support_pairs("support_faq"),
            runtime.support_pairs("support_links"),
        ),
    )


async def _forward_to_support(m: Message, kind: str = "text", body: str = "") -> None:
    """把买家的消息转给管理员，并把「管理员那条消息的 id」记下来，好让 reply 能回给本人。"""
    tg_id = m.from_user.id if m.from_user else 0
    if not tg_id or tg_id == _admin_id():
        return
    if body and body.startswith("/"):
        return
    if not _support_rate_ok(tg_id):
        await m.answer("消息有点快，先让我把这几条转过去，稍等一下再发。")
        return
    user = db.upsert_user(m.from_user.id, m.from_user.username, m.from_user.first_name)
    head = _support_header(user)
    sent = None
    try:
        if kind == "photo" and m.photo:
            sent = await m.bot.send_photo(
                _admin_id(), m.photo[-1].file_id,
                caption=(head + (t.esc(body) or "（图片）"))[:1020],
                parse_mode="HTML",
            )
        else:
            sent = await m.bot.send_message(
                _admin_id(),
                (head + (t.esc(body) or "（空消息）"))[:4000],
                parse_mode="HTML",
                disable_web_page_preview=True,
            )
    except Exception as exc:  # noqa: BLE001 - 管理员没开 bot / 被屏蔽
        logging.warning("客服消息转发失败: %s", exc)
    db.log_support(
        user["id"], user["tg_id"], "in", body, kind,
        admin_msg_id=sent.message_id if sent else None,
    )
    tail = "" if runtime.support_online() else "\n（现在不在客服时间，上班后回你）"
    await m.answer(
        "✅ 已收到，转给客服了。回复会由这个机器人发给你，不用再发一遍。" + tail
    )


def _admin_reply_target(m: Message):
    """管理员 reply 了某条「客服转发」消息 → 返回那条记录的买家。"""
    if not m.reply_to_message or not m.from_user:
        return None
    if m.from_user.id != _admin_id():
        return None
    return db.support_reply_target(m.reply_to_message.message_id)


async def handle_admin_support_reply(m: Message) -> None:
    row = _admin_reply_target(m)
    if not row:
        return
    body = (m.text or m.caption or "").strip()
    if not body:
        return
    ok = await notify.send(row["tg_id"], notify.support_reply(body))
    db.log_support(row["user_id"], row["tg_id"], "out", body, "text", by="admin")
    db.support_mark_read(row["user_id"])
    await m.answer(
        "✅ 已回复给用户" if ok else "❌ 没发出去（用户可能屏蔽了 bot），消息已存档"
    )


def _user_id(target) -> int:
    return db.upsert_user(
        target.from_user.id, target.from_user.username, target.from_user.first_name
    )["id"]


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
                wording.get("help"), parse_mode="HTML", disable_web_page_preview=True
            )
            return
        await show_main(c)
        return

    if data == "orders:list":
        await show_orders(c)
        return

    m = re.fullmatch(r"orders:page:(\d+)", data)
    if m:
        await show_orders(c, int(m.group(1)))
        return

    m = re.fullmatch(r"rebuy:(\d+)", data)
    if m:
        await rebuy(c, int(m.group(1)))
        return

    if data == "support:open":
        await show_support(c)
        return

    if data == "support:write":
        # 旧消息上的老按钮：现在不用先点「留言」，直接发消息就行
        await c.message.answer("直接把问题发过来就行（文字或截图都可以），我看到就会回。")
        return

    m = re.fullmatch(r"support:faq:(\d+)", data)
    if m:
        faq = runtime.support_pairs("support_faq")
        idx = int(m.group(1))
        if 0 <= idx < len(faq):
            q, a = faq[idx]
            await t.render(c, f"❓ <b>{t.esc(q)}</b>\n\n{t.esc(a)}", kb.support_back_kb())
        else:
            await show_support(c)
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

    m = re.fullmatch(r"desc:(\d+)", data)
    if m:
        await show_product_detail(c, int(m.group(1)))
        return

    m = re.fullmatch(r"gallery:(\d+)", data)
    if m:
        await show_gallery(c, int(m.group(1)))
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

    m = re.fullmatch(r"confirm:(\d+):(\d+)(?::([A-Za-z0-9_-]{1,32}))?", data)
    if m:
        await confirm_order(c, int(m.group(1)), int(m.group(2)), m.group(3) or "")
        return

    m = re.fullmatch(r"coupon:ask:(\d+):(\d+)", data)
    if m:
        _pending_coupon[c.from_user.id] = (int(m.group(1)), int(m.group(2)))
        await c.message.answer("🎟 把优惠券码发给我（直接发文字），例：SAVE10")
        return

    m = re.fullmatch(r"coupon:clear:(\d+):(\d+)", data)
    if m:
        await show_buy(c, int(m.group(1)), int(m.group(2)))
        return

    m = re.fullmatch(r"watch:(\d+)", data)
    if m:
        db.watch_stock(int(m.group(1)), c.from_user.id)
        await c.answer("🔔 到货后会第一时间通知你", show_alert=True)
        return

    m = re.fullmatch(r"order:view:(\d+)", data)
    if m:
        await show_order_detail(c, int(m.group(1)))
        return

    m = re.fullmatch(r"ticket:ask:(\d+)", data)
    if m:
        await t.render(
            c,
            "🛠 需要什么帮助？选一个类型 👇",
            kb.ticket_kind_kb(int(m.group(1))),
        )
        return

    m = re.fullmatch(r"ticket:kind:(\d+):(redeliver|refund|other)", data)
    if m:
        order_id, kind = int(m.group(1)), m.group(2)
        _pending_ticket[c.from_user.id] = (order_id, kind)
        await c.message.answer(
            f"请说明一下情况（{db.TICKET_KIND_LABEL.get(kind, kind)}），我转给管理员："
        )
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
