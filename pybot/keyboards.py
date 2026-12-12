from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from db import list_categories, list_products, get_product
from runtime import TRADE_TYPES


def main_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🛍️ 选购套餐", callback_data="cat:root"),
                InlineKeyboardButton(text="📦 我的订单", callback_data="orders:list"),
            ],
            [InlineKeyboardButton(text="❓ 使用帮助", callback_data="help")],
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
    products = list_products(category_id)
    rows = [
        [
            InlineKeyboardButton(
                text=f"{p['name']} — ${p['price']:.2f}",
                callback_data=f"prod:{p['id']}",
            )
        ]
        for p in products
    ]
    rows.append([InlineKeyboardButton(text="⬅️ 返回", callback_data="cat:root")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def product_detail_kb(product_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🛒 购买", callback_data=f"buy:{product_id}"),
                InlineKeyboardButton(text="⬅️ 返回", callback_data="cat:root"),
            ]
        ]
    )


def order_kb(product_id: int, qty: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="➖", callback_data=f"qty:{product_id}:{qty}:-1"
                ),
                InlineKeyboardButton(text=f"数量: {qty}", callback_data="qty:noop"),
                InlineKeyboardButton(
                    text="➕", callback_data=f"qty:{product_id}:{qty}:1"
                ),
            ],
            [
                InlineKeyboardButton(
                    text="✏️ 直接输入数量",
                    callback_data=f"qtyinput:{product_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="✅ 确认下单", callback_data=f"confirm:{product_id}:{qty}"
                )
            ],
            [InlineKeyboardButton(text="❌ 取消", callback_data="cancel:order")],
        ]
    )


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


PAY_METHODS = TRADE_TYPES


def pay_methods_kb(order_id: int) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=name, callback_data=f"paydo:{order_id}:{code}")]
        for code, name in PAY_METHODS
    ]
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
