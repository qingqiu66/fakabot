from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

import wording
from db import list_categories, list_products, get_product
import runtime
from runtime import TRADE_TYPES


def _text(key: str, fallback: str) -> str:
    """按钮文案：优先面板里改过的，出任何岔子都退回写死的默认值。"""
    try:
        return wording.get(key) or fallback
    except Exception:  # noqa: BLE001 - 文案读不到不能影响发键盘
        return fallback


def main_menu_kb() -> InlineKeyboardMarkup:
    # 按钮文字可在面板「文案」页改；没改就用默认
    labels = {
        "shop": _text("btn_shop", "🛍️ 选购套餐"),
        "orders": _text("btn_orders", "📦 我的订单"),
        "help": _text("btn_help", "❓ 使用帮助"),
        "support": _text("btn_support", "💬 联系客服"),
    }
    rows = [
        [
            InlineKeyboardButton(text=labels["shop"], callback_data="cat:root"),
            InlineKeyboardButton(text=labels["orders"], callback_data="orders:list"),
        ],
    ]
    second = [InlineKeyboardButton(text=labels["help"], callback_data="help")]
    if runtime.support_enabled():
        second.append(InlineKeyboardButton(text=labels["support"], callback_data="support:open"))
    rows.append(second)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def support_kb(faq: list[tuple[str, str]] | None = None,
               links: list[tuple[str, str]] | None = None) -> InlineKeyboardMarkup:
    """客服页：常见问题 → 外部客服 → 回主菜单。留言不用按钮，直接发消息即可。"""
    rows: list[list[InlineKeyboardButton]] = []
    for i, (q, _a) in enumerate((faq or [])[:6]):
        rows.append([InlineKeyboardButton(text=f"❓ {q}"[:60], callback_data=f"support:faq:{i}")])
    for name, url in (links or [])[:3]:
        if url.startswith("http"):
            rows.append([InlineKeyboardButton(text=f"👤 {name}"[:60], url=url)])
    rows.append([InlineKeyboardButton(text="🏠 主菜单", callback_data="menu:home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def support_back_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="⬅️ 返回客服", callback_data="support:open")],
            [InlineKeyboardButton(text="🏠 主菜单", callback_data="menu:home")],
        ]
    )


def categories_kb(categories) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=c["name"], callback_data=f"cat:{c['id']}")]
        for c in categories
    ]
    rows.append([InlineKeyboardButton(text="🏠 主菜单", callback_data="menu:home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def products_kb(category_id: int) -> InlineKeyboardMarkup:
    return products_kb_for(list_products(category_id))


def products_kb_for(products, specs: dict | None = None) -> InlineKeyboardMarkup:
    """套餐列表：带规格的主商品只显示"起价"，点进去再选规格。"""
    specs = specs or {}
    rows = []
    for p in products:
        children = specs.get(p["id"]) or []
        if children:
            low = min(c["price"] for c in children)
            label = f"{p['name']} — ${low:.2f} 起"
        else:
            label = f"{p['name']} — ${p['price']:.2f}"
        rows.append(
            [InlineKeyboardButton(text=label[:60], callback_data=f"prod:{p['id']}")]
        )
    rows.append([InlineKeyboardButton(text="⬅️ 返回", callback_data="cat:root")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def product_detail_kb(product_id: int, sold_out: bool = False, has_detail: bool = False,
                      has_images: bool = False, parent_id: int | None = None) -> InlineKeyboardMarkup:
    extra = []
    if has_detail:
        extra.append(InlineKeyboardButton(text="📄 商品详情", callback_data=f"desc:{product_id}"))
    if has_images:
        extra.append(InlineKeyboardButton(text="🖼 更多图片", callback_data=f"gallery:{product_id}"))
    back = (
        InlineKeyboardButton(text="⬅️ 其他规格", callback_data=f"prod:{parent_id}")
        if parent_id
        else InlineKeyboardButton(text="⬅️ 返回", callback_data="cat:root")
    )
    if sold_out:
        return InlineKeyboardMarkup(
            inline_keyboard=[
                *([extra] if extra else []),
                [InlineKeyboardButton(text="🔔 到货提醒我", callback_data=f"watch:{product_id}")],
                [back],
            ]
        )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🛒 购买", callback_data=f"buy:{product_id}"),
                back,
            ],
            *([extra] if extra else []),
        ]
    )


def specs_kb(parent_id: int, specs, has_detail: bool = False) -> InlineKeyboardMarkup:
    """主商品的规格选择：每个规格一行，直接点进去看详情。"""
    rows = [
        [
            InlineKeyboardButton(
                text=f"{s['spec_name'] or s['name']} · ${s['price']:.2f}"[:60],
                callback_data=f"prod:{s['id']}",
            )
        ]
        for s in specs[:10]
    ]
    tail = []
    if has_detail:
        tail.append(InlineKeyboardButton(text="📄 商品详情", callback_data=f"desc:{parent_id}"))
    tail.append(InlineKeyboardButton(text="⬅️ 返回", callback_data="cat:root"))
    rows.append(tail)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def detail_back_kb(product_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🛒 购买", callback_data=f"buy:{product_id}"),
                InlineKeyboardButton(text="⬅️ 返回", callback_data=f"prod:{product_id}"),
            ]
        ]
    )


def order_kb(product_id: int, qty: int, coupon_code: str = "", discount: float = 0.0) -> InlineKeyboardMarkup:
    confirm_data = f"confirm:{product_id}:{qty}:{coupon_code}" if coupon_code else f"confirm:{product_id}:{qty}"
    rows = [
        [
            InlineKeyboardButton(text="➖", callback_data=f"qty:{product_id}:{qty}:-1"),
            InlineKeyboardButton(text=f"数量: {qty}", callback_data="qty:noop"),
            InlineKeyboardButton(text="➕", callback_data=f"qty:{product_id}:{qty}:1"),
        ],
        [InlineKeyboardButton(text="✏️ 直接输入数量", callback_data=f"qtyinput:{product_id}")],
        [
            InlineKeyboardButton(
                text="✅ 确认下单", callback_data=confirm_data
            )
        ],
    ]
    if coupon_code:
        rows.append(
            [InlineKeyboardButton(text=f"❌ 去掉券 {coupon_code}", callback_data=f"coupon:clear:{product_id}:{qty}")]
        )
    else:
        rows.append(
            [InlineKeyboardButton(text="🎟 用优惠券", callback_data=f"coupon:ask:{product_id}:{qty}")]
        )
    rows.append([InlineKeyboardButton(text="❌ 取消", callback_data="cancel:order")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def orders_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🏠 主菜单", callback_data="menu:home")]
        ]
    )


def back_kb() -> InlineKeyboardMarkup:
    """休业 / 缺货这类"只能看"的页面：只留返回。"""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="⬅️ 返回分类", callback_data="cat:root"),
                InlineKeyboardButton(text="🏠 主菜单", callback_data="menu:home"),
            ]
        ]
    )


def my_orders_kb(orders, page: int = 1, pages: int = 1) -> InlineKeyboardMarkup:
    """订单列表：每单一行，点进去看详情/售后；多了往老了翻。"""
    rows = [
        [
            InlineKeyboardButton(
                text=f"#{o['id']} {o['product_name'][:14]} · {o['status']}",
                callback_data=f"order:view:{o['id']}",
            )
        ]
        for o in orders[:10]
    ]
    nav = []
    if page > 1:
        nav.append(InlineKeyboardButton(text="⬅️ 更新", callback_data=f"orders:page:{page - 1}"))
    if page < pages:
        nav.append(InlineKeyboardButton(text="更早 ➡️", callback_data=f"orders:page:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton(text="🛒 选购套餐", callback_data="cat:root")])
    rows.append([InlineKeyboardButton(text="🏠 主菜单", callback_data="menu:home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def order_view_kb(order_id: int, can_aftercare: bool, can_rebuy: bool = True) -> InlineKeyboardMarkup:
    rows = []
    if can_rebuy:
        rows.append([InlineKeyboardButton(text="🔁 再来一单", callback_data=f"rebuy:{order_id}")])
    if can_aftercare:
        rows.append([InlineKeyboardButton(text="🛠 申请售后", callback_data=f"ticket:ask:{order_id}")])
    rows.append([InlineKeyboardButton(text="⬅️ 我的订单", callback_data="orders:list")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def ticket_kind_kb(order_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📦 补发 / 重新发货", callback_data=f"ticket:kind:{order_id}:redeliver")],
            [InlineKeyboardButton(text="💸 退款", callback_data=f"ticket:kind:{order_id}:refund")],
            [InlineKeyboardButton(text="❓ 其他问题", callback_data=f"ticket:kind:{order_id}:other")],
            [InlineKeyboardButton(text="⬅️ 返回订单", callback_data=f"order:view:{order_id}")],
        ]
    )


PAY_METHODS = TRADE_TYPES


def pay_methods_kb(order_id: int, methods=None) -> InlineKeyboardMarkup:
    """支付网络键盘：只列出面板勾选过的网络（未勾选的不显示）。"""
    wanted = set(methods) if methods else {code for code, _ in PAY_METHODS}
    rows = [
        [InlineKeyboardButton(text=name, callback_data=f"paydo:{order_id}:{code}")]
        for code, name in PAY_METHODS
        if code in wanted
    ]
    if not rows:
        rows.append([InlineKeyboardButton(text="⚠️ 暂未开通支付网络", callback_data="qty:noop")])
    rows.append(
        [InlineKeyboardButton(text="❌ 取消订单", callback_data=f"cancelpay:{order_id}")]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def pay_kb(order_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🔄 我已付款，刷新状态", callback_data=f"pay:check:{order_id}"
                )
            ],
            [
                InlineKeyboardButton(
                    text="❌ 取消订单", callback_data=f"cancelpay:{order_id}"
                )
            ],
        ]
    )
