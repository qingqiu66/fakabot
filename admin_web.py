"""管理后台 Web 页面（aiohttp）。

外壳按 ui-interaction-spec v2.4.1 的 console-shell 契约：
  桌面 ≥861px  顶部胶囊 rail（sticky）+ 右上工具胶囊 + 玻璃主面板（跨整行）
  手机 ≤860px  顶部工具行 + 内容 + 底部 4 格标签栏（第 4 格「更多」开玻璃 Sheet）

双因子登录：/admin 链接 token（短随机串，DB）+ 密码（scrypt）。
会话：短随机 token（cookie）+ ML-DSA 签名存 DB。

页面：概览 / 商品 / 分类 / 订单（含手动发货、手动收款）/ 用户 / 支付 / 设置
UI 语汇：tokens.css（四级字号、单强调色）+ liquid.css（材质）+ rail.css（胶囊）+ console.css（组件）
"""
import os
import time
from urllib.parse import quote, urlencode

from aiohttp import web

import admin_auth
import db
import epusdt
import media
import notify
import runtime
import service
import updater
import version
import wording
from config import ADMIN_TOKEN_TTL_HOURS, DB_PATH
from text import esc, fmt_time, money

COOKIE_NAME = "fakabot_admin"

# ---------------- 图标（一页一套 24×24 路径，rail / 标签栏 / Sheet 共用） ----------------
ICONS = {
    "overview": "M3 13h8V3H3v10zm0 8h8v-6H3v6zm10 0h8V11h-8v10zm0-18v6h8V3h-8z",
    "products": "M20 6h-2.18c.11-.31.18-.65.18-1a2.996 2.996 0 0 0-5.5-1.65l-.5.67-.5-.68C10.96 2.54 10.05 2 9 2 7.34 2 6 3.34 6 5c0 .35.07.69.18 1H4c-1.11 0-1.99.89-1.99 2L2 19c0 1.11.89 2 2 2h16c1.11 0 2-.89 2-2V8c0-1.11-.89-2-2-2zm-5-2c.55 0 1 .45 1 1s-.45 1-1 1-1-.45-1-1 .45-1 1-1zM9 4c.55 0 1 .45 1 1s-.45 1-1 1-1-.45-1-1 .45-1 1-1zm11 15H4v-2h16v2zm0-5H4V8h5.08L7 10.83 8.62 12 11 8.76l1-1.36 1 1.36L15.38 12 17 10.83 14.92 8H20v6z",
    "orders": "M19 3H5c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h14c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2zm-7 14H7v-2h5v2zm4-4H7v-2h9v2zm0-4H7V7h9v2z",
    "pay": "M20 4H4a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2zm0 4H4V6h16v2zm-8 8H6v-2h6v2zm4 0h-2v-2h2v2z",
    "users": "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zm0 2c-3.33 0-6 1.34-6 3v1h12v-1c0-1.66-2.67-3-6-3z",
    "settings": "M19.14 12.94c.04-.3.06-.61.06-.94 0-.32-.02-.64-.07-.94l2.03-1.58a.49.49 0 0 0 .12-.61l-1.92-3.32a.488.488 0 0 0-.59-.22l-2.39.96c-.5-.38-1.03-.7-1.62-.94l-.36-2.54a.484.484 0 0 0-.48-.41h-3.84c-.24 0-.43.17-.47.41l-.36 2.54c-.59.24-1.13.57-1.62.94l-2.39-.96c-.22-.08-.47 0-.59.22L2.74 8.87c-.12.21-.08.47.12.61l2.03 1.58c-.05.3-.09.63-.09.94s.02.64.07.94l-2.03 1.58a.49.49 0 0 0-.12.61l1.92 3.32c.12.22.37.29.59.22l2.39-.96c.5.38 1.03.7 1.62.94l.36 2.54c.05.24.24.41.48.41h3.84c.24 0 .44-.17.47-.41l.36-2.54c.59-.24 1.13-.56 1.62-.94l2.39.96c.22.08.47 0 .59-.22l1.92-3.32c.12-.22.07-.47-.12-.61l-2.01-1.58zM12 15.6c-1.98 0-3.6-1.62-3.6-3.6s1.62-3.6 3.6-3.6 3.6 1.62 3.6 3.6-1.62 3.6-3.6 3.6z",
    "categories": "M12 2 4 6v12l8 4 8-4V6l-8-4zm0 2.2 5.6 2.8L12 9.8 6.4 7 12 4.2zM6 8.7l5 2.5v7.6l-5-2.5V8.7zm7 10.1v-7.6l5-2.5v7.6l-5 2.5z",
    "text": "M3 6v2h18V6H3zm0 5h18v-2H3v2zm0 7h12v-2H3v2z",
    "support": "M20 2H4a2 2 0 0 0-2 2v18l4-4h14a2 2 0 0 0 2-2V4a2 2 0 0 0-2-2zM7 9h10v2H7V9zm0 4h7v2H7v-2z",
    "env": "M4 6h16v2H4V6zm0 5h16v2H4v-2zm0 5h10v2H4v-2z",
    "more": "M6 10a2 2 0 1 0 0 4 2 2 0 0 0 0-4zm6 0a2 2 0 1 0 0 4 2 2 0 0 0 0-4zm6 0a2 2 0 1 0 0 4 2 2 0 0 0 0-4z",
    "sun": "M12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10zm0-13a1 1 0 0 1 1 1v1a1 1 0 1 1-2 0V5a1 1 0 0 1 1-1zm0 14a1 1 0 0 1 1 1v1a1 1 0 1 1-2 0v-1a1 1 0 0 1 1-1zM4 12a1 1 0 0 1 1-1h1a1 1 0 1 1 0 2H5a1 1 0 0 1-1-1zm14 0a1 1 0 0 1 1-1h1a1 1 0 1 1 0 2h-1a1 1 0 0 1-1-1zM6.3 6.3a1 1 0 0 1 1.4 0l.7.7a1 1 0 0 1-1.4 1.4l-.7-.7a1 1 0 0 1 0-1.4zm9.3 9.3a1 1 0 0 1 1.4 0l.7.7a1 1 0 0 1-1.4 1.4l-.7-.7a1 1 0 0 1 0-1.4zm1.4-9.3a1 1 0 0 1 0 1.4l-.7.7a1 1 0 0 1-1.4-1.4l.7-.7a1 1 0 0 1 1.4 0zM7.7 15.6a1 1 0 0 1 1.4 1.4l-.7.7a1 1 0 0 1-1.4-1.4l.7-.7z",
    "moon": "M12.7 3a7 7 0 1 0 8.3 8.9A5.6 5.6 0 0 1 12.7 3z",
    "close": "M7 9l5 5 5-5",
    "search": "M10 4a6 6 0 1 0 3.5 10.9l3.3 3.3 1.4-1.4-3.3-3.3A6 6 0 0 0 10 4zm0 2a4 4 0 1 1 0 8 4 4 0 0 1 0-8z",
    "box": "M12 2 4 6v12l8 4 8-4V6l-8-4zm0 2.2 5.6 2.8L12 9.8 6.4 7 12 4.2zM6 8.7l5 2.5v7.6l-5-2.5V8.7zm7 10.1v-7.6l5-2.5v7.6l-5 2.5z",
}

# 桌面 rail：只放每天要看的几项；支付 / 文案 / 分类 收进「设置」里的快捷入口
NAV = [
    ("overview", "概览", "/admin"),
    ("products", "商品", "/admin/products"),
    ("orders", "订单", "/admin/orders"),
    ("support", "客服", "/admin/support"),
    ("users", "用户", "/admin/users"),
    ("settings", "设置", "/admin/settings"),
]

# 手机标签栏：3 个主入口 + 「更多」（手机上全都能点到）
TAB_PRIMARY = NAV[:3]
TAB_MORE = [
    ("support", "客服", "/admin/support"),
    ("users", "用户", "/admin/users"),
    ("pay", "支付", "/admin/pay"),
    ("text", "文案", "/admin/text"),
    ("categories", "分类", "/admin/categories"),
    ("settings", "设置", "/admin/settings"),
]

# 「设置」页顶部的二级入口（桌面上这些不进一级导航）
SETTINGS_LINKS = [
    ("pay", "支付配置", "/admin/pay", "网关地址 / 令牌 / 收单网络 / 汇率"),
    ("text", "文案", "/admin/text", "欢迎语 / 帮助 / 休业横幅 / 按钮文字"),
    ("categories", "分类", "/admin/categories", "国家 / 地区分组"),
]

STATUS_LABEL = {
    "pending": "待支付",
    "paid": "待发货",
    "delivered": "已发货",
    "expired": "已过期",
    "refunded": "已退款",
    "cancelled": "已取消",
}

STATUS_TONE = {
    "pending": "warn",
    "paid": "on",
    "delivered": "ok",
    "expired": "muted",
    "refunded": "muted",
    "cancelled": "muted",
}


# ---------------- HTML 小工具 ----------------

def icon(key: str, cls: str = "ico", size: int = 18) -> str:
    path = ICONS.get(key, ICONS["box"])
    return (
        f'<svg class="{cls}" width="{size}" height="{size}" viewBox="0 0 24 24" '
        f'fill="currentColor" aria-hidden="true"><path d="{path}"/></svg>'
    )


def status_tag(status: str) -> str:
    tone = STATUS_TONE.get(status, "muted")
    return f'<span class="tag tag--{tone}"><i class="tag__dot"></i>{esc(STATUS_LABEL.get(status, status))}</span>'


def switch_field(label: str, name: str, checked: bool, value: str = "1", cls: str = "") -> str:
    on = " checked" if checked else ""
    return (
        f'<label class="switch {cls}">'
        f'<input type="checkbox" name="{name}" value="{esc(value)}"{on}>'
        f"<span>{esc(label)}</span></label>"
    )


def field(label: str, control: str, hint: str = "", cls: str = "") -> str:
    hint_html = f'<span class="field__hint">{esc(hint)}</span>' if hint else ""
    label_html = f'<label class="field__label">{esc(label)}</label>' if label else ""
    return f'<div class="field {cls}">{label_html}{control}{hint_html}</div>'


def kv(k: str, v: str, full: bool = False) -> str:
    cls = "kv kv--full" if full else "kv"
    return f'<div class="{cls}"><div class="kv__k">{esc(k)}</div><div class="kv__v">{v}</div></div>'


def empty(text: str, ico: str = "box") -> str:
    return f'<div class="empty"><span class="empty__ico">{icon(ico, "ico", 20)}</span><span>{esc(text)}</span></div>'


def page_head(title: str, meta: str = "", tools: str = "") -> str:
    meta_html = f'<p class="page-meta">{meta}</p>' if meta else ""
    return (
        f'<header class="page-head"><div class="page-head__text">'
        f'<h1 class="page-title">{esc(title)}</h1>{meta_html}</div>'
        f'<div class="page-tools">{tools}</div></header>'
    )


def section(label: str) -> str:
    return f'<h2 class="section">{esc(label)}</h2>'


def btn(label: str, href: str = "", kind: str = "", attrs: str = "") -> str:
    cls = "btn" + (f" btn--{kind}" if kind else "")
    extra = f" {attrs}" if attrs else ""
    if href:
        return f'<a class="{cls}" href="{href}"{extra}>{label}</a>'
    type_attr = "" if "type=" in attrs else ' type="submit"'
    return f'<button class="{cls}"{type_attr}{extra}>{label}</button>'



def _ts(ms) -> str:
    return fmt_time(ms) if ms else "—"


def _toast(request: web.Request) -> str:
    msg = (request.query.get("msg") or "").strip()
    if not msg:
        return ""
    kind = (request.query.get("k") or "ok").strip()
    cls = {"ok": "toast--ok", "bad": "toast--bad"}.get(kind, "toast--info")
    return (
        f'<div class="toast {cls}" role="status">'
        f'<i class="toast__dot"></i><span class="toast__msg">{esc(msg)}</span>'
        f'<button class="toast__x" type="button" aria-label="关闭">'
        f'<svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">'
        f'<path d="M18.3 5.7 12 12l6.3 6.3-1.4 1.4L10.6 13.4 4.3 19.7 2.9 18.3 9.2 12 2.9 5.7 4.3 4.3l6.3 6.3 6.3-6.3z"/></svg>'
        f"</button></div>"
    )


def _found(path: str, msg: str = "", kind: str = "ok"):
    if msg:
        sep = "&" if "?" in path else "?"
        raise web.HTTPFound(f"{path}{sep}msg={quote(msg)}&k={kind}")
    raise web.HTTPFound(path)


def _nav_label(page: str) -> str:
    for key, label, _ in NAV + [("categories", "分类", "/admin/categories")]:
        if key == page:
            return label
    for key, label, _ in TAB_MORE:
        if key == page:
            return label
    return "概览"


# ---------------- 外壳 ----------------

def _rail(active: str) -> str:
    parts = []
    for key, label, href in NAV:
        on = " is-active" if key == active else ""
        cur = ' aria-current="page"' if key == active else ""
        parts.append(
            f'<a class="rail__item{on}" href="{href}" data-label="{label}"{cur}>'
            f'{icon(key)}<span class="rail__label">{label}</span></a>'
        )
    items = "".join(parts)
    return f"""
    <aside class="rail lg" id="rail" aria-label="主导航">
      <a class="rail__brand" href="/admin" aria-label="FakaBot 管理后台">
        <span class="brand__mark">🛠</span><span class="rail__name">FakaBot</span>
      </a>
      <nav class="rail__nav">{items}</nav>
      <button class="rail__toggle" aria-label="展开导航" aria-expanded="false">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M9 18l6-6-6-6"/></svg>
        <span class="rail__label">展开</span>
      </button>
    </aside>"""


def _top(active: str) -> str:
    return f"""
    <header class="top">
      <div class="top__tools lg">
        <span class="crumb"><b>{esc(_nav_label(active))}</b></span>
        <button class="iconbtn" id="themeToggle" type="button" aria-label="切换主题">
          <span class="ico-sun">{icon("sun", "ico", 18)}</span>
          <span class="ico-moon" style="display:none">{icon("moon", "ico", 18)}</span>
        </button>
        <a class="btn btn--ghost btn--sm" href="/admin/logout">退出</a>
      </div>
    </header>"""


def _tabbar(active: str, paid_count: int) -> str:
    def item(key: str, label: str, href: str, badge: int = 0) -> str:
        on = " is-on" if active == key else ""
        badge_html = f'<i class="tabbar__badge">{badge}</i>' if badge else ""
        return (
            f'<a class="tabbar__item{on}" href="{href}" data-key="{key}">'
            f'{badge_html}{icon(key, "ico", 20)}<span>{label}</span></a>'
        )

    items = "".join(item(k, label, href, paid_count if k == "orders" else 0) for k, label, href in TAB_PRIMARY)
    overflow = any(k == active for k, _, _ in TAB_MORE)
    more_on = " is-on" if overflow else ""
    return f"""
    <nav class="tabbar lg" id="tabbar" aria-label="底部导航">
      <i class="tabbar__ind" id="tabbarInd" aria-hidden="true"></i>
      {items}
      <button class="tabbar__item tabbar__more{more_on}" id="tabbarMore" type="button"
              data-key="more" aria-haspopup="dialog" aria-controls="moreSheet" aria-expanded="false"
              aria-label="更多" data-more-icon="{esc(icon("more", "ico", 20))}">
        <span class="tabbar__more-ico">{icon("more", "ico", 20)}</span>
        <span class="tabbar__more-label">更多</span>
      </button>
    </nav>"""


def _sheet() -> str:
    tiles = "".join(
        f'<a class="tile" href="{href}" data-key="{key}" data-label="{label}" '
        f'data-short="{label[:2]}">{icon(key, "ico", 20)}<span>{label}</span></a>'
        for key, label, href in TAB_MORE
    )
    return f"""
    <div class="sheet-scrim" id="sheetScrim" hidden></div>
    <section class="sheet lg lg--thick lg--refr" id="moreSheet" role="dialog" aria-modal="true"
             aria-label="更多入口" hidden>
      <div class="sheet__grip" aria-hidden="true"></div>
      <div class="sheet__head">
        <b>更多</b>
        <button class="iconbtn" type="button" data-sheet-close aria-label="关闭">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
            <path d="M18.3 5.7 12 12l6.3 6.3-1.4 1.4L10.6 13.4 4.3 19.7 2.9 18.3 9.2 12 2.9 5.7 4.3 4.3l6.3 6.3 6.3-6.3z"/></svg>
        </button>
      </div>
      <div class="tiles" id="moreTiles">{tiles}</div>
    </section>"""


THEME_BOOT = """
<script>
(function(){try{var t=localStorage.getItem('fakabot.theme');
if(!t)t=matchMedia('(prefers-color-scheme: light)').matches?'light':'dark';
document.documentElement.dataset.theme=t==='light'?'light':'dark';}catch(e){}})();
</script>"""


def shell(active: str, title: str, body: str, toast: str = "", paid_count: int = 0,
          plain: bool = False, flash: str = "") -> str:
    """外壳：桌面 胶囊 rail + 工具胶囊 + 玻璃面板；手机 4 格标签栏 + 更多 Sheet。

    plain=True 用于登录页：不带一级导航，只留品牌与主题切换，面板收窄居中。
    flash=刚保存的那条记录的 id：给它闪一下，省得用户在一屏里找。
    """
    if plain:
        inner = f"""
<div class="app app--plain">
  <header class="top">
    <div class="top__tools lg">
      <span class="crumb"><b>FakaBot</b></span>
      <button class="iconbtn" id="themeToggle" type="button" aria-label="切换主题">
        <span class="ico-sun">{icon("sun", "ico", 18)}</span>
        <span class="ico-moon" style="display:none">{icon("moon", "ico", 18)}</span>
      </button>
    </div>
  </header>
  <main class="glass panel lg lg--refr">{body}</main>
</div>
{toast}"""
    else:
        strip = ""
        if runtime.shop_closed():
            strip = (
                '<div class="notice"><i class="notice__dot" aria-hidden="true"></i>'
                "<span>店铺休业中：bot 里只能浏览、不能下单。</span>"
                '<form class="notice__act" method="post" action="/admin/settings/shop">'
                f'{btn("恢复营业", kind="sm")}</form></div>'
            )
        inner = f"""
<div class="app">
  {_rail(active)}
  {_top(active)}
  <main class="glass panel lg lg--refr">{strip}{body}</main>
</div>
{_tabbar(active, paid_count)}
{_sheet()}
{toast}
<script>window.__flash = {quote(flash or "")};</script>"""
    return f"""<!doctype html>
<html lang="zh-CN" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>{esc(title)} · FakaBot 管理</title>
<!-- ui-spec:allow R7-dark-font-weight 理由：暗色字重降档写在 tokens.css 的 [data-theme="dark"] 块内（--fw-body 350 + font-weight 350），页面本身不声明字号字重。 -->
<!-- ui-spec:allow R8-tabular-nums 理由：动态数字统一由 tokens.css 的 .num 与 console.css 的 input[type="number"] 提供 tabular-nums，不在每个节点上重复。 -->
<link rel="stylesheet" href="/static/tokens.css">
<link rel="stylesheet" href="/static/liquid.css">
<link rel="stylesheet" href="/static/rail.css">
<link rel="stylesheet" href="/static/console.css">
{THEME_BOOT}
</head>
<body data-page="{esc(active)}">
<div class="backdrop" aria-hidden="true"><i class="blob blob--a"></i><i class="blob blob--b"></i></div>{inner}
<script src="/static/liquid.js" defer></script>
<script src="/static/rail.js" defer></script>
<script src="/static/console.js" defer></script>
</body></html>"""


async def _session_tg_id(request: web.Request) -> int | None:
    cookie = request.cookies.get(COOKIE_NAME)
    if not cookie:
        return None
    return admin_auth.verify_session(cookie)


async def _require_admin(request: web.Request) -> int:
    tg_id = await _session_tg_id(request)
    if tg_id != runtime.admin_tg_id():
        raise web.HTTPFound("/admin/login")
    # 你用什么地址打开面板，就把那个地址记下来当「对外地址」
    runtime.note_request_host(
        request.headers.get("Host", ""),
        "https" if _is_https(request) else "http",
    )
    return tg_id


def _actor(tg_id: int) -> str:
    return f"tg{tg_id}"


def _is_https(request: web.Request) -> bool:
    """反代后面看 X-Forwarded-Proto，直连看 request.scheme。"""
    proto = (request.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip().lower()
    if proto:
        return proto == "https"
    return request.scheme == "https"


def _client_ip(request: web.Request) -> str:
    """限流用的来源 IP。

    默认只信 TCP 对端地址，避免有人拿 X-Forwarded-For 换 IP 绕过锁定；
    只有对端是本机（nginx / caddy 反代）时才取 XFF 的第一跳。
    """
    remote = (request.remote or "")[:64]
    if remote in ("127.0.0.1", "::1", "localhost"):
        xff = request.headers.get("X-Forwarded-For", "")
        first = xff.split(",")[0].strip()
        if first:
            return first[:64]
    return remote


def _paid_count() -> int:
    return db.status_counts().get("paid", 0)


# ---------------- 登录 ----------------

async def login_page(request: web.Request) -> web.Response:
    token = request.query.get("token", "")
    tg_id = admin_auth.verify_link_token(token) if token else None
    if tg_id is None or tg_id != runtime.admin_tg_id():
        body = (
            page_head("链接无效")
            + '<p class="page-meta">这条链接已经失效了 —— 可能过期了，'
            '也可能你在 Telegram 里又发了一次 <code>/admin</code>（新链接会让旧链接立刻作废）。<br>'
            '回 Telegram 重新发送 <code>/admin</code> 拿新的。</p>'
        )
        return web.Response(text=shell("", "管理后台", body, plain=True), content_type="text/html", status=400)
    body = f"""
    <div class="login-wrap">
      <div>
        <h1 class="login-title">管理后台登录</h1>
        <p class="login-sub">Telegram 管理员身份已验证，请输入访问密码</p>
      </div>
      <form class="login-form" method="post" action="/admin/login">
        <input type="hidden" name="token" value="{esc(token)}">
        {field("访问密码", '<input class="input" name="password" type="password" autofocus autocomplete="current-password" required>')}
        {btn("登录", kind="primary")}
      </form>
    </div>"""
    return web.Response(text=shell("", "登录", body, plain=True), content_type="text/html")


async def login_submit(request: web.Request) -> web.Response:
    data = await request.post()
    token = data.get("token", "")
    password = data.get("password", "")
    ip = _client_ip(request)

    wait = admin_auth.login_lock_remaining(ip)
    if wait:
        body = (
            page_head("尝试次数过多")
            + f'<p class="page-meta">密码连续输错 {admin_auth.LOGIN_MAX_FAILS} 次，已锁定本例 IP。'
            f"请 {max(1, wait // 60)} 分钟后再试，或换个网络。</p>"
        )
        return web.Response(
            text=shell("", "管理后台", body, plain=True),
            content_type="text/html",
            status=429,
            headers={"Retry-After": str(wait)},
        )

    tg_id = admin_auth.verify_link_token(token) if token else None
    if tg_id is None or tg_id != runtime.admin_tg_id():
        raise web.HTTPFound("/admin/login")
    if not admin_auth.verify_password(password):
        left = admin_auth.note_login_failure(ip)
        if left == 0:
            db.log_action(
                "admin.login_lock", ip, f"密码错误 {admin_auth.LOGIN_MAX_FAILS} 次，锁定", "guest"
            )
            body = (
                page_head("尝试次数过多")
                + f'<p class="page-meta">密码连续输错 {admin_auth.LOGIN_MAX_FAILS} 次，'
                f"本 IP 已锁定 {admin_auth.LOGIN_LOCK_S // 60} 分钟。</p>"
            )
            return web.Response(
                text=shell("", "管理后台", body, plain=True),
                content_type="text/html",
                status=429,
                headers={"Retry-After": str(admin_auth.LOGIN_LOCK_S)},
            )
        db.log_action("admin.login_fail", ip, f"密码错误（第 {left} 次）", "guest")
        body = (
            page_head("密码错误")
            + f'<p class="page-meta">还可以试 {admin_auth.LOGIN_MAX_FAILS - left} 次。'
            f'<a href="javascript:history.back()">返回重试</a></p>'
        )
        return web.Response(text=shell("", "管理后台", body, plain=True), content_type="text/html", status=401)
    admin_auth.clear_login_failures(ip)
    resp = web.HTTPFound("/admin")
    resp.set_cookie(
        COOKIE_NAME,
        admin_auth.make_session(tg_id),
        max_age=ADMIN_TOKEN_TTL_HOURS * 3600,
        httponly=True,
        samesite="Lax",
        # 走 HTTPS 时才加 Secure：本地 http 调试也能用，线上不会被明文带回
        secure=_is_https(request),
    )
    return resp


async def logout(request: web.Request) -> web.Response:
    resp = web.HTTPFound("/admin/login")
    resp.del_cookie(COOKIE_NAME)
    return resp


# ---------------- 概览 ----------------

def _trend_svg(data) -> str:
    values = [d["orders"] for d in data]
    mx = max(values) or 1
    w, h = 600, 120
    n = len(values)
    pts = []
    for i, v in enumerate(values):
        x = 8 + i * (w - 16) / max(1, n - 1)
        y = h - 10 - (v / mx) * (h - 30)
        pts.append(f"{x:.1f},{y:.1f}")
    path = "M " + " L ".join(pts)
    return (
        f'<div class="trendwrap"><svg viewBox="0 0 {w} {h}" class="trend" preserveAspectRatio="none" '
        f'role="img" aria-label="近 {n} 天订单趋势"><path d="{path}" fill="none" stroke="var(--accent)" '
        f'stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/></svg></div>'
    )


async def overview(request: web.Request) -> web.Response:
    await _require_admin(request)
    s = db.count_stats()
    t = db.today_stats()
    trend = db.daily_stats(14)
    counts = db.status_counts()
    paid_orders = db.list_orders_by_status("paid", 8)
    low = db.low_stock_products(runtime.low_stock_threshold() or 5, 6)
    orders = db.list_orders_all(8)
    cfg = runtime.pay_config()

    state = "网关已启用" if cfg["enabled"] else "测试模式"
    if runtime.shop_closed():
        state += " · 休业中"

    todo_rows = "".join(
        f"""<tr>
        <td data-label="订单号"><span class="cell-title num">{esc(o['order_no'])}</span></td>
        <td data-label="商品">{esc(o['product_name'])} × {o['qty']}</td>
        <td data-label="金额" class="col-num">{money(o['amount'], o['currency'])}</td>
        <td data-label="下单">{_ts(o['created_at'])}</td>
        <td data-label="操作" class="col-actions"><span class="rowacts">
          <a class="rowbtn" href="/admin/orders/{o['id']}#deliver">去发货</a></span></td>
        </tr>"""
        for o in paid_orders
    )
    low_cards = "".join(
        f'<div class="card"><div class="card__k">库存 {p["stock"]}</div><div class="card__v">{esc(p["name"])}</div></div>'
        for p in low
    )
    rows = "".join(
        f"""<tr>
        <td data-label="订单号"><span class="cell-title num">{esc(o['order_no'])}</span></td>
        <td data-label="商品">{esc(o['product_name'])} <span class="cell-sub">×{o['qty']}</span></td>
        <td data-label="金额" class="col-num">{money(o['amount'], o['currency'])}</td>
        <td data-label="状态">{status_tag(o['status'])}</td>
        <td data-label="操作" class="col-actions"><span class="rowacts">
          <a class="rowbtn" href="/admin/orders/{o['id']}">查看</a></span></td>
        </tr>"""
        for o in orders
    )
    body = f"""
    <div class="page">
      {page_head(
        "概览",
        f"{state} · 更新于 " + fmt_time(int(time.time() * 1000)),
        btn("支付配置", "/admin/pay", "ghost") + btn("订单", "/admin/orders", "ghost"),
      )}
      <div class="kpis">
        <div class="metric"><div class="metric__v">{s['users']}</div><div class="metric__k">用户</div></div>
        <div class="metric"><div class="metric__v">{s['products']}</div><div class="metric__k">上架商品</div></div>
        <div class="metric"><div class="metric__v">{s['orders']}</div><div class="metric__k">总订单</div></div>
        <div class="metric"><div class="metric__v">{money(s['revenue'], 'USD')}</div><div class="metric__k">总收入</div></div>
        <div class="metric"><div class="metric__v">{t['orders']}</div><div class="metric__k">今日订单</div></div>
        <div class="metric"><div class="metric__v">{money(t['revenue'], 'USD')}</div><div class="metric__k">今日收入</div></div>
        <div class="metric metric--accent"><div class="metric__v">{counts.get('paid', 0)}</div><div class="metric__k">待发货</div></div>
      </div>

      {section(f'待发货 {len(paid_orders)} 单')}
      <div class="table-wrap">
        <table class="table"><thead><tr><th>订单号</th><th>商品</th><th class="col-num">金额</th><th>下单</th><th class="col-actions">操作</th></tr></thead>
        <tbody>{todo_rows or f'<tr><td colspan="5">{empty("没有待发货订单")}</td></tr>'}</tbody></table>
      </div>

      {section('库存预警（≤5）') if low_cards else ''}
      {f'<div class="cards">{low_cards}</div>' if low_cards else ''}

      {section('近 14 天订单趋势')}
      {_trend_svg(trend)}

      {section('最近订单')}
      <div class="table-wrap">
        <table class="table"><thead><tr><th>订单号</th><th>商品</th><th class="col-num">金额</th><th>状态</th><th class="col-actions">操作</th></tr></thead>
        <tbody>{rows or f'<tr><td colspan="5">{empty("暂无订单")}</td></tr>'}</tbody></table>
      </div>
    </div>"""
    return web.Response(
        text=shell("overview", "概览", body, _toast(request), _paid_count()),
        content_type="text/html",
    )


# ---------------- 商品 ----------------

async def products_page(request: web.Request) -> web.Response:
    await _require_admin(request)
    all_products = db.list_all_products()
    cats_list = db.list_categories()
    cats = {c["id"]: c["name"] for c in cats_list}

    # 筛选（进 URL，可分享/刷新不丢）
    q = (request.query.get("q") or "").strip()
    cat_raw = (request.query.get("cat") or "").strip()
    state = (request.query.get("state") or "").strip()
    hl = (request.query.get("hl") or "").strip()

    filtered = all_products
    if q:
        needle = q.lower()
        filtered = [
            p for p in filtered
            if needle in (p["name"] or "").lower()
            or needle in (p["description"] or "").lower()
            or needle in (p["spec_name"] or "").lower()
        ]
    if cat_raw.isdigit():
        filtered = [p for p in filtered if p["category_id"] == int(cat_raw)]
    if state == "on":
        filtered = [p for p in filtered if p["active"]]
    elif state == "off":
        filtered = [p for p in filtered if not p["active"]]
    products = filtered

    def row(p) -> str:
        auto = p["delivery_mode"] == db.DELIVERY_AUTO
        avail = db.available_of(p)
        counts = db.inventory_counts(p["id"]) if auto else None
        is_spec = bool(p["parent_id"])
        mode_tag = (
            '<span class="tag tag--on"><i class="tag__dot"></i>自动</span>'
            if auto
            else '<span class="tag"><i class="tag__dot"></i>人工</span>'
        )
        if auto:
            stock_cell = (
                f'<span class="num">{avail}</span>'
                f'<div class="cell-sub num">池 {counts["available"]}·预 {counts["reserved"]}·售 {counts["sold"]}</div>'
            )
            stock_action = f'<a class="rowbtn" href="/admin/products/{p["id"]}/pool">卡密池</a>'
        else:
            stock_cell = f'<span class="num">{avail}</span>'
            stock_action = (
                f'<form class="inline" method="post" action="/admin/products/{p["id"]}/stock"'
                f' style="display:flex;gap:4px;align-items:center">'
                f'<input class="input input--sm" name="delta" type="number" value="10" aria-label="库存增减">'
                f'<button class="rowbtn" type="submit">补货</button></form>'
            )
        spec_badge = (
            f'<span class="tag"><i class="tag__dot"></i>{esc(p["spec_name"] or "规格")}</span>'
            if is_spec
            else ""
        )
        indent = " style=\"padding-left:26px\"" if is_spec else ""
        sort_actions = (
            f'<form class="inline" method="post" action="/admin/products/{p["id"]}/move">'
            f'<input type="hidden" name="dir" value="up"><button class="rowbtn" type="submit" title="上移">↑</button></form>'
            f'<form class="inline" method="post" action="/admin/products/{p["id"]}/move">'
            f'<input type="hidden" name="dir" value="down"><button class="rowbtn" type="submit" title="下移">↓</button></form>'
        )
        return f"""<tr id="p{p['id']}" data-id="{p['id']}">
        <td data-label="ID" class="col-num">{p['id']}</td>
        <td data-label="名称"{indent}>
          <div class="cell-title">{'↳ ' if is_spec else ''}{esc(p['name'])} {spec_badge}</div>
          <div class="cell-sub">{esc(cats.get(p['category_id'], '—'))}</div>
        </td>
        <td data-label="发货">{mode_tag}</td>
        <td data-label="价格" class="col-num">{money(p['price'], p['currency'])}</td>
        <td data-label="库存" class="col-num">{stock_cell}</td>
        <td data-label="状态">{'<span class="tag tag--ok"><i class="tag__dot"></i>上架</span>' if p['active'] else '<span class="tag tag--muted"><i class="tag__dot"></i>下架</span>'}</td>
        <td data-label="操作" class="col-actions"><span class="rowacts">
          {sort_actions}
          <a class="rowbtn" href="/admin/products/{p['id']}/edit">编辑</a>
          {stock_action}
          <form class="inline" method="post" action="/admin/products/{p['id']}/toggle">
            <button class="rowbtn" type="submit">{'下架' if p['active'] else '上架'}</button>
          </form>
          <form class="inline" method="post" action="/admin/products/{p['id']}/delete"
                onsubmit="return confirm('确定删除该商品？')">
            <button class="rowbtn rowbtn--danger" type="submit">删除</button>
          </form>
        </span></td>
        </tr>"""

    rows = "".join(row(p) for p in products)
    auto_count = sum(1 for p in products if p["delivery_mode"] == db.DELIVERY_AUTO)
    total = len(all_products)
    narrowing = bool(q or cat_raw.isdigit() or state)

    cat_opts = '<option value="">全部分类</option>' + "".join(
        f'<option value="{c["id"]}"{" selected" if cat_raw == str(c["id"]) else ""}>{esc(c["name"])}</option>'
        for c in cats_list
    )
    state_opts = "".join(
        f'<option value="{val}"{" selected" if state == val else ""}>{label}</option>'
        for val, label in (("", "全部状态"), ("on", "在架"), ("off", "已下架"))
    )

    # 空态分两种：真没有 vs 筛没了（后者给清除筛选）
    if products:
        body_rows = rows
    elif narrowing:
        body_rows = (
            f'<tr><td colspan="7"><div class="empty">'
            f'<span class="empty__ico">{icon("search", "ico", 20)}</span>'
            f'<span>没有匹配的商品</span>'
            f'<a class="rowbtn" href="/admin/products">清除筛选</a>'
            f'</div></td></tr>'
        )
    else:
        body_rows = (
            f'<tr><td colspan="7"><div class="empty">'
            f'<span class="empty__ico">{icon("box", "ico", 20)}</span>'
            f'<span>还没有商品</span>'
            f'<a class="rowbtn" href="/admin/products/new">建第一个</a>'
            f'</div></td></tr>'
        )

    meta = (
        f"共 {total} 个商品 · 自动发货 {auto_count} 个 · 人工发货 {len(products) - auto_count} 个"
        if not narrowing
        else f"筛出 {len(products)} / {total} 个"
    )
    body = f"""
    <div class="page">
      {page_head(
          "商品",
          meta,
          btn("新增商品", "/admin/products/new", "primary")
          + btn("优惠券", "/admin/coupons", "ghost") + btn("分类", "/admin/categories", "ghost"),
      )}
      <form class="row" method="get" action="/admin/products">
        <div class="grow">{field("搜索", f'<input class="input" name="q" value="{esc(q)}" placeholder="商品名 / 规格 / 描述">')}</div>
        <div class="w-sm">{field("分类", f'<select class="select" name="cat">{cat_opts}</select>')}</div>
        <div class="w-sm">{field("状态", f'<select class="select" name="state">{state_opts}</select>')}</div>
        {btn("筛选")}
        {btn("重置", "/admin/products", "ghost")}
      </form>
      <div class="table-wrap">
        <table class="table"><thead><tr><th class="col-num">ID</th><th>名称</th><th>发货</th><th class="col-num">价格</th><th class="col-num">库存</th><th>状态</th><th class="col-actions">操作</th></tr></thead>
        <tbody>{body_rows}</tbody></table>
      </div>
    </div>"""
    return web.Response(
        text=shell("products", "商品", body, _toast(request), _paid_count(), flash=hl),
        content_type="text/html",
    )


def _product_form(p, cats, action: str, title: str,
                  prefill_parent: int | None = None,
                  prefill_category: int | None = None) -> str:
    flow = "" if p is None or p["flow_gb"] is None else p["flow_gb"]
    template = esc(p["delivery_template"]) if p and p["delivery_template"] else ""
    sel_cat = p["category_id"] if p else prefill_category
    cat_opts = "".join(
        f'<option value="{c["id"]}"{" selected" if sel_cat == c["id"] else ""}>{esc(c["name"])}</option>'
        for c in cats
    )
    name = esc(p["name"]) if p else ""
    desc = esc(p["description"]) if p else ""
    days = p["days"] if p else 30
    price = f"{p['price']:.2f}" if p else "1.00"
    stock = p["stock"] if p else 100
    active = p is None or bool(p["active"])
    auto = bool(p and p["delivery_mode"] == db.DELIVERY_AUTO)
    auto_off = bool(p and p["auto_off_soldout"])
    image_url = (p["image_url"] if p else "") or ""
    full_desc = esc(p["full_description"]) if p and p["full_description"] else ""
    preview = (
        f'<div class="row"><img class="thumb" src="{esc(image_url)}" alt="封面图预览">'
        f'<span class="field__hint">当前封面图。要换就填新链接或重新上传；想撤掉就清空链接并直接保存。</span></div>'
        if image_url
        else ""
    )
    # ---- 规格（子商品）与排序 ----
    all_products = db.list_all_products()
    parents = [x for x in all_products if not x["parent_id"] and (p is None or x["id"] != p["id"])]
    cur_parent = p["parent_id"] if p else prefill_parent
    parent_opts = '<option value="">— 无（这是一个主商品）—</option>' + "".join(
        f'<option value="{x["id"]}"{" selected" if cur_parent == x["id"] else ""}>'
        f'{esc(x["name"])}（#{x["id"]}）</option>'
        for x in parents
    )
    spec_name = esc(p["spec_name"]) if p and p["spec_name"] else ""
    sort_val = p["sort"] if p else 0
    images_val = "\n".join(db.product_images(p)) if p else ""
    children = db.list_specs(p["id"], include_inactive=True) if p else []
    children_rows = "".join(
        f'<div class="row"><span class="cell-sub">↳ #{c["id"]} {esc(c["spec_name"] or c["name"])}'
        f' · {money(c["price"], c["currency"])} · {db.available_of(c)} 张</span>'
        f'{btn("编辑", f"/admin/products/{c["id"]}/edit", "ghost")}</div>'
        for c in children
    )
    spec_block = ""
    if p:
        add_spec_link = (
            f'<a class="btn btn--ghost btn--sm" href="/admin/products/new?parent={p["id"]}'
            f'&category={p["category_id"]}">＋ 加一个规格</a>'
        )
        hint = "规格就是「子商品」：库存、卡密池、价格各自独立；建好后 bot 里会先让买家选规格。"
        spec_block = (
            f'<div class="row">{add_spec_link}'
            f'<span class="field__hint">{hint}</span></div>'
            + children_rows
        )
    mode_opts = (
        f'<option value="manual"{" selected" if not auto else ""}>人工发货（付款后我来发）</option>'
        f'<option value="auto"{" selected" if auto else ""}>自动发货（从卡密池取）</option>'
    )
    pool_link = (
        f'<div class="row">{btn("管理卡密池", f"/admin/products/{p["id"]}/pool", "ghost")}'
        f'<span class="field__hint">自动发货的库存来自卡密池；这里的「库存」只是缓存，导入卡密后自动同步。</span></div>'
        if p and auto
        else ""
    )
    body = f"""
    <div class="page">
      {page_head(title, "商品信息、发货方式与发货模板", btn("返回列表", "/admin/products", "ghost"))}
      <form class="form" method="post" action="{action}" enctype="multipart/form-data">
        {field("名称", f'<input class="input" name="name" value="{name}" required>')}
        {field("描述", f'<input class="input" name="description" value="{desc}">')}
        <div class="grid2">
          {field("封面图链接（可空）", f'<input class="input" name="image_url" value="{esc(image_url)}" placeholder="https://… 或留空只上传文件">')}
          {field("或上传图片（jpg / png / webp，≤5MB）", '<input class="input" name="image_file" type="file" accept="image/jpeg,image/png,image/webp">')}
        </div>
        {preview}
        {field(
            "商品长介绍（bot 里「📄 商品详情」按钮展开）",
            f'<textarea class="textarea" name="full_description" placeholder="适用国家 / 覆盖地区、网速、是否支持热点、激活步骤、注意事项…">{full_desc}</textarea>',
            "短描述在列表和卡片上显示，这段只在用户点「详情」时展开，可以写长一点。",
        )}
        <div class="grid2">
          {field("规格名（子商品才填，如「7 天」）", f'<input class="input" name="spec_name" value="{spec_name}" placeholder="留空＝不是规格">')}
          {field("所属主商品（规格挂在哪）", f'<select class="select" name="parent_id">{parent_opts}</select>', "选了主商品，这个商品就变成它的一个规格。")}
          {field("排序（小的在前）", f'<input class="input" name="sort" type="number" value="{sort_val}">', "也可以用列表页的 ↑↓ 调。")}
        </div>
        {field(
            "图集（一行一个链接，第一张当封面）",
            f'<textarea class="textarea textarea--mono" name="images" placeholder="/uploads/xxx.png&#10;https://cdn.example.com/b.jpg">{esc(images_val)}</textarea>'
            '<input class="input" style="margin-top:6px" name="image_files" type="file" multiple'
            ' accept="image/jpeg,image/png,image/webp" aria-label="批量上传图片">',
            "最多 12 张；也可以多选文件一次上传。bot 里第一张做卡片，其余进「🖼 更多图片」。",
        )}
        {spec_block}
        <div class="grid2">
        {field(
            "分类",
            (
                f'<select class="select" name="category_id">{cat_opts}</select>'
                if cat_opts
                else '<input class="input" name="new_category" placeholder="还没有分类，先起个名字（例如 🇯🇵 日本）">'
            ),
            "" if cat_opts else "第一次用会顺手把这个分类建好，之后就在分类列表里。",
        )}
          {field("流量 GB（留空＝无限）", f'<input class="input" name="flow_gb" type="number" step="0.1" value="{flow}">')}
          {field("有效期（天）", f'<input class="input" name="days" type="number" value="{days}" required>')}
          {field("价格（USD）", f'<input class="input" name="price" type="number" step="0.01" value="{price}" required>')}
          {field("库存（人工发货用）", f'<input class="input" name="stock" type="number" value="{stock}">')}
          {field("上架", switch_field("启用", "active", active))}
          {field("售罄处理", switch_field("售罄自动下架，补货自动上架", "auto_off_soldout", auto_off))}
        </div>
        {field(
            "发货方式",
            f'<select class="select" name="delivery_mode">{mode_opts}</select>',
            "人工发货：付款后由你在订单详情里发货；自动发货：付款后立刻从卡密池取一条发给买家；卡密池空了会自动转人工并提醒你。",
        )}
        {pool_link}
        {field(
            "发货模板（人工发货用）",
            f'<textarea class="textarea textarea--mono" name="delivery_template" placeholder="eSIM 激活码：{{CODE}}&#10;激活链接：https://example.com/esim?s=xxx&#10;有效期 7 天，落地后自动激活。">{template}</textarea>',
            "手动发货页会自动带出这段内容，留空也行。",
        )}
        <div class="row">
          {btn("保存", kind="primary")}
          {btn("取消", "/admin/products", "ghost")}
        </div>
      </form>
    </div>"""
    return body


async def product_new_page(request: web.Request) -> web.Response:
    await _require_admin(request)
    cats = db.list_categories()
    try:
        parent = int(request.query.get("parent") or 0) or None
    except ValueError:
        parent = None
    try:
        category = int(request.query.get("category") or 0) or None
    except ValueError:
        category = None
    body = _product_form(
        None, cats, "/admin/products/new", "新增商品",
        prefill_parent=parent, prefill_category=category,
    )
    return web.Response(
        text=shell("products", "新增商品", body, _toast(request), _paid_count()),
        content_type="text/html",
    )


def _image_from_form(d) -> tuple[str, str]:
    """从表单里取商品图片：优先用上传的文件，否则用链接。返回 (url, 错误)。"""
    up = d.get("image_file")
    if up is not None and getattr(up, "file", None) is not None and getattr(up, "filename", ""):
        try:
            return media.save_upload(up.filename, up.file.read()), ""
        except ValueError as exc:
            return "", str(exc)
    return (d.get("image_url") or "").strip(), ""


def _images_from_form(d, cover: str = "") -> list[str]:
    """图集：textarea 里一行一个链接 + 一次多选上传的文件，去重后最多 12 张。"""
    urls: list[str] = []
    raw = str(d.get("images") or "")
    for line in raw.splitlines():
        u = line.strip()
        if u and u not in urls:
            urls.append(u)
    files = d.getall("image_files", []) if hasattr(d, "getall") else []
    for f in files:
        if f is None or not getattr(f, "filename", ""):
            continue
        try:
            saved = media.save_upload(f.filename, f.file.read())
        except ValueError:
            continue
        if saved not in urls:
            urls.append(saved)
    if not urls and cover:
        urls.append(cover)
    elif cover and cover not in urls:
        urls.insert(0, cover)
    return urls[:12]


async def product_new_submit(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    d = await request.post()
    image_url, img_err = _image_from_form(d)
    if img_err:
        _found("/admin/products/new", f"图片上传失败：{img_err}", "bad")
    images = _images_from_form(d, image_url)
    try:
        parent_raw = str(d.get("parent_id") or "").strip()
        parent_id = int(parent_raw) if parent_raw.isdigit() else None
        spec_name = (d.get("spec_name") or "").strip()[:40]
        sort = int(d.get("sort") or 0)
        flow = float(d["flow_gb"]) if d.get("flow_gb") else None
        mode = db.DELIVERY_AUTO if d.get("delivery_mode") == db.DELIVERY_AUTO else db.DELIVERY_MANUAL
        # 一个分类都没有时，表单里给的是「新分类名」，直接建好再用
        cat_raw = str(d.get("category_id") or "").strip()
        if cat_raw.isdigit():
            category_id = int(cat_raw)
        else:
            new_name = (d.get("new_category") or "").strip()
            if not new_name:
                _found("/admin/products/new", "先填个分类名（或去「分类」页建一个）", "bad")
            category_id = db.create_category(new_name, 10)
        pid = db.create_product(
            category_id, d["name"], d.get("description", ""),
            flow, int(d["days"]), round(float(d["price"]), 2),
            max(0, int(d.get("stock") or 0)), 1 if d.get("active") else 0,
            delivery_mode=mode, image_url=image_url,
            full_description=d.get("full_description", ""),
            parent_id=parent_id, spec_name=spec_name, sort=sort,
        )
        db.set_product_images(pid, images)
        db.update_product(pid, delivery_template=d.get("delivery_template", ""),
                          auto_off_soldout=1 if d.get("auto_off_soldout") else 0)
        db.log_action("product.create", f"P{pid}", d.get("name", ""), _actor(tg))
    except (KeyError, ValueError, TypeError):
        _found("/admin/products", "新增失败：请检查价格 / 库存 / 分类", "bad")
    if mode == db.DELIVERY_AUTO:
        _found(f"/admin/products/{pid}/pool", "商品已创建，接着把卡密导入卡密池")
    _found(f"/admin/products?hl={pid}", "商品已创建")


async def product_edit_page(request: web.Request) -> web.Response:
    await _require_admin(request)
    p = db.get_product(int(request.match_info["pid"]))
    if not p:
        raise web.HTTPFound("/admin/products")
    cats = db.list_categories()
    body = _product_form(p, cats, f"/admin/products/{p['id']}/edit", "编辑商品")
    return web.Response(
        text=shell("products", "编辑商品", body, _toast(request), _paid_count()),
        content_type="text/html",
    )


async def product_edit_submit(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    pid = int(request.match_info["pid"])
    d = await request.post()
    image_url, img_err = _image_from_form(d)
    if img_err:
        _found(f"/admin/products/{pid}/edit", f"图片上传失败：{img_err}", "bad")
    try:
        flow = float(d["flow_gb"]) if d.get("flow_gb") else None
        mode = db.DELIVERY_AUTO if d.get("delivery_mode") == db.DELIVERY_AUTO else db.DELIVERY_MANUAL
        db.update_product(
            pid,
            name=d.get("name"), description=d.get("description", ""),
            category_id=int(d["category_id"]), flow_gb=flow,
            days=int(d["days"]), price=round(float(d["price"]), 2),
            stock=max(0, int(d.get("stock") or 0)),
            active=1 if d.get("active") else 0,
            delivery_template=d.get("delivery_template", ""),
            delivery_mode=mode,
            auto_off_soldout=1 if d.get("auto_off_soldout") else 0,
            image_url=image_url,
            full_description=d.get("full_description", ""),
            spec_name=(d.get("spec_name") or "").strip()[:40],
            sort=int(d.get("sort") or 0),
            parent_id=(int(str(d.get("parent_id")).strip())
                       if str(d.get("parent_id") or "").strip().isdigit() else None),
        )
        db.set_product_images(pid, _images_from_form(d, image_url))
        db.sync_product_stock(pid)
        db.log_action("product.edit", f"P{pid}", f"{d.get('name', '')} · {mode}", _actor(tg))
    except (KeyError, ValueError, TypeError):
        _found("/admin/products", "保存失败：请检查价格 / 库存 / 分类", "bad")
    _found(f"/admin/products?hl={pid}", "商品已保存")


async def product_move(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    pid = int(request.match_info["pid"])
    d = await request.post()
    direction = "up" if d.get("dir") == "up" else "down"
    if db.move_product(pid, direction):
        db.log_action("product.move", f"P{pid}", "上移" if direction == "up" else "下移", _actor(tg))
    _found("/admin/products", "已调整顺序" if direction else "没有可换的位置")


async def product_toggle(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    pid = int(request.match_info["pid"])
    p = db.get_product(pid)
    if p:
        db.update_product(pid, active=0 if p["active"] else 1)
        db.log_action("product.toggle", f"P{pid}", "下架" if p["active"] else "上架", _actor(tg))
    raise web.HTTPFound("/admin/products")


async def product_delete(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    pid = int(request.match_info["pid"])
    row = db.get_product(pid)
    name = row["name"] if row else f"P{pid}"
    deleted = db.delete_product(pid)
    db.log_action("product.delete", f"P{pid}", name, _actor(tg))
    if deleted:
        _found("/admin/products", f"商品「{name}」已删除")
    _found("/admin/products", f"「{name}」有历史订单，不能真删（要留作对账），已改为下架", "bad")


async def product_stock(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    pid = int(request.match_info["pid"])
    d = await request.post()
    try:
        delta = int(d.get("delta") or 0)
    except ValueError:
        delta = 0
    stock = db.stock_adjust(pid, delta, _actor(tg))
    if stock < 0:
        _found(f"/admin/products/{pid}/pool", "自动发货商品的库存来自卡密池，请到卡密池导入", "bad")
    restock = db.after_restock(pid, _actor(tg))
    for tg_id in restock["watch"]:
        await notify.send(
            tg_id,
            f"🔔 你等的补货到了：<b>{esc(db.get_product(pid)['name'])}</b> 已重新上架。",
        )
    msg = f"可售库存已更新为 {stock}"
    if restock["watch"]:
        msg += f"，已通知 {len(restock['watch'])} 位订阅者"
    if restock["relisted"]:
        msg += "，已自动重新上架"
    _found("/admin/products", msg)


# ---------------- 卡密池（自动发货） ----------------

async def product_pool_page(request: web.Request) -> web.Response:
    await _require_admin(request)
    pid = int(request.match_info["pid"])
    p = db.get_product(pid)
    if not p:
        raise web.HTTPFound("/admin/products")
    counts = db.inventory_counts(pid)
    items = db.inventory_list(pid, "", 80)

    def row_of(it) -> str:
        tone = {"available": "", "reserved": "tag--warn", "sold": "tag--ok", "void": "tag--muted"}.get(it["status"], "")
        label = {"available": "可用", "reserved": "已预留", "sold": "已售", "void": "作废"}.get(it["status"], it["status"])
        act = (
            f'<form class="inline" method="post" action="/admin/products/{pid}/pool/{it["id"]}/delete">'
            f'<button class="rowbtn rowbtn--danger" type="submit">删除</button></form>'
            if it["status"] == "available"
            else ""
        )
        return f"""<tr>
        <td data-label="#" class="col-num">{it['id']}</td>
        <td data-label="内容"><code class="num" style="font-size:13px">{esc(it['payload'][:80])}</code></td>
        <td data-label="状态"><span class="tag {tone}"><i class="tag__dot"></i>{label}</span></td>
        <td data-label="订单">{('#' + str(it['order_id'])) if it['order_id'] else '—'}</td>
        <td data-label="操作" class="col-actions"><span class="rowacts">{act}</span></td>
        </tr>"""

    rows = "".join(row_of(it) for it in items)
    auto = p["delivery_mode"] == db.DELIVERY_AUTO
    body = f"""
    <div class="page">
      {page_head(
          f"卡密池 · {esc(p['name'])}",
          f"可用 {counts['available']} · 已预留 {counts['reserved']} · 已售 {counts['sold']} · 作废 {counts['void']}",
          btn("返回商品", "/admin/products", "ghost") + btn("编辑商品", f"/admin/products/{pid}/edit", "ghost"),
      )}
      {'' if auto else '<div class="notice"><i class="notice__dot"></i><span>这个商品当前是「人工发货」，卡密池不会被自动取用；要自动发货请在编辑页把发货方式改成自动。</span></div>'}
      <form class="form" method="post" action="/admin/products/{pid}/pool/import">
        {field(
            "导入卡密（一行一条，重复的自动跳过）",
            '<textarea class="textarea textarea--mono" name="items" rows="8" placeholder="LPA:1$rsp.example.com$ABC-123&#10;LPA:1$rsp.example.com$DEF-456"></textarea>',
        )}
        <div class="row">
          {btn("导入", kind="primary")}
          <span class="field__hint">导入后立刻计入可售库存；买家下单时会先预留，付款后才算已售，过期会自动释放。</span>
        </div>
      </form>
      <div class="row">
        <form class="inline" method="post" action="/admin/products/{pid}/pool/void"
              onsubmit="return confirm('作废所有未售出的卡密？已预留/已售的不受影响。')">
          <button class="btn btn--danger" type="submit">清空未售出</button>
        </form>
      </div>
      {section('卡密列表（最近 80 条）')}
      <div class="table-wrap">
        <table class="table"><thead><tr><th class="col-num">#</th><th>内容</th><th>状态</th><th>订单</th><th class="col-actions">操作</th></tr></thead>
        <tbody>{rows or f'<tr><td colspan="5">{empty("卡密池还是空的，先导入一些")}</td></tr>'}</tbody></table>
      </div>
    </div>"""
    return web.Response(
        text=shell("products", "卡密池", body, _toast(request), _paid_count()),
        content_type="text/html",
    )


async def product_pool_import(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    pid = int(request.match_info["pid"])
    d = await request.post()
    raw = (d.get("items") or "").replace("\r\n", "\n").replace("\r", "\n")
    added = db.inventory_import(pid, raw.split("\n"), _actor(tg))
    if not added:
        _found(f"/admin/products/{pid}/pool", "没有导入新条目（空行或重复）", "bad")
    restock = db.after_restock(pid, _actor(tg))
    for tg_id in restock["watch"]:
        await notify.send(
            tg_id,
            f"🔔 你等的补货到了：<b>{esc(db.get_product(pid)['name'])}</b> 已重新上架，手快有手慢无。",
        )
    extra = f"，已通知 {len(restock['watch'])} 位订阅者" if restock["watch"] else ""
    if restock["relisted"]:
        extra += "，已自动重新上架"
    _found(f"/admin/products/{pid}/pool", f"已导入 {added} 条卡密{extra}")


async def product_pool_void(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    pid = int(request.match_info["pid"])
    n = db.inventory_void_available(pid, _actor(tg))
    _found(f"/admin/products/{pid}/pool", f"已作废 {n} 条未售出卡密")


async def product_pool_delete(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    pid = int(request.match_info["pid"])
    iid = int(request.match_info["iid"])
    ok = db.inventory_delete_item(iid, _actor(tg))
    _found(f"/admin/products/{pid}/pool", "已删除" if ok else "只有未售出的卡密能删", "ok" if ok else "bad")


# ---------------- 分类 ----------------

async def categories_page(request: web.Request) -> web.Response:
    await _require_admin(request)
    cats = db.list_categories()
    rows = "".join(
        f"""<tr>
        <td data-label="ID" class="col-num">{c['id']}</td>
        <td data-label="名称"><input class="input input--cell" form="cat-{c['id']}"
            name="name" value="{esc(c['name'])}" aria-label="分类名称"></td>
        <td data-label="排序" class="col-num"><input class="input input--sm" form="cat-{c['id']}"
            name="sort" type="number" value="{c['sort']}" aria-label="排序值"></td>
        <td data-label="操作" class="col-actions"><span class="rowacts">
          <form class="inline" id="cat-{c['id']}" method="post" action="/admin/categories/{c['id']}/edit">
            <button class="rowbtn" type="submit">保存</button>
          </form>
          <form class="inline" method="post" action="/admin/categories/{c['id']}/delete"
                onsubmit="return confirm('删除该分类？里面的商品会变成无分类')">
            <button class="rowbtn rowbtn--danger" type="submit">删除</button>
          </form></span></td>
        </tr>"""
        for c in cats
    )
    body = f"""
    <div class="page">
      {page_head("分类", "国家 / 地区分类，排序值越小越靠前", btn("返回商品", "/admin/products", "ghost"))}
      <form class="row" method="post" action="/admin/categories/new">
        <div class="grow">{field("分类名称", '<input class="input" name="name" placeholder="例如：🇯🇵 日本" required>')}</div>
        <div class="w-xs">{field("排序", '<input class="input" name="sort" type="number" value="10">')}</div>
        {btn("新增", kind="primary")}
      </form>
      <div class="table-wrap">
        <table class="table"><thead><tr><th class="col-num">ID</th><th>名称</th><th class="col-num">排序</th><th class="col-actions">操作</th></tr></thead>
        <tbody>{rows or f'<tr><td colspan="4">{empty("还没有分类")}</td></tr>'}</tbody></table>
      </div>
    </div>"""
    return web.Response(
        text=shell("categories", "分类", body, _toast(request), _paid_count()),
        content_type="text/html",
    )


async def category_new(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    d = await request.post()
    name = (d.get("name") or "").strip()
    if not name:
        _found("/admin/categories", "分类名不能为空", "bad")
    try:
        sort = int(d.get("sort") or 10)
    except ValueError:
        sort = 10
    cid = db.create_category(name, sort)
    db.log_action("category.new", f"C{cid}", name, _actor(tg))
    _found("/admin/categories", f"已新增分类「{name}」")


async def category_edit(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    cid = int(request.match_info["cid"])
    d = await request.post()
    name = (d.get("name") or "").strip()
    if not name:
        _found("/admin/categories", "分类名不能为空", "bad")
    try:
        sort = int(d.get("sort") or 0)
    except ValueError:
        _found("/admin/categories", "排序要填数字", "bad")
    if not db.update_category(cid, name, sort):
        _found("/admin/categories", "这个分类不存在了（可能已被删除）", "bad")
    db.log_action("category.edit", f"C{cid}", f"{name} · 排序 {sort}", _actor(tg))
    _found("/admin/categories", f"已保存「{name}」")


async def category_delete(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    cid = int(request.match_info["cid"])
    row = db.get_category(cid)
    db.delete_category(cid)
    db.log_action("category.delete", f"C{cid}", (row["name"] if row else ""), _actor(tg))
    _found("/admin/categories", "分类已删除")


# ---------------- 订单 ----------------

async def orders_page(request: web.Request) -> web.Response:
    await _require_admin(request)
    status = request.query.get("status", "")
    q = request.query.get("q", "")
    page_size = 50
    try:
        page = max(1, int(request.query.get("page", "1")))
    except ValueError:
        page = 1
    matched = db.count_orders(status=status or None, q=q or None)
    pages = max(1, (matched + page_size - 1) // page_size)
    page = min(page, pages)
    orders = db.search_orders(
        status=status or None, q=q or None,
        limit=page_size, offset=(page - 1) * page_size,
    )
    counts = db.status_counts()
    total = sum(counts.values())

    def page_link(n: int) -> str:
        params = {}
        if status:
            params["status"] = status
        if q:
            params["q"] = q
        if n > 1:
            params["page"] = str(n)
        return "/admin/orders" + ("?" + urlencode(params) if params else "")

    pager = ""
    if pages > 1:
        prev_link = f'<a class="btn btn--ghost btn--sm" href="{page_link(page - 1)}">上一页</a>' if page > 1 else ""
        next_link = f'<a class="btn btn--ghost btn--sm" href="{page_link(page + 1)}">下一页</a>' if page < pages else ""
        pager = (
            f'<div class="row">{prev_link}'
            f'<span class="field__hint" style="margin:0">第 {page} / {pages} 页 · 共 {matched} 单</span>'
            f"{next_link}</div>"
        )

    seg = [
        f'<a class="{"is-on" if not status else ""}" href="/admin/orders">全部<span class="num">{total}</span></a>'
    ]
    for key, label in STATUS_LABEL.items():
        if not counts.get(key):
            continue
        seg.append(
            f'<a class="{"is-on" if status == key else ""}" href="/admin/orders?status={key}">'
            f"{label}<span class=\"num\">{counts[key]}</span></a>"
        )
    rows = "".join(
        f"""<tr>
        <td data-label="订单号"><span class="cell-title num">{esc(o['order_no'])}</span></td>
        <td data-label="商品">
          <div class="cell-title" style="font-weight:400">{esc(o['product_name'])} × {o['qty']}</div>
          <div class="cell-sub">{_ts(o['created_at'])}</div>
        </td>
        <td data-label="金额" class="col-num">{money(o['amount'], o['currency'])}</td>
        <td data-label="状态">{status_tag(o['status'])}</td>
        <td data-label="操作" class="col-actions"><span class="rowacts">
          <a class="rowbtn" href="/admin/orders/{o['id']}">详情</a>
          {f'<a class="rowbtn" href="/admin/orders/{o["id"]}#deliver">发货</a>' if o['status'] == 'paid' else ''}
        </span></td>
        </tr>"""
        for o in orders
    )
    status_opts_filter = "".join(
        f'<option value="{k}"{" selected" if status == k else ""}>{v}</option>'
        for k, v in [("", "全部状态")] + list(STATUS_LABEL.items())
    )
    search_input = f'<input class="input" name="q" value="{esc(q)}" placeholder="订单号 / 商品名">'
    status_select = f'<select class="select" name="status">{status_opts_filter}</select>'
    body = f"""
    <div class="page">
      {page_head(
          "订单",
          "按状态筛选、搜索订单号或商品；详情页里手动发货 / 手动收款",
          btn(f"售后工单 {db.ticket_counts().get('open', 0)}", "/admin/tickets", "ghost")
          + btn("导出 CSV", "/admin/orders/export", "ghost"),
      )}
      <div class="segmented">{''.join(seg)}</div>
      <form class="row" method="get" action="/admin/orders">
        <div class="grow">{field("搜索", search_input)}</div>
        <div class="w-sm">{field("状态", status_select)}</div>
        {btn("筛选")}
        {btn("重置", "/admin/orders", "ghost")}
      </form>
      <div class="table-wrap">
        <table class="table"><thead><tr><th>订单号</th><th>商品</th><th class="col-num">金额</th><th>状态</th><th class="col-actions">操作</th></tr></thead>
        <tbody>{(rows or (
            f'<tr><td colspan="5"><div class="empty">'
            f'{icon("search", "ico", 20)}'
            f'<span>没有符合条件的订单</span>'
            f'<a class="rowbtn" href="/admin/orders">清除筛选</a>'
            f'</div></td></tr>'
            if (status or q) else
            f'<tr><td colspan="5">{empty("还没有订单")}</td></tr>'
        ))}</tbody></table>
      </div>
      {pager}
    </div>"""
    return web.Response(
        text=shell("orders", "订单", body, _toast(request), _paid_count()),
        content_type="text/html",
    )


async def order_detail_page(request: web.Request) -> web.Response:
    await _require_admin(request)
    oid = int(request.match_info["oid"])
    o = db.get_order(oid)
    if not o:
        raise web.HTTPFound("/admin/orders")
    u = db.get_user(o["user_id"])
    p = db.get_product(o["product_id"])
    pays = db.order_payments(oid)
    logs = db.logs_for_target(f"#{oid}", 12)

    delivered = o["status"] == "delivered"
    template = (p["delivery_template"] if p and p["delivery_template"] else "")
    default_content = o["delivery_content"] or template

    user_line = "—"
    if u:
        uname = f"@{u['username']}" if u["username"] else (u["first_name"] or "未命名")
        user_line = f'<a href="tg://user?id={u["tg_id"]}">{esc(uname)}</a> <span class="cell-sub">{u["tg_id"]}</span>'

    pay_rows = "".join(
        f"""<tr>
        <td data-label="渠道">{esc(pv['provider'])}</td>
        <td data-label="交易号" class="num">{esc(pv['trade_id'] or '—')}</td>
        <td data-label="应转" class="col-num">{pv['amount_usdt'] if pv['amount_usdt'] is not None else '—'}</td>
        <td data-label="实收" class="col-num">{pv['actual_amount'] if pv['actual_amount'] is not None else '—'}</td>
        <td data-label="状态">{esc(pv['status'])}</td>
        <td data-label="链上哈希" class="num">{esc(pv['block_tx'] or '—')}</td>
        </tr>"""
        for pv in pays
    )
    log_rows = "".join(
        f"""<tr>
        <td data-label="时间">{_ts(lg['ts'])}</td>
        <td data-label="动作">{esc(lg['action'])}</td>
        <td data-label="操作人">{esc(lg['actor'])}</td>
        <td data-label="详情">{esc(lg['detail'])}</td>
        </tr>"""
        for lg in logs
    )
    status_opts = "".join(
        f'<option value="{k}"{" selected" if o["status"] == k else ""}>{v}</option>'
        for k, v in STATUS_LABEL.items()
    )

    delivered_block = ""
    if delivered:
        delivered_block = f"""
      {section('已发货内容')}
      <pre class="code" id="sentContent">{esc(o['delivery_content'] or '（空）')}</pre>
      <div class="row">
        {btn('复制内容', kind='', attrs='type="button" data-copy="#sentContent"')}
        <form class="inline" method="post" action="/admin/orders/{o['id']}/notify">
          {btn('重发 Telegram 通知')}
        </form>
        <span class="field__hint">发货时间 {_ts(o['delivered_at'])} · 操作人 {esc(o['delivery_by'] or '—')}</span>
      </div>"""

    paid_block = ""
    if o["status"] in ("pending", "expired", "cancelled"):
        paid_block = f"""
      {section('收款')}
      <form class="form form--wide" method="post" action="/admin/orders/{o['id']}/paid">
        <div class="grid2">
          {field(f"实收金额（{o['currency']}）", f'<input class="input" name="actual" type="number" step="0.01" value="{o['amount']:.2f}">')}
          {field("链上交易号 / 凭证（可空）", '<input class="input" name="tx" placeholder="线下转账凭证等">')}
        </div>
        <div class="row">
          {btn('手动确认收款', kind='primary')}
          <span class="field__hint">给线下转账 / 手工对账的订单用；只转「待发货」，不自动发货。</span>
        </div>
      </form>"""

    refund_block = ""
    if o["status"] in ("paid", "delivered"):
        refund_block = f"""
      {section('退款')}
      <form class="form form--wide" method="post" action="/admin/orders/{o['id']}/refund"
            onsubmit="return confirm('确认把订单 #{o['id']} 标记为已退款？')">
        <div class="grid2">
          {field(f"退款金额（{o['currency']}）", f'<input class="input" name="amount" type="number" step="0.01" min="0" value="{o["amount"]:.2f}">')}
          {field("退款原因（记进订单和日志）", '<input class="input" name="reason" placeholder="例：卡密失效 / 买家重复下单">')}
        </div>
        <div class="row">
          {switch_field("该单卡密退回可售池", "restock", False, cls="switch--sm")}
          {switch_field("Telegram 通知买家", "notify", True, cls="switch--sm")}
        </div>
        <div class="row">
          {btn('确认退款', kind='danger')}
          <span class="field__hint">默认不退回：已发出的卡密会作废（void），避免同一份货卖第二次；只有确认卡密无效、要重新上架时才勾。这里只做本系统记账，钱要你在网关或链上自行退回。</span>
        </div>
      </form>"""

    refund_kv = ""
    if o["status"] == "refunded":
        amt = o["refund_amount"] if o["refund_amount"] is not None else o["amount"]
        refund_kv = (
            kv("退款时间", _ts(o["refunded_at"]))
            + kv("退款金额", f'<span class="num">{money(amt, o["currency"])}</span>')
            + kv("退款原因", esc(o["refund_reason"] or "—"), full=True)
        )

    body = f"""
    <div class="page">
      {page_head(
          f"订单 #{o['id']}",
          f"{esc(o['order_no'])} · 创建于 {_ts(o['created_at'])} · {status_tag(o['status'])}",
          btn("返回列表", "/admin/orders", "ghost"),
      )}

      <div class="kv-grid">
        {kv("商品", f"{esc(o['product_name'])} × {o['qty']}")}
        {kv("金额", f'<span class="num">{money(o["amount"], o["currency"])}</span>')}
        {kv("用户", user_line)}
        {kv("支付时间", _ts(o["paid_at"]))}
        {kv("商品库存", f'<span class="num">{db.available_of(p) if p else "—"}</span>')}
        {kv("发货方式", '<span class="tag tag--on"><i class="tag__dot"></i>自动发货</span>' if o["delivery_mode"] == db.DELIVERY_AUTO else '<span class="tag"><i class="tag__dot"></i>人工发货</span>')}
        {kv("发货时间", _ts(o["delivered_at"]))}
        {refund_kv}
      </div>

      {section('手动发货')}
      <p class="field__hint" style="margin:0">
        {'该单是自动发货：付款后会自动从卡密池取卡，这里用于补发或改内容。' if o["delivery_mode"] == db.DELIVERY_AUTO else '该单是人工发货：填好内容点「保存并发货」，买家会收到 Telegram 通知。'}
      </p>
      <form class="form form--wide" method="post" action="/admin/orders/{o['id']}/deliver" id="deliver">
        {field(
            "发货内容（激活码 / 二维码链接 / ICCID / 使用说明，按行填写）",
            f'<textarea class="textarea textarea--mono" name="content" id="deliverContent" '
            f'placeholder="eSIM 激活码：LPA:1$...&#10;激活链接：https://...&#10;有效期至：2026-12-31">{esc(default_content)}</textarea>',
        )}
        <div class="row">
          {switch_field("发货后 Telegram 通知买家", "notify", True, cls="switch--sm")}
          {switch_field(f"扣减库存 {o['qty']} 件（仅首次发货）", "deduct", not delivered, cls="switch--sm")}
        </div>
        <div class="row">
          {btn('更新发货内容' if delivered else '保存并发货', kind='primary')}
          <span class="field__hint">{'已发货订单再提交只更新内容，不重复扣库存。' if delivered else '提交后订单转为「已发货」并覆盖内容。'}</span>
        </div>
      </form>
      {delivered_block}
      {paid_block}

      {section('状态与备注')}
      <form class="row" method="post" action="/admin/orders/{o['id']}/status">
        <div class="w-sm"><select class="select" name="status" aria-label="订单状态">{status_opts}</select></div>
        {btn('改状态')}
        <span class="field__hint">手工兜底用，正常流程由支付回调推进。</span>
      </form>
      <form class="form form--wide" method="post" action="/admin/orders/{o['id']}/note">
        {field(
            "内部备注（买家看不到）",
            f'<textarea class="textarea" name="note" style="min-height:72px" placeholder="例：客户已电话确认，走线下转账">{esc(o["admin_note"] or "")}</textarea>',
        )}
        <div class="row">{btn('保存备注')}</div>
      </form>

      {section('支付流水')}
      <div class="table-wrap">
        <table class="table"><thead><tr><th>渠道</th><th>交易号</th><th class="col-num">应转</th><th class="col-num">实收</th><th>状态</th><th>链上哈希</th></tr></thead>
        <tbody>{pay_rows or f'<tr><td colspan="6">{empty("暂无流水")}</td></tr>'}</tbody></table>
      </div>

      {section('该订单操作日志')}
      <div class="table-wrap">
        <table class="table"><thead><tr><th>时间</th><th>动作</th><th>操作人</th><th>详情</th></tr></thead>
        <tbody>{log_rows or f'<tr><td colspan="4">{empty("暂无记录")}</td></tr>'}</tbody></table>
      </div>

      {refund_block}

      {section('危险操作')}
      <div class="row">
        <form class="inline" method="post" action="/admin/orders/{o['id']}/delete"
              onsubmit="return confirm('删除订单 #{o['id']}？不可恢复。')">
          {btn("删除订单", "danger")}
        </form>
        <span class="field__hint">删除会同时删掉该单的支付流水。</span>
      </div>
    </div>"""
    return web.Response(
        text=shell("orders", f"订单 #{oid}", body, _toast(request), _paid_count()),
        content_type="text/html",
    )


async def order_deliver(request: web.Request) -> web.Response:
    """手动发货：写内容 + 转已发货（首次扣库存）+ 可选通知买家。"""
    tg = await _require_admin(request)
    oid = int(request.match_info["oid"])
    o = db.get_order(oid)
    if not o:
        _found("/admin/orders", "订单不存在", "bad")

    d = await request.post()
    content = (d.get("content") or "").strip()
    if not content:
        p = db.get_product(o["product_id"])
        content = (p["delivery_template"] if p else "") or ""
    if not content:
        _found(f"/admin/orders/{oid}", "发货内容为空，先填激活码或说明", "bad")

    updated = db.deliver_order(oid, content, by=_actor(tg), deduct_stock=bool(d.get("deduct")))
    if not updated:
        _found("/admin/orders", "发货失败：订单不存在", "bad")

    sent = False
    if d.get("notify"):
        user = db.get_user_by_order(oid)
        if user:
            sent = await notify.send(user["tg_id"], notify.delivery_message(updated, content))

    if d.get("notify") and not sent:
        _found(
            f"/admin/orders/{oid}",
            "已发货，但 Telegram 通知没发出去（未启动 bot 或用户屏蔽了机器人）",
            "bad",
        )
    _found(f"/admin/orders/{oid}", "已发货" + ("，并已通知买家" if sent else ""))


async def order_paid(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    oid = int(request.match_info["oid"])
    o = db.get_order(oid)
    if not o:
        _found("/admin/orders", "订单不存在", "bad")
    d = await request.post()
    try:
        actual = round(float(d.get("actual") or o["amount"]), 6)
    except ValueError:
        actual = o["amount"]
    tx = (d.get("tx") or "").strip()
    owner = db.payment_tx_owner(tx, exclude_order_id=oid)
    if owner is not None:
        _found(
            f"/admin/orders/{oid}",
            f"这个交易号已经核销过订单 #{owner}，同一笔钱不能确认两个订单",
            "bad",
        )
    if db.mark_order_paid(oid, actual, tx, _actor(tg)) is None:
        _found(f"/admin/orders/{oid}", "确认收款失败：订单已退款或交易号冲突", "bad")

    # 自动发货商品：确认收款后立刻发卡；卡密不足则留在 paid 等人工
    if o["delivery_mode"] == db.DELIVERY_AUTO:
        result = db.auto_deliver(oid, _actor(tg))
        user = db.get_user_by_order(oid)
        if result:
            if user:
                await notify.send(user["tg_id"], notify.delivery_message(result["order"], result["content"]))
            off = db.maybe_auto_off(o["product_id"], _actor(tg))
            msg = f"已确认收款并自动发货（{len(result['payloads'])} 条卡密）"
            if off:
                msg += "；卡密池已空，商品已按设置自动下架"
            _found(f"/admin/orders/{oid}", msg)
        _found(f"/admin/orders/{oid}", "已确认收款，但卡密池不足，请手动发货", "bad")
    _found(f"/admin/orders/{oid}", f"已确认收款 {actual} {o['currency']}")


async def order_status(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    oid = int(request.match_info["oid"])
    d = await request.post()
    status = d.get("status", "")
    if status not in STATUS_LABEL:
        _found(f"/admin/orders/{oid}", "状态不合法", "bad")
    db.update_order_status(oid, status)
    db.log_action("order.status", f"#{oid}", f"手动改为 {status}", _actor(tg))
    _found(f"/admin/orders/{oid}", f"状态已改为 {STATUS_LABEL[status]}")


async def order_note(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    oid = int(request.match_info["oid"])
    d = await request.post()
    db.set_order_note(oid, d.get("note", ""), _actor(tg))
    _found(f"/admin/orders/{oid}", "备注已保存")


async def order_notify(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    oid = int(request.match_info["oid"])
    o = db.get_order(oid)
    if not o:
        _found("/admin/orders", "订单不存在", "bad")
    user = db.get_user_by_order(oid)
    if not user:
        _found(f"/admin/orders/{oid}", "找不到下单用户", "bad")
    ok = await notify.send(user["tg_id"], notify.delivery_message(o, o["delivery_content"] or ""))
    db.log_action("order.notify", f"#{oid}", "重发发货通知", _actor(tg))
    _found(
        f"/admin/orders/{oid}",
        "通知已发送" if ok else "发送失败：bot 未启动或用户屏蔽了机器人",
        "ok" if ok else "bad",
    )


async def order_refund(request: web.Request) -> web.Response:
    """退款：改状态 + 记原因金额 + 作废/退回卡密 + 可选通知买家。"""
    tg = await _require_admin(request)
    oid = int(request.match_info["oid"])
    o = db.get_order(oid)
    if not o:
        _found("/admin/orders", "订单不存在", "bad")

    d = await request.post()
    try:
        amount = round(float(d.get("amount") or o["amount"]), 6)
    except (TypeError, ValueError):
        amount = o["amount"]
    if amount < 0:
        _found(f"/admin/orders/{oid}", "退款金额不能是负数", "bad")

    res = db.refund_order(
        oid,
        reason=(d.get("reason") or "").strip(),
        restock=bool(d.get("restock")),
        by=_actor(tg),
        amount=amount,
    )
    if not res["ok"]:
        _found(f"/admin/orders/{oid}", res["reason"], "bad")

    sent = False
    if d.get("notify"):
        user = db.get_user_by_order(oid)
        if user:
            sent = await notify.send(user["tg_id"], notify.refund_message(db.get_order(oid)))

    parts = [f"已退款 {amount} {o['currency']}"]
    if res["voided"]:
        parts.append(f"作废卡密 {res['voided']} 条")
    if res["restocked"]:
        parts.append(f"退回可售 {res['restocked']} 份")
    parts.append("已通知买家" if sent else ("通知没发出去" if d.get("notify") else "未通知买家"))
    _found(f"/admin/orders/{oid}", "，".join(parts), "ok" if sent or not d.get("notify") else "bad")


async def order_delete(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    oid = int(request.match_info["oid"])
    db.delete_order(oid, _actor(tg))
    _found("/admin/orders", f"订单 #{oid} 已删除")


def _csv_cell(value) -> str:
    """CSV 单元格：去掉分隔逗号，并挡住 =/+/-/@ 开头的公式注入。"""
    s = str(value if value is not None else "").replace(",", " ").replace("\n", " ").strip()
    if s[:1] in ("=", "+", "-", "@", "\t", "\r"):
        s = "'" + s
    return s


async def orders_export(request: web.Request) -> web.Response:
    await _require_admin(request)
    status = request.query.get("status", "")
    q = request.query.get("q", "")
    orders = db.search_orders(status=status or None, q=q or None, limit=10000)
    lines = ["订单号,商品,数量,金额,状态,创建时间"]
    for o in orders:
        lines.append(",".join([
            _csv_cell(o["order_no"]),
            _csv_cell(o["product_name"]),
            _csv_cell(o["qty"]),
            f"{o['amount']:.2f}",
            _csv_cell(o["status"]),
            _csv_cell(_ts(o['created_at'])),
        ]))
    csv = "\ufeff" + "\n".join(lines)
    return web.Response(
        text=csv,
        content_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=fakabot-orders.csv"},
    )


# ---------------- 优惠券 ----------------

async def coupons_page(request: web.Request) -> web.Response:
    await _require_admin(request)
    coupons = db.list_coupons()
    products = db.list_all_products()
    prod_opts = '<option value="">全站通用</option>' + "".join(
        f'<option value="{p["id"]}">{esc(p["name"])}</option>' for p in products
    )
    now = int(__import__("time").time() * 1000)

    def row_of(c) -> str:
        scope = "全站" if not c["product_id"] else next(
            (p["name"] for p in products if p["id"] == c["product_id"]), f'P{c["product_id"]}'
        )
        value = f'-{c["value"]:.0f}%' if c["kind"] == "percent" else f'-${c["value"]:.2f}'
        expired = bool(c["ends_at"] and now > c["ends_at"])
        used_up = bool(c["max_uses"] and c["used_count"] >= c["max_uses"])
        tone = "tag--ok" if c["active"] and not expired and not used_up else "tag--muted"
        state = "可用" if c["active"] and not expired and not used_up else (
            "过期" if expired else ("已用完" if used_up else "停用")
        )
        return f"""<tr>
        <td data-label="券码"><span class="cell-title num">{esc(c['code'])}</span>
          <div class="cell-sub">{esc(scope)}</div></td>
        <td data-label="优惠" class="col-num">{value}</td>
        <td data-label="门槛" class="col-num">{'—' if not c['min_amount'] else '$' + format(c['min_amount'], '.2f')}</td>
        <td data-label="已用" class="col-num">{c['used_count']}{('/' + str(c['max_uses'])) if c['max_uses'] else ''}</td>
        <td data-label="每人" class="col-num">{c['per_user']}</td>
        <td data-label="状态"><span class="tag {tone}"><i class="tag__dot"></i>{state}</span></td>
        <td data-label="操作" class="col-actions"><span class="rowacts">
          <form class="inline" method="post" action="/admin/coupons/{c['id']}/toggle">
            <button class="rowbtn" type="submit">{'停用' if c['active'] else '启用'}</button></form>
          <form class="inline" method="post" action="/admin/coupons/{c['id']}/delete"
                onsubmit="return confirm('删除这张券？')">
            <button class="rowbtn rowbtn--danger" type="submit">删除</button></form>
        </span></td>
        </tr>"""

    rows = "".join(row_of(c) for c in coupons)
    body = f"""
    <div class="page">
      {page_head("优惠券", f"共 {len(coupons)} 张 · 支持折扣（%）与立减（USD），可按商品限定", btn("返回商品", "/admin/products", "ghost"))}
      <form class="form" method="post" action="/admin/coupons/new">
        <div class="grid2">
          {field("券码", '<input class="input" name="code" placeholder="SAVE10" required maxlength="32">')}
          {field("类型", '<select class="select" name="kind"><option value="percent">折扣（%）</option><option value="amount">立减（USD）</option></select>')}
          {field("数值（10 = 打 9 折；立减填金额）", '<input class="input" name="value" type="number" step="0.01" min="0.01" value="10" required>')}
          {field("最低订单金额（0 = 不限）", '<input class="input" name="min_amount" type="number" step="0.01" min="0" value="0">')}
          {field("适用商品", f'<select class="select" name="product_id">{prod_opts}</select>')}
          {field("总可用次数（0 = 不限）", '<input class="input" name="max_uses" type="number" min="0" value="0">')}
          {field("每人可用次数", '<input class="input" name="per_user" type="number" min="1" value="1">')}
          {field("有效期（天，0 = 长期）", '<input class="input" name="days" type="number" min="0" value="0">')}
        </div>
        <div class="row">{btn("创建优惠券", kind="primary")}
          <span class="field__hint">订单过期 / 取消 / 退款会自动把券还回去。</span></div>
      </form>
      {section('优惠券列表')}
      <div class="table-wrap">
        <table class="table"><thead><tr><th>券码</th><th class="col-num">优惠</th><th class="col-num">门槛</th><th class="col-num">已用</th><th class="col-num">每人</th><th>状态</th><th class="col-actions">操作</th></tr></thead>
        <tbody>{rows or f'<tr><td colspan="7">{empty("还没有优惠券")}</td></tr>'}</tbody></table>
      </div>
    </div>"""
    return web.Response(
        text=shell("products", "优惠券", body, _toast(request), _paid_count()),
        content_type="text/html",
    )


async def coupon_new(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    d = await request.post()
    try:
        code = (d.get("code") or "").strip().upper()
        kind = d.get("kind") if d.get("kind") in ("percent", "amount") else "percent"
        value = round(float(d.get("value") or 0), 2)
        if not code or value <= 0:
            raise ValueError
        days = max(0, int(d.get("days") or 0))
        ends_at = int(time.time() * 1000) + days * 86400_000 if days else None
        product_id = int(d["product_id"]) if d.get("product_id") else None
        db.create_coupon(
            code, kind, value,
            min_amount=float(d.get("min_amount") or 0),
            product_id=product_id,
            max_uses=int(d.get("max_uses") or 0),
            per_user=int(d.get("per_user") or 1),
            ends_at=ends_at,
            by=_actor(tg),
        )
    except (ValueError, TypeError, KeyError):
        _found("/admin/coupons", "创建失败：检查券码是否重复、数值是否合法", "bad")
    _found("/admin/coupons", f"优惠券 {code} 已创建")


async def coupon_toggle(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    db.toggle_coupon(int(request.match_info["cid"]), _actor(tg))
    _found("/admin/coupons", "已切换状态")


async def coupon_delete(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    db.delete_coupon(int(request.match_info["cid"]), _actor(tg))
    _found("/admin/coupons", "优惠券已删除")


# ---------------- 售后工单 ----------------

async def tickets_page(request: web.Request) -> web.Response:
    await _require_admin(request)
    status = request.query.get("status", "")
    tickets = db.list_tickets(status=status or None, limit=100)
    counts = db.ticket_counts()
    total = sum(counts.values())

    seg = [f'<a class="{"is-on" if not status else ""}" href="/admin/tickets">全部<span class="num">{total}</span></a>']
    for key, label in db.TICKET_STATUS_LABEL.items():
        if not counts.get(key):
            continue
        seg.append(
            f'<a class="{"is-on" if status == key else ""}" href="/admin/tickets?status={key}">'
            f'{label}<span class="num">{counts[key]}</span></a>'
        )

    def row_of(tk) -> str:
        tone = {"open": "tag--warn", "processing": "tag--on", "resolved": "tag--ok", "rejected": "tag--muted"}.get(tk["status"], "")
        opts = "".join(
            f'<option value="{k}"{" selected" if tk["status"] == k else ""}>{v}</option>'
            for k, v in db.TICKET_STATUS_LABEL.items()
        )
        return f"""<tr>
        <td data-label="工单"><span class="cell-title">#{tk['id']}</span>
          <div class="cell-sub">{esc(db.TICKET_KIND_LABEL.get(tk['kind'], tk['kind']))}</div></td>
        <td data-label="订单"><a href="/admin/orders/{tk['order_id']}">#{tk['order_id']}</a>
          <div class="cell-sub">{esc(tk['product_name'] or '—')}</div></td>
        <td data-label="用户">{('@' + esc(tk['username'])) if tk['username'] else (tk['tg_id'] or '—')}</td>
        <td data-label="原因" style="max-width:320px">{esc(tk['reason'] or '—')}</td>
        <td data-label="状态"><span class="tag {tone}"><i class="tag__dot"></i>{db.TICKET_STATUS_LABEL.get(tk['status'], tk['status'])}</span></td>
        <td data-label="处理" class="col-actions" style="min-width:330px"><span class="rowacts">
          <form class="inline" method="post" action="/admin/tickets/{tk['id']}/update"
                style="display:flex;gap:6px;align-items:center;flex-wrap:nowrap">
            <select class="select" name="status" style="height:30px;width:104px;flex:none">{opts}</select>
            <input class="input" name="note" value="{esc(tk['admin_note'] or '')}" placeholder="处理备注"
                   style="width:150px;height:30px;flex:none">
            <button class="rowbtn" type="submit" style="flex:none">保存</button>
          </form>
        </span></td>
        </tr>"""

    rows = "".join(row_of(tk) for tk in tickets)
    body = f"""
    <div class="page">
      {page_head("售后工单", f"待处理 {counts.get('open', 0)} · 处理中 {counts.get('processing', 0)}", btn("订单", "/admin/orders", "ghost"))}
      <div class="segmented">{''.join(seg)}</div>
      <div class="table-wrap">
        <table class="table"><thead><tr><th>工单</th><th>订单</th><th>用户</th><th>原因</th><th>状态</th><th class="col-actions">处理</th></tr></thead>
        <tbody>{rows or f'<tr><td colspan="6">{empty("没有售后工单")}</td></tr>'}</tbody></table>
      </div>
    </div>"""
    return web.Response(
        text=shell("orders", "售后工单", body, _toast(request), _paid_count()),
        content_type="text/html",
    )


async def ticket_update(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    tid = int(request.match_info["tid"])
    d = await request.post()
    status = d.get("status") or None
    note = d.get("note")
    db.update_ticket(tid, status, note, _actor(tg))
    tk = db.get_ticket(tid)
    if tk:
        user = db.get_user(tk["user_id"])
        label = db.TICKET_STATUS_LABEL.get(tk["status"], tk["status"])
        note_line = f"\n备注：{esc(tk['admin_note'])}" if tk["admin_note"] else ""
        msg = f"🛠 售后工单 <b>#{tid}</b> 状态：{label}{note_line}"
        if user:
            await notify.send(user["tg_id"], msg)
    _found("/admin/tickets", f"工单 #{tid} 已更新")


# ---------------- 用户 ----------------

async def users_page(request: web.Request) -> web.Response:
    await _require_admin(request)
    q = request.query.get("q", "")
    users = db.search_users(q=q or None, limit=100)
    rows = "".join(
        f"""<tr>
        <td data-label="ID" class="col-num">{u['id']}</td>
        <td data-label="用户">
          <div class="cell-title">{esc(u['first_name'] or '未命名')}</div>
          <div class="cell-sub">{esc(u['username'] or '—')} · {u['tg_id']}</div>
        </td>
        <td data-label="状态">{'<span class="tag tag--warn"><i class="tag__dot"></i>已封禁</span>' if u['banned'] else '<span class="tag"><i class="tag__dot"></i>正常</span>'}</td>
        <td data-label="操作" class="col-actions"><span class="rowacts">
          <a class="rowbtn" href="/admin/users/{u['id']}">详情</a></span></td>
        </tr>"""
        for u in users
    )
    body = f"""
    <div class="page">
      {page_head("用户", f"共 {len(users)} 位用户 · 搜索昵称、用户名或 TG ID")}
      <form class="row" method="get" action="/admin/users">
        <div class="grow">{field("搜索", f'<input class="input" name="q" value="{esc(q)}" placeholder="昵称 / 用户名 / TG ID">')}</div>
        {btn("搜索")}
        {btn("重置", "/admin/users", "ghost")}
      </form>
      <div class="table-wrap">
        <table class="table"><thead><tr><th class="col-num">ID</th><th>用户</th><th>状态</th><th class="col-actions">操作</th></tr></thead>
        <tbody>{rows or f'<tr><td colspan="4">{empty("还没有用户")}</td></tr>'}</tbody></table>
      </div>
    </div>"""
    return web.Response(
        text=shell("users", "用户", body, _toast(request), _paid_count()),
        content_type="text/html",
    )


async def user_detail_page(request: web.Request) -> web.Response:
    await _require_admin(request)
    u = db.get_user_detail(int(request.match_info["uid"]))
    if not u:
        raise web.HTTPFound("/admin/users")
    st = db.user_stats(u["id"])
    orders = db.list_user_orders(u["id"], 50)
    rows = "".join(
        f"""<tr>
        <td data-label="订单号"><span class="cell-title num">{esc(o['order_no'])}</span></td>
        <td data-label="商品">{esc(o['product_name'])}</td>
        <td data-label="金额" class="col-num">{money(o['amount'], o['currency'])}</td>
        <td data-label="状态">{status_tag(o['status'])}</td>
        <td data-label="操作" class="col-actions"><span class="rowacts">
          <a class="rowbtn" href="/admin/orders/{o['id']}">详情</a></span></td>
        </tr>"""
        for o in orders
    )
    banned = bool(u["banned"])
    body = f"""
    <div class="page">
      {page_head(
          esc(u['first_name'] or '用户'),
          f"{esc(u['username'] or '—')} · TG {u['tg_id']}",
          btn("返回列表", "/admin/users", "ghost"),
      )}
      <div class="kpis">
        <div class="metric"><div class="metric__v">{st['c']}</div><div class="metric__k">有效订单</div></div>
        <div class="metric"><div class="metric__v">{money(st['s'], 'USD')}</div><div class="metric__k">消费总额</div></div>
        <div class="metric"><div class="metric__v">{'是' if banned else '否'}</div><div class="metric__k">已封禁</div></div>
      </div>
      <div class="row">
        <form class="inline" method="post" action="/admin/users/{u['id']}/ban">
          {btn('解除封禁' if banned else '封禁用户', kind='' if banned else 'danger')}
        </form>
        <span class="field__hint">{'该用户已被封禁，无法下单。' if banned else '封禁后仍可查看订单，但不能下单。'}</span>
      </div>
      {section('订单记录')}
      <div class="table-wrap">
        <table class="table"><thead><tr><th>订单号</th><th>商品</th><th class="col-num">金额</th><th>状态</th><th class="col-actions">操作</th></tr></thead>
        <tbody>{rows or f'<tr><td colspan="5">{empty("暂无订单")}</td></tr>'}</tbody></table>
      </div>
    </div>"""
    return web.Response(
        text=shell("users", "用户详情", body, _toast(request), _paid_count()),
        content_type="text/html",
    )


async def user_ban(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    uid = int(request.match_info["uid"])
    u = db.get_user_detail(uid)
    if not u:
        _found("/admin/users", "用户不存在", "bad")
    db.user_set_ban(uid, not bool(u["banned"]), _actor(tg))
    _found(f"/admin/users/{uid}", "已解除封禁" if u["banned"] else "已封禁该用户")


# ---------------- 支付配置 ----------------

async def pay_page(request: web.Request) -> web.Response:
    await _require_admin(request)
    cfg = runtime.pay_config()
    token_masked = runtime.masked_token(cfg["token"])
    picked = set(cfg["trade_types"])
    trade_checks = "".join(
        f'<label class="check"><input type="checkbox" name="trade_types" value="{code}"'
        f'{" checked" if code in picked else ""}><span>{esc(label)}<i class="check__code">{code}</i></span></label>'
        for code, label in runtime.TRADE_TYPES
    )
    fiat_opts = "".join(
        f'<option value="{code}"{" selected" if code == cfg["fiat"] else ""}>{code}</option>'
        for code in ("USD", "CNY")
    )
    body = f"""
    <div class="page">
      {page_head("支付", "网关地址 / 对接令牌 / 交易网络 / 回调 —— 保存后立即生效，无需重启")}
      <div class="kpis">
        <div class="metric metric--text"><div class="metric__v">{'已启用' if cfg['enabled'] else '测试模式'}</div><div class="metric__k">支付开关</div></div>
        <div class="metric metric--text"><div class="metric__v num">{esc(token_masked) or '未设置'}</div><div class="metric__k">对接令牌</div></div>
        <div class="metric metric--text"><div class="metric__v">{esc("、".join(cfg["trade_type_labels"]))}</div><div class="metric__k">收单网络（{len(cfg["trade_types"])}）</div></div>
        <div class="metric metric--text"><div class="metric__v num">{cfg['fiat']}</div><div class="metric__k num">1 USD ≈ {cfg['rate']:g} CNY</div></div>
      </div>

      <form class="form form--wide" method="post" action="/admin/pay/save">
        {switch_field("启用支付网关（关掉＝测试模式，下单不发起支付）", "enabled", cfg["enabled"])}
        {field("网关地址（BEpusdt / EPUSDT 根地址）", f'<input class="input" name="url" value="{esc(cfg["url"])}" placeholder="https://pay.example.com" required>')}
        <div class="grid2">
          {field(
              "对接令牌 AUTH_TOKEN（留空＝不修改）",
              f'<input class="input" name="token" type="password" autocomplete="new-password" placeholder="当前 {esc(token_masked) or "未设置"}">',
          )}
          <div class="field">
            <span class="field__label">支持的交易网络（勾选的才会出现在 bot 支付键盘里）</span>
            <div class="checks">{trade_checks}</div>
            <span class="field__hint">没勾的网络买家看不到；支付回调仍按订单实际使用的网络校验。</span>
          </div>
          {field("计价法币", f'<select class="select" name="fiat">{fiat_opts}</select>')}
          {field("USD→CNY 汇率", f'<input class="input" name="rate" type="number" step="0.01" min="0.01" value="{cfg["rate"]:g}">')}
          {field("订单有效期（分钟）", f'<input class="input" name="expire" type="number" min="1" max="1440" value="{cfg["expire_minutes"]}">')}
          <div class="field">
            <span class="field__label">令牌清理</span>
            {switch_field("清空令牌并回落到 .env", "clear_token", False, cls="switch--sm")}
          </div>
        </div>
        {field(
            "到账回调地址（网关往这里 POST 通知）",
            f'<input class="input" name="notify_url" value="{esc(cfg["notify_url"])}" '
            f'placeholder="{esc(runtime.notify_url())}">',
            f"只用填主机也行，保存时自动补成 <code>{esc(runtime.notify_url())}</code>。"
            "公网部署必须外网可达。",
        )}
        {field(
            "支付完成跳转地址",
            f'<input class="input" name="redirect_url" value="{esc(cfg["redirect_url"])}" placeholder="https://你的域名/paid">',
        )}
        <div class="row">
          {btn("保存支付配置", kind="primary")}
          {btn("测试连接", kind="", attrs='type="submit" formaction="/admin/pay/test" formnovalidate')}
          <span class="field__hint">测试用「已保存」的配置：先探网关可达性，再 0.01 下一笔「连通性测试」单。</span>
        </div>
      </form>
    </div>"""
    return web.Response(
        text=shell("pay", "支付", body, _toast(request), _paid_count()),
        content_type="text/html",
    )


async def pay_save(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    d = await request.post()
    url = (d.get("url") or "").strip().rstrip("/")
    if url and not url.startswith(("http://", "https://")):
        _found("/admin/pay", "网关地址必须以 http:// 或 https:// 开头", "bad")
    try:
        rate = round(float(d.get("rate") or 7.2), 4)
    except ValueError:
        rate = 7.2
    try:
        expire = max(1, min(1440, int(d.get("expire") or 15)))
    except ValueError:
        expire = 15
    fiat = (d.get("fiat") or "USD").upper()
    if fiat not in ("USD", "CNY"):
        fiat = "USD"

    # 多选网络：勾了哪些就保存哪些；一个都没勾就报错（否则买家看不到支付方式）
    picked = d.getall("trade_types", [])
    if not picked and d.get("trade_type"):      # 兼容旧的单字段提交
        picked = [d.get("trade_type")]
    if not picked:
        _found("/admin/pay", "至少要勾选一个交易网络", "bad")
    saved_types = runtime.set_trade_types(picked)

    # 回调地址允许只填主机：补成 http://host:port/epusdt/notify，网关才收
    raw_notify = (d.get("notify_url") or "").strip()
    notify_url = runtime.normalize_notify_url(raw_notify)
    if raw_notify and not notify_url:
        _found("/admin/pay", "回调地址不合法，写成 域名 或 https://域名/epusdt/notify 都行", "bad")

    pairs = {
        "pay_enabled": "1" if d.get("enabled") else "0",
        "pay_gateway_url": url,
        "pay_fiat": fiat,
        "pay_rate": f"{rate:g}",
        "pay_notify_url": notify_url,
        "pay_redirect_url": (d.get("redirect_url") or "").strip(),
        "order_expire_minutes": str(expire),
    }
    if d.get("clear_token"):
        runtime.reset("pay_auth_token")
    else:
        token = (d.get("token") or "").strip()
        if token:
            pairs["pay_auth_token"] = token
    runtime.set_many(pairs)
    db.log_action(
        "pay.config", "pay",
        f"网关 {url or '-'} · {','.join(saved_types)} · {fiat} · 开关{'开' if pairs['pay_enabled'] == '1' else '关'}",
        _actor(tg),
    )
    _found("/admin/pay", "支付配置已保存，已即时生效")


async def pay_test(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    res = await epusdt.probe()
    db.log_action(
        "pay.test", "pay",
        f"reachable={res['reachable']} probe={res['probe_status']} {res['message']}",
        _actor(tg),
    )
    if res["ok"]:
        _found("/admin/pay", f"网关连通，下单探针 {res['probe_status']}：{res['message']}")
    detail = res["message"] if not res["reachable"] else f"HTTP {res['http_status']} · {res['message']}"
    _found("/admin/pay", f"测试未通过：{detail}", "bad")


# ---------------- 设置 ----------------

async def settings_page(request: web.Request) -> web.Response:
    await _require_admin(request)
    db_size = os.path.getsize(DB_PATH) if os.path.exists(DB_PATH) else 0
    cfg = runtime.pay_config()
    logs = db.recent_logs(30)
    log_rows = "".join(
        f"""<tr>
        <td data-label="时间">{_ts(lg['ts'])}</td>
        <td data-label="动作">{esc(lg['action'])}</td>
        <td data-label="对象">{esc(lg['target'])}</td>
        <td data-label="详情">{esc(lg['detail'])}</td>
        </tr>"""
        for lg in logs
    )
    closed = runtime.shop_closed()
    quick = "".join(
        f'<a class="quick" href="{href}">'
        f'<span class="quick__t">{esc(label)}</span>'
        f'<span class="quick__d">{esc(desc)}</span></a>'
        for _key, label, href, desc in SETTINGS_LINKS
    )
    body = f"""
    <div class="page" id="top">
      {page_head("设置", "店铺开关 / 风控 / 环境 / 备份 / 访问密码 / 操作日志")}

      {section('快捷入口')}
      <div class="quick-grid">{quick}</div>

      {section('店铺')}
      <form class="row" method="post" action="/admin/settings/shop">
        {switch_field("休业模式（能看不能买）", "closed", closed)}
        {btn("保存")}
        <span class="field__hint">开启后 bot 里下单会被拦下，已下的订单不受影响。</span>
      </form>

      {_env_block()}

      {section('风控')}
      <form class="form" method="post" action="/admin/settings/limits">
        <div class="grid2">
          {field("同时在挂的待付单上限", f'<input class="input" name="max_pending" type="number" min="1" max="99" value="{runtime.max_pending_orders()}">')}
          {field("每小时可建待付单上限", f'<input class="input" name="max_hour" type="number" min="1" max="999" value="{runtime.max_unpaid_per_hour()}">')}
          {field("库存预警线（卡密池可用数 ≤ 该值就提醒）", f'<input class="input" name="low_stock" type="number" min="0" max="999" value="{runtime.low_stock_threshold()}">')}
        </div>
        <div class="row">
          {btn("保存", kind="primary")}
          <span class="field__hint">防止有人刷单占库存；超限的用户会被告知先处理已有订单。库存预警填 0 表示关掉，同一商品 6 小时内只提醒一次。</span>
        </div>
      </form>

      {section('访问密码')}
      <form class="form" method="post" action="/admin/settings/password">
        {field("新密码（至少 6 位）", '<input class="input" name="password" type="password" minlength="6" required autocomplete="new-password">')}
        {field("确认新密码", '<input class="input" name="password2" type="password" minlength="6" required autocomplete="new-password">')}
        <div class="row">
          {btn("保存密码", kind="primary")}
          {btn("支付配置", "/admin/pay", "ghost")}
        </div>
      </form>

      {_update_block()}

      {_data_block()}

      {section('系统信息')}
      <div class="kv-grid">
        {kv("数据库", f'<span class="num">{db_size / 1024:.1f} KB</span>')}
        {kv("支付网关", esc(cfg['url']) or '—')}
        {kv("交易网络", esc("、".join(cfg["trade_type_labels"])) or "—")}
        {kv("支付状态", '已启用' if cfg['enabled'] else '测试模式')}
        {kv("Bot", "FakaBot · aiogram")}
        {kv("外观", "浅色 / 深色可切换（右上角）")}
      </div>

      {section('操作日志（最近 30 条）')}
      <div class="table-wrap">
        <table class="table"><thead><tr><th>时间</th><th>动作</th><th>对象</th><th>详情</th></tr></thead>
        <tbody>{log_rows or f'<tr><td colspan="4">{empty("暂无记录")}</td></tr>'}</tbody></table>
      </div>
    </div>"""
    return web.Response(
        text=shell("settings", "设置", body, _toast(request), _paid_count()),
        content_type="text/html",
    )


async def settings_password(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    d = await request.post()
    pw = d.get("password", "")
    pw2 = d.get("password2", "")
    if pw and pw == pw2 and len(pw) >= 6:
        admin_auth.set_password(pw)
        db.log_action("admin.password", "admin", "修改访问密码", _actor(tg))
        _found("/admin/settings", "密码已更新")
    _found("/admin/settings", "两次密码不一致或长度不足 6 位", "bad")


async def settings_shop(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    d = await request.post()
    closed = "1" if d.get("closed") else "0"
    runtime.set_value("shop_closed", closed)
    db.log_action("shop.toggle", "shop", "休业" if closed == "1" else "营业", _actor(tg))
    _found("/admin/settings", "已切换为休业模式" if closed == "1" else "已恢复营业")


async def settings_limits(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    d = await request.post()
    try:
        pending = max(1, min(99, int(d.get("max_pending") or 3)))
        per_hour = max(1, min(999, int(d.get("max_hour") or 8)))
        low_stock = max(0, min(999, int(d.get("low_stock") or 0)))
    except ValueError:
        _found("/admin/settings", "风控数值不合法", "bad")
    runtime.set_many({
        "max_pending_orders": str(pending),
        "max_unpaid_per_hour": str(per_hour),
        "low_stock_threshold": str(low_stock),
    })
    db.log_action(
        "shop.limits", "shop",
        f"待付 {pending} / 每小时 {per_hour} / 库存预警 {low_stock}", _actor(tg),
    )
    _found("/admin/settings", "风控已保存")


# ---------------- 文案（bot 对外文字） ----------------

async def text_page(request: web.Request) -> web.Response:
    """欢迎语 / 帮助 / 休业横幅 / 主菜单按钮，全部可改，改完立刻生效。"""
    await _require_admin(request)
    fields = []
    for key, (label, default, hint) in wording.FIELDS.items():
        overridden = wording.is_overridden(key)
        value = esc(wording.get(key))
        name = f"text_{key}"
        if key in wording.BUTTON_KEYS:
            control = f'<input class="input" name="{name}" value="{value}">'
        else:
            h = "140px" if key == "help" else "104px"
            control = (
                f'<textarea class="textarea" name="{name}" data-text="{key}" '
                f'style="min-height:{h}">{value}</textarea>'
            )
        state = (
            '<span class="tag tag--on"><i class="tag__dot"></i>已自定义</span>'
            if overridden
            else '<span class="tag"><i class="tag__dot"></i>默认</span>'
        )
        fields.append(
            f'<div data-field="{key}">'
            + field(f"{label} {state}", control, hint)
            + "</div>"
        )

    reset_form = (
        '<form class="inline" method="post" action="/admin/text/reset"'
        ' onsubmit="return confirm(\'所有文案恢复默认？\')">'
        + btn("全部恢复默认", "", "ghost")
        + "</form>"
    )

    body = f"""
    <div class="page">
      {page_head("文案", "bot 里给买家看的文字。清空某项＝用默认，保存后立刻生效，不用重启", reset_form)}

      {section('当前效果（欢迎页）')}
      <pre class="code" id="textPreview">{esc(wording.welcome('示例昵称'))}</pre>
      <p class="field__hint" style="margin:0">
        按原样显示；<code>&lt;b&gt;</code> 这类标签在 Telegram 里会生效，
        <code>{{name}}</code> 会换成买家昵称（没昵称时连前面逗号一起去掉）。
      </p>

      {section('逐项编辑')}
      <form class="form form--wide" method="post" action="/admin/text">
        {"".join(fields)}
        <div class="row">
          {btn("保存文案", kind="primary")}
          <span class="field__hint">只改你要改的那几行，其余留着不动。</span>
        </div>
      </form>
    </div>
    <script>
    (function () {{
      var pre = document.getElementById('textPreview');
      var t = document.querySelector('[name="text_welcome_title"]');
      var b = document.querySelector('[name="text_welcome_body"]');
      if (!pre || !t || !b) return;
      var PH = '{{name}}';
      var NICK = '示例昵称';
      function render() {{
        var head = (t.value || '').replaceAll(PH, NICK);
        var tail = (b.value || '').replaceAll(PH, NICK);
        pre.textContent = (head + '\n\n' + tail).trim();
      }}
      t.addEventListener('input', render);
      b.addEventListener('input', render);
    }})();
    </script>"""
    return web.Response(
        text=shell("text", "文案", body, _toast(request), _paid_count()),
        content_type="text/html",
    )


async def text_save(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    d = await request.post()
    changed = []
    for key in wording.FIELDS:
        new = d.get(f"text_{key}")
        if new is None:
            continue
        old = wording.get(key)
        if str(new).strip() == "" and not wording.is_overridden(key):
            continue
        wording.set_value(key, str(new))
        if wording.get(key) != old:
            changed.append(key)
    db.log_action(
        "shop.text", "bot", f"改文案 {', '.join(changed) or '（无变化）'}", _actor(tg)
    )
    _found("/admin/text", f"已保存：{', '.join(changed)}" if changed else "没有改动")


async def text_reset(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    n = wording.reset_all()
    db.log_action("shop.text", "bot", f"全部恢复默认（{n} 项）", _actor(tg))
    _found("/admin/text", "全部文案已恢复默认")


# ---------------- 联系客服 ----------------

def _support_settings_form() -> str:
    span = runtime.support_hours()
    hours_val = f"{span[0]:02d}:00-{span[1]:02d}:00" if span else esc(runtime.get("support_hours", ""))
    online = runtime.support_online()
    state = (
        '<span class="tag tag--on"><i class="tag__dot"></i>在线时段内</span>'
        if online
        else '<span class="tag tag--warn"><i class="tag__dot"></i>非工作时段</span>'
    )
    return f"""
      {section(f'客服设置 {state}')}
      <form class="form form--wide" method="post" action="/admin/support/settings">
        <div class="row">{switch_field("启用「联系客服」入口", "enabled", runtime.support_enabled())}</div>
        <div class="grid2">
          {field("客服时间（24 小时制，留空＝全天）", f'<input class="input" name="hours" value="{hours_val}" placeholder="09:00-23:00">', "支持跨夜，比如 20:00-02:00。按服务器时区算。")}
          {field("外部客服（每行一个：名称|链接）", f'<textarea class="textarea textarea--mono" name="links" style="min-height:72px" placeholder="客服群|https://t.me/yourgroup&#10;备用号|https://t.me/yourbackup">{esc(runtime.get("support_links", ""))}</textarea>', "会变成客服页上的按钮，只认 http(s) 链接。")}
        </div>
        {field("常见问题（每行一个：问题|答案）", f'<textarea class="textarea" name="faq" style="min-height:120px" placeholder="eSIM 多久能用？|付款后 1 分钟内自动发到聊天里。&#10;能换设备吗？|二维码只能安装一次，换机请先联系客服补发。">{esc(runtime.get("support_faq", ""))}</textarea>', "最多显示 6 条，点一下直接在 bot 里展开答案。")}
        <div class="row">
          {btn("保存设置", kind="primary")}
          <span class="field__hint">买家发来的每一条消息都会转给管理员；在 Telegram 里 reply 那条转发消息，就回给了本人。</span>
        </div>
      </form>"""


async def support_page(request: web.Request) -> web.Response:
    await _require_admin(request)
    threads = db.support_threads(60)
    stats = db.support_stats()

    def unread_tag(n: int) -> str:
        if not n:
            return '<span class="tag"><i class="tag__dot"></i>—</span>'
        return f'<span class="tag tag--warn"><i class="tag__dot"></i>{n}</span>'

    rows = "".join(
        f"""<tr>
        <td data-label="用户"><a href="/admin/support/{tm['user_id']}">{esc(tm['first_name'] or tm['username'] or tm['tg_id'])}</a>
            <div class="cell-sub">#{tm['user_id']} · {esc(tm['username'] or '—')}</div></td>
        <td data-label="最后一条" class="clip">{esc((tm['last_body'] or '')[:60])}</td>
        <td data-label="时间">{_ts(tm['last_at'])}</td>
        <td data-label="未读">{unread_tag(tm['unread'])}</td>
        <td data-label="操作"><a class="btn btn--ghost btn--sm" href="/admin/support/{tm['user_id']}">查看</a></td>
        </tr>"""
        for tm in threads
    )
    body = f"""
    <div class="page">
      {page_head(
          "联系客服",
          f"未读 {stats['unread']} 条 · 24 小时收到 {stats['today']} 条 · {stats['threads']} 个会话",
      )}
      {_support_settings_form()}
      {section('会话')}
      <div class="table-wrap">
        <table class="table"><thead><tr><th>用户</th><th>最后一条</th><th>时间</th><th>未读</th><th>操作</th></tr></thead>
        <tbody>{rows or f'<tr><td colspan="5">{empty("还没有买家发过消息")}</td></tr>'}</tbody></table>
      </div>
    </div>"""
    return web.Response(
        text=shell("support", "联系客服", body, _toast(request), _paid_count()),
        content_type="text/html",
    )


async def support_detail_page(request: web.Request) -> web.Response:
    await _require_admin(request)
    uid = int(request.match_info["uid"])
    user = db.support_user(uid)
    if not user:
        _found("/admin/support", "找不到这个用户", "bad")
    msgs = db.support_messages_for(uid)
    bubbles = "".join(
        f"""<div class="msg msg--{esc(mm['direction'])}">
        <div class="msg__body">{esc(mm['body'] or '（空）')}</div>
        <div class="msg__meta">{_ts(mm['created_at'])} · {'买家' if mm['direction'] == 'in' else '客服'}</div>
        </div>"""
        for mm in msgs
    )
    body = f"""
    <div class="page">
      {page_head(
          f"会话 · {esc(user['first_name'] or user['username'] or user['tg_id'])}",
          f"#{uid} · TG {user['tg_id']} · {esc(user['username'] or '无用户名')}",
          btn("返回列表", "/admin/support", "ghost"),
      )}
      <div class="thread">{bubbles or empty("还没有消息")}</div>
      {section('回复')}
      <form class="form form--wide" method="post" action="/admin/support/{uid}/reply">
        {field("发给这个买家的内容", '<textarea class="textarea" name="body" style="min-height:88px" required placeholder="直接写就行，会带「客服回复」前缀发出"></textarea>')}
        <div class="row">
          {btn("发送", kind="primary")}
          <span class="field__hint">发完这里也会留一条记录；在 Telegram 里直接 reply 转发消息也能回。</span>
        </div>
      </form>
    </div>"""
    db.support_mark_read(uid)
    return web.Response(
        text=shell("support", "会话", body, _toast(request), _paid_count()),
        content_type="text/html",
    )


async def support_settings_save(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    d = await request.post()
    runtime.set_many({
        "support_enabled": "1" if d.get("enabled") else "0",
        "support_hours": (d.get("hours") or "").strip()[:20],
        "support_links": (d.get("links") or "").strip()[:2000],
        "support_faq": (d.get("faq") or "").strip()[:4000],
    })
    db.log_action(
        "support.settings", "support",
        f"启用={runtime.support_enabled()} 时间={runtime.get('support_hours')}", _actor(tg),
    )
    _found("/admin/support", "客服设置已保存")


async def support_reply_submit(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    uid = int(request.match_info["uid"])
    d = await request.post()
    body = (d.get("body") or "").strip()
    if not body:
        _found(f"/admin/support/{uid}", "内容为空", "bad")
    user = db.support_user(uid)
    if not user:
        _found("/admin/support", "找不到这个用户", "bad")
    ok = await notify.send(user["tg_id"], notify.support_reply(body))
    db.log_support(uid, user["tg_id"], "out", body, "text", by=_actor(tg))
    db.support_mark_read(uid)
    if not ok:
        _found(f"/admin/support/{uid}", "已存档，但没发出去（用户可能屏蔽了 bot）", "bad")
    _found(f"/admin/support/{uid}", "已发送")


def _update_block() -> str:
    """版本与更新：容器只负责查版本 / 排队请求，真正的 pull+build 在宿主机做。"""
    st = updater.status()
    if st["error"]:
        state = f'<span class="tag tag--warn"><i class="tag__dot"></i>检查失败</span>'
        note = f'<p class="field__hint" style="margin:0">上次检查出错：{esc(st["error"])}</p>'
    elif st["available"] is True:
        state = '<span class="tag tag--on"><i class="tag__dot"></i>有新版本</span>'
        note = ""
    elif st["available"] is False:
        state = '<span class="tag"><i class="tag__dot"></i>已是最新</span>'
        note = ""
    else:
        state = '<span class="tag"><i class="tag__dot"></i>还没查过</span>'
        note = ""

    checked = _ts(st["checked_at"]) if st["checked_at"] else "从未"
    every = f"每 {st['interval'] // 60} 分钟自动查一次"
    pending = ""
    if st["pending"]:
        at = _ts(st["pending"].get("at"))
        pending = (
            f'<p class="field__hint" style="margin:0">⏳ 已排队：{at} 由 '
            f'{esc(st["pending"].get("by") or "admin")} 发起，等宿主机守护进程执行。</p>'
        )

    return f"""
      {section('版本与更新')}
      <div class="row" style="margin:0 0 6px">{state}
        <span class="field__hint" style="margin:0">{esc(st["repo"])} · {esc(st["branch"])} 分支</span>
      </div>
      <div class="kv-grid">
        {kv("当前版本", f'<span class="num"><code>{esc(st["local_short"])}</code></span>')}
        {kv("远端版本", f'<span class="num"><code>{esc(st["remote_short"])}</code></span>')}
        {kv("最后检查", f'<span class="num">{checked}</span>')}
        {kv("构建时间", f'<span class="num">{version.build_time_text()}</span>')}
        {kv("已运行", f'<span class="num">{version.uptime_text()}</span>')}
      </div>
      {note}
      {pending}
      <div class="row">
        <form class="inline" method="post" action="/admin/update/check">{btn("检查更新")}</form>
        <form class="inline" method="post" action="/admin/update/apply"
              onsubmit="return confirm('请求更新？宿主机上的守护进程会在 5 分钟内重建容器，期间 bot 会短暂重启。')">
          {btn("立即更新", kind="primary")}
        </form>
        <span class="field__hint">{every}。容器只负责查版本和排队，真正的 git pull + docker 重建由宿主机上的
          <code>autoupdate.sh</code> 执行（把 docker 权限挂进容器等于交出宿主机 root，所以这里不碰）。</span>
      </div>"""


async def update_check(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    st = await updater.check()
    if st["error"]:
        _found("/admin/settings", f"检查失败：{st['error']}", "bad")
    if st["available"]:
        db.log_action("update.check", "system", f"发现新版本 {st['remote_short']}", _actor(tg))
        _found("/admin/settings", f"有新版本：{st['remote_short']}（当前 {st['local_short']}）")
    db.log_action("update.check", "system", "已是最新", _actor(tg))
    _found("/admin/settings", f"已是最新（{st['local_short']}）")


async def update_apply(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    res = updater.request_update(_actor(tg))
    if not res.get("ok"):
        _found("/admin/settings", f"排不上队：{res.get('error')}", "bad")
    # 顺手确认一下到底有没有新版本，免得白重建
    st = await updater.check()
    if st["available"] is False:
        updater.clear_request()
        _found("/admin/settings", "已是最新，不用更新（请求已撤销）", "bad")
    _found("/admin/settings", "已排队：宿主机守护进程看到请求就会拉代码并重建（≤5 分钟）")


def _data_block() -> str:
    """数据备份 + 日志保留。"""
    backups = db.list_backups(8)
    rows = "".join(
        f"""<tr>
        <td data-label="文件"><code>{esc(b['name'])}</code></td>
        <td data-label="大小" class="col-num">{b['size'] / 1024:.0f} KB</td>
        <td data-label="时间">{_ts(b['mtime'])}</td>
        <td data-label="操作"><a class="btn btn--ghost btn--sm" href="/admin/backup/{quote(b['name'])}">下载</a></td>
        </tr>"""
        for b in backups
    )
    return f"""
      {section('数据备份')}
      <div class="row">
        <form class="inline" method="post" action="/admin/backup">{btn("立即备份", kind="primary")}</form>
        <span class="field__hint">热备份到 <code>data/backups/</code>，默认保留最近 {runtime.backup_keep()} 份。
          <code>update.sh</code> 每次更新前也会自动备份一份。</span>
      </div>
      <div class="table-wrap">
        <table class="table"><thead><tr><th>文件</th><th class="col-num">大小</th><th>时间</th><th>操作</th></tr></thead>
        <tbody>{rows or f'<tr><td colspan="4">{empty("还没有备份，点「立即备份」生成一份")}</td></tr>'}</tbody></table>
      </div>
      <form class="row" method="post" action="/admin/settings/data">
        <div class="w-sm">
          {field("管理日志保留天数（0＝不清理）", f'<input class="input" name="log_days" type="number" min="0" max="3650" value="{runtime.log_retain_days()}">')}
        </div>
        <div class="w-sm">
          {field("备份保留份数", f'<input class="input" name="backup_keep" type="number" min="1" max="200" value="{runtime.backup_keep()}">')}
        </div>
        {btn("保存")}
      </form>"""


async def backup_create(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    res = db.backup_now(runtime.backup_keep())
    db.log_action(
        "backup.create", res["name"], f"{res['size'] / 1024:.0f} KB", _actor(tg)
    )
    tail = f"，清掉旧备份 {res['pruned']} 份" if res["pruned"] else ""
    _found("/admin/settings", f"已备份：{res['name']}（{res['size'] / 1024:.0f} KB）{tail}")


async def backup_download(request: web.Request) -> web.StreamResponse:
    await _require_admin(request)
    path = db.backup_path(request.match_info["name"])
    if path is None:
        _found("/admin/settings", "找不到这个备份文件", "bad")
    return web.FileResponse(
        path,
        headers={"Content-Disposition": f'attachment; filename="{path.name}"'},
    )


async def settings_data(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    d = await request.post()
    try:
        days = max(0, min(3650, int(d.get("log_days") or 90)))
        keep = max(1, min(200, int(d.get("backup_keep") or 14)))
    except ValueError:
        _found("/admin/settings", "数值不合法", "bad")
    runtime.set_many({"log_retain_days": str(days), "backup_keep": str(keep)})
    db.log_action("shop.data", "system", f"日志保留 {days} 天 / 备份保留 {keep} 份", _actor(tg))
    _found("/admin/settings", "数据设置已保存")


# ---------------- 环境（.env 里那些项，面板也能改） ----------------

ENV_RESTART_KEYS = ("env_bot_token", "env_proxy_url", "env_http_host", "env_http_port")


def _env_block() -> str:
    """把 .env 的几项搬进面板：能热更的存库即生效，要重启的给重启按钮。"""
    token_now = runtime.bot_token()
    token_hint = runtime.masked_token(token_now) if token_now else "未设置"

    rows = f"""
      <div class="grid2">
        {field(
            "BOT_TOKEN（留空＝不改）",
            f'<input class="input" name="bot_token" type="password" autocomplete="off" placeholder="{esc(token_hint)}">',
            f"当前 {token_hint} · 改完必须重启才会用新 token",
        )}
        {field(
            "管理员 Telegram ID",
            f'<input class="input" name="admin_tg_id" type="number" value="{runtime.admin_tg_id()}">',
            "改完立即生效。⚠️ 换成别人的 ID，你自己就进不来面板了。",
        )}
        {field(
            "Telegram 代理（留空＝直连）",
            f'<input class="input" name="proxy_url" value="{esc(runtime.proxy_url())}" placeholder="http://127.0.0.1:7890">',
            "海外 VPS 留空；改完需要重启。",
        )}
        {field(
            "监听地址",
            f'<input class="input" name="http_host" value="{esc(runtime.http_host())}">',
            "容器里一般写 0.0.0.0；改完需要重启。",
        )}
        {field(
            "监听端口",
            f'<input class="input" name="http_port" type="number" min="1" max="65535" value="{runtime.http_port()}">',
            "面板 / 回调 / 健康检查都在这个端口；改端口要同时改 docker 端口映射。",
        )}
        {field(
            "对外地址（留空＝自动识别）",
            f'<input class="input" name="base_url" value="{esc(runtime.get("env_base_url", "") or "")}" placeholder="{esc(runtime.base_url())}">',
            f"当前生效：<code>{esc(runtime.base_url())}</code>。自动识别＝用公网 IP，或用你打开面板时的那个地址；换域名了就在这填死。",
        )}
        {field(
            "自动检查更新的间隔（分钟，0＝关闭）",
            f'<input class="input" name="update_check_minutes" type="number" min="0" max="1440" value="{runtime.update_check_minutes()}">',
            "改完下一轮就按新值走，不用重启。",
        )}
      </div>"""

    info = f"""
      <div class="kv-grid">
        {kv("数据库", f'<code>{esc(DB_PATH)}</code>')}
        {kv("访问地址", f'<code>{esc(runtime.base_url())}/admin</code>')}
        {kv("运行方式", "Docker 容器" if service.in_docker() else "直接跑的进程")}
        {kv("版本", f'<code>{version.__version__}</code> · {version.short(version.local_sha())}')}
      </div>"""

    return f"""
      <h2 class="section" id="env">环境</h2>
      <form class="form form--wide" method="post" action="/admin/settings/env">
        {rows}
        <div class="row">
          {btn("保存", kind="primary")}
          {btn("保存并重启", "", attrs='name="restart" value="1"')}
          <span class="field__hint">BOT_TOKEN / 代理 / 监听地址 / 端口 改完要重启才生效 —— 直接点「保存并重启」。</span>
        </div>
      </form>
      <div class="row">
        <form class="inline" method="post" action="/admin/restart"
              onsubmit="return confirm('只重启，不改配置？')">{btn("仅重启")}</form>
        <span class="field__hint">重启 = 进程退出，靠 docker 的 <code>restart: unless-stopped</code> 拉起来；
          直接跑 python 的话需要你自己再拉一次。</span>
      </div>
      {info}"""


async def env_page(request: web.Request) -> web.Response:
    """环境配置已并入「设置」页；这里只做兼容跳转（老书签能用）。"""
    raise web.HTTPFound("/admin/settings#env")


async def env_save(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    d = await request.post()
    changed: list[str] = []

    def put(key: str, value: str, label: str) -> None:
        before = runtime.get(key, "")
        runtime.set_value(key, value)
        if runtime.get(key, "") != before:
            changed.append(label)

    token = (d.get("bot_token") or "").strip()
    if token:
        put("env_bot_token", token, "BOT_TOKEN")

    admin_raw = str(d.get("admin_tg_id") or "").strip()
    if admin_raw:
        try:
            admin_id = int(admin_raw)
        except ValueError:
            _found("/admin/settings#env", "管理员 Telegram ID 必须是数字", "bad")
        if admin_id <= 0:
            _found("/admin/settings#env", "管理员 Telegram ID 必须大于 0", "bad")
        put("env_admin_tg_id", str(admin_id), "管理员 ID")

    put("env_proxy_url", (d.get("proxy_url") or "").strip(), "代理")
    put("env_http_host", (d.get("http_host") or "").strip() or "0.0.0.0", "监听地址")
    try:
        port = int(d.get("http_port") or runtime.http_port())
    except ValueError:
        _found("/admin/settings#env", "端口必须是数字", "bad")
    if not (1 <= port <= 65535):
        _found("/admin/settings#env", "端口要在 1-65535 之间", "bad")
    put("env_http_port", str(port), "监听端口")

    try:
        minutes = max(0, min(1440, int(d.get("update_check_minutes") or 0)))
    except ValueError:
        _found("/admin/settings#env", "检查间隔必须是数字", "bad")
    put("env_update_check_minutes", str(minutes), "检查间隔")

    base_url = (d.get("base_url") or "").strip().rstrip("/")
    if base_url and not base_url.startswith(("http://", "https://")):
        _found("/admin/settings#env", "对外地址要以 http:// 或 https:// 开头（例如 https://shop.example.com）", "bad")
    if base_url:
        put("env_base_url", base_url, "对外地址")
    elif db.get_setting("env_base_url") is not None:
        runtime.reset("env_base_url")        # 清空 = 回落到 .env 的 ADMIN_BASE_URL
        changed.append("对外地址（已清空，回落 .env）")

    db.log_action("env.save", "system", "改环境：" + ("、".join(changed) or "无变化"), _actor(tg))

    if d.get("restart"):
        service.schedule_restart()
        _found("/admin/settings#env", f"已保存（{'、'.join(changed) or '无变化'}），服务正在重启，约 2 秒后回来")

    need = [k for k in ENV_RESTART_KEYS if db.get_setting(k) is not None]
    text = f"已保存：{'、'.join(changed)}" if changed else "没有改动"
    if any(x in changed for x in ("BOT_TOKEN", "代理", "监听地址", "监听端口")):
        text += " —— 这几项要重启才生效，点上面的「保存并重启」"
    _found("/admin/settings#env", text)


async def restart_submit(request: web.Request) -> web.Response:
    tg = await _require_admin(request)
    db.log_action("service.restart", "system", "面板手动重启", _actor(tg))
    service.schedule_restart()
    _found("/admin/settings#env", "正在重启，约 2 秒后回来（刷新一下）")


def setup_routes(app: web.Application) -> None:
    app.router.add_get("/admin/login", login_page)
    app.router.add_post("/admin/login", login_submit)
    app.router.add_get("/admin/logout", logout)

    app.router.add_get("/admin", overview)

    app.router.add_get("/admin/products", products_page)
    app.router.add_get("/admin/products/new", product_new_page)
    app.router.add_post("/admin/products/new", product_new_submit)
    app.router.add_get("/admin/products/{pid}/edit", product_edit_page)
    app.router.add_post("/admin/products/{pid}/edit", product_edit_submit)
    app.router.add_post("/admin/products/{pid}/toggle", product_toggle)
    app.router.add_post("/admin/products/{pid}/move", product_move)
    app.router.add_post("/admin/products/{pid}/stock", product_stock)
    app.router.add_get("/admin/products/{pid}/pool", product_pool_page)
    app.router.add_post("/admin/products/{pid}/pool/import", product_pool_import)
    app.router.add_post("/admin/products/{pid}/pool/void", product_pool_void)
    app.router.add_post("/admin/products/{pid}/pool/{iid}/delete", product_pool_delete)
    app.router.add_post("/admin/products/{pid}/delete", product_delete)

    app.router.add_get("/admin/categories", categories_page)
    app.router.add_post("/admin/categories/new", category_new)
    app.router.add_post("/admin/categories/{cid}/delete", category_delete)
    app.router.add_post("/admin/categories/{cid}/edit", category_edit)

    app.router.add_get("/admin/coupons", coupons_page)
    app.router.add_post("/admin/coupons/new", coupon_new)
    app.router.add_post("/admin/coupons/{cid}/toggle", coupon_toggle)
    app.router.add_post("/admin/coupons/{cid}/delete", coupon_delete)

    app.router.add_get("/admin/tickets", tickets_page)
    app.router.add_post("/admin/tickets/{tid}/update", ticket_update)

    app.router.add_get("/admin/text", text_page)
    app.router.add_post("/admin/text", text_save)
    app.router.add_post("/admin/text/reset", text_reset)

    app.router.add_get("/admin/support", support_page)
    app.router.add_post("/admin/support/settings", support_settings_save)
    app.router.add_get("/admin/support/{uid}", support_detail_page)
    app.router.add_post("/admin/support/{uid}/reply", support_reply_submit)

    app.router.add_post("/admin/update/check", update_check)
    app.router.add_post("/admin/update/apply", update_apply)

    app.router.add_get("/admin/env", env_page)
    app.router.add_post("/admin/settings/env", env_save)
    app.router.add_post("/admin/restart", restart_submit)

    app.router.add_post("/admin/backup", backup_create)
    app.router.add_get("/admin/backup/{name}", backup_download)
    app.router.add_post("/admin/settings/data", settings_data)

    app.router.add_get("/admin/orders", orders_page)
    app.router.add_get("/admin/orders/export", orders_export)
    app.router.add_get("/admin/orders/{oid}", order_detail_page)
    app.router.add_post("/admin/orders/{oid}/deliver", order_deliver)
    app.router.add_post("/admin/orders/{oid}/paid", order_paid)
    app.router.add_post("/admin/orders/{oid}/status", order_status)
    app.router.add_post("/admin/orders/{oid}/note", order_note)
    app.router.add_post("/admin/orders/{oid}/notify", order_notify)
    app.router.add_post("/admin/orders/{oid}/refund", order_refund)
    app.router.add_post("/admin/orders/{oid}/delete", order_delete)

    app.router.add_get("/admin/users", users_page)
    app.router.add_get("/admin/users/{uid}", user_detail_page)
    app.router.add_post("/admin/users/{uid}/ban", user_ban)

    app.router.add_get("/admin/pay", pay_page)
    app.router.add_post("/admin/pay/save", pay_save)
    app.router.add_post("/admin/pay/test", pay_test)

    app.router.add_get("/admin/settings", settings_page)
    app.router.add_post("/admin/settings/password", settings_password)
    app.router.add_post("/admin/settings/shop", settings_shop)
    app.router.add_post("/admin/settings/limits", settings_limits)
