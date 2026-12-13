"""bot 对外文案：全部可以在面板「文案」页改，改完立刻生效，不用重启。

- 存 `admin_settings.text_<key>`，没设过就用这里的 DEFAULTS；
- 空字符串 = 用默认（面板里清空即恢复默认）；
- 文案里可以用 `{name}` 占位，会替换成买家昵称（已做 HTML 转义）。
"""
from __future__ import annotations

import re

import runtime

# key → (面板上的标题, 默认文案, 说明)
FIELDS: dict[str, tuple[str, str, str]] = {
    "welcome_title": (
        "欢迎标题",
        "👋 你好，{name}！",
        "点 /start 第一行。{name} 会换成买家昵称；没有昵称时连同前面的逗号一起去掉。",
    ),
    "welcome_body": (
        "欢迎正文",
        "欢迎使用 <b>FakaBot</b> eSIM 发卡机器人。\n"
        "全球 eSIM 流量套餐，即买即用，自动发货。\n\n"
        "请选择下方功能 👇",
        "支持 Telegram HTML：<b>粗体</b>、<i>斜体</i>、<a href=\"…\">链接</a>、<code>等宽</code>。换行直接回车。",
    ),
    "help": (
        "使用帮助",
        "❓ <b>使用帮助</b>\n\n"
        "<code>/start</code> — 开始 / 主菜单\n"
        "<code>/shop</code> — 选购 eSIM 套餐\n"
        "<code>/orders</code> — 我的订单\n"
        "<code>/admin</code> — 管理面板（仅管理员）\n"
        "<code>/help</code> — 本帮助\n\n"
        "选购流程：选择国家 → 选择套餐 → 购买 → 调整数量 → 确认下单 → 支付 USDT → 自动发货。",
        "/help 和主菜单「使用帮助」按钮显示这段。",
    ),
    "closed_banner": (
        "休业横幅",
        "🚧 <b>店铺休业中</b>\n当前只可浏览，暂不接单。恢复后会立即开放下单。\n\n",
        "休业模式开启时，每个页面顶上都会加这段。",
    ),
    "btn_shop": ("按钮：选购套餐", "🛍️ 选购套餐", "主菜单第一个按钮的文字，emoji 可留可去。"),
    "btn_orders": ("按钮：我的订单", "📦 我的订单", "主菜单第二个按钮的文字。"),
    "btn_help": ("按钮：使用帮助", "❓ 使用帮助", "主菜单第三个按钮的文字。"),
    "btn_support": ("按钮：联系客服", "💬 联系客服", "主菜单第四个按钮的文字。"),
    "support_intro": (
        "客服招呼语",
        "💬 <b>联系客服</b>\n\n"
        "有问题直接发消息给我，会转给人工客服，回复也会由我转给你。\n"
        "发之前可以先看看下面的常见问题，八成已经写好了。",
        "点「联系客服」时第一段话。",
    ),
    "support_offline": (
        "非工作时间提示",
        "🌙 现在不在客服时间，消息我照样收下了，上班后第一时间回你。",
        "当前时间不在客服时段时，接在上面那条后面显示。",
    ),
}

# 按钮类文案短，单行输入；其余用 textarea
BUTTON_KEYS = ("btn_shop", "btn_orders", "btn_help", "btn_support")


def default_of(key: str) -> str:
    return FIELDS[key][1]


def get(key: str) -> str:
    """取当前生效的文案：面板改过就用改过的，空值回落默认。"""
    raw = runtime.get(f"text_{key}", "")
    if raw is None or str(raw).strip() == "":
        return default_of(key)
    return str(raw)


def is_overridden(key: str) -> bool:
    raw = runtime.get(f"text_{key}", "")
    return raw is not None and str(raw).strip() != ""


def set_value(key: str, value: str) -> None:
    """写文案；传空 = 恢复默认。"""
    if key not in FIELDS:
        raise KeyError(key)
    text = str(value or "")
    if text.strip() == "":
        runtime.reset(f"text_{key}")
    else:
        runtime.set_value(f"text_{key}", text)


def reset_all() -> int:
    for key in FIELDS:
        runtime.reset(f"text_{key}")
    return len(FIELDS)


def fill(text: str, name: str = "") -> str:
    """把 {name} 换成已转义的昵称；没有昵称时连前面的逗号一起收掉。"""
    out = str(text or "")
    if not name:
        out = re.sub(r"[，,]\s*\{name\}", "", out)
        return out.replace("{name}", "")
    return out.replace("{name}", name)


def welcome(name_escaped: str = "") -> str:
    """主菜单顶部整块文案（标题 + 正文 + 休业横幅由调用方拼）。"""
    title = fill(get("welcome_title"), name_escaped)
    body = fill(get("welcome_body"), name_escaped)
    return f"{title}\n\n{body}".strip()
