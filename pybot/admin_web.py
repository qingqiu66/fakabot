"""管理后台 Web 页面（aiohttp）。

双因子登录：/admin 链接 token（短随机串，DB）+ 密码（scrypt）。
会话：短随机 token（cookie）+ ML-DSA 签名存 DB。
面板：概览 / 商品 / 订单 / 用户，可直接操作数据。
UI：液态玻璃 + 胶囊导航 + 移动端底部标签栏（ui-interaction-spec）。
"""
from aiohttp import web

import admin_auth
import db
from config import ADMIN_TG_ID, ADMIN_TOKEN_TTL_HOURS
from text import esc

COOKIE_NAME = "fakabot_admin"

NAV = [
    ("overview", "概览", "/admin", "M3 13h8V3H3v10zm0 8h8v-6H3v6zm10 0h8V11h-8v10zm0-18v6h8V3h-8z"),
    ("products", "商品", "/admin/products", "M20 6h-2.18c.11-.31.18-.65.18-1a2.996 2.996 0 0 0-5.5-1.65l-.5.67-.5-.68C10.96 2.54 10.05 2 9 2 7.34 2 6 3.34 6 5c0 .35.07.69.18 1H4c-1.11 0-1.99.89-1.99 2L2 19c0 1.11.89 2 2 2h16c1.11 0 2-.89 2-2V8c0-1.11-.89-2-2-2zm-5-2c.55 0 1 .45 1 1s-.45 1-1 1-1-.45-1-1 .45-1 1-1zM9 4c.55 0 1 .45 1 1s-.45 1-1 1-1-.45-1-1 .45-1 1-1zm11 15H4v-2h16v2zm0-5H4V8h5.08L7 10.83 8.62 12 11 8.76l1-1.36 1 1.36L15.38 12 17 10.83 14.92 8H20v6z"),
    ("orders", "订单", "/admin/orders", "M19 3H5c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h14c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2zm-7 14H7v-2h5v2zm4-4H7v-2h9v2zm0-4H7V7h9v2z"),
    ("users", "用户", "/admin/users", "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zm0 2c-3.33 0-6 1.34-6 3v1h12v-1c0-1.66-2.67-3-6-3z"),
]

STATUS_LABEL = {
    "pending": "⏳ 待支付",
    "paid": "💳 已支付",
    "delivered": "✅ 已发货",
    "expired": "⌛ 已过期",
    "refunded": "↩️ 已退款",
    "cancelled": "❌ 已取消",
}

STYLE = """
.panel{padding:20px 22px}
.panel h2{margin:0 0 4px;font-size:22px;font-weight:600;letter-spacing:-.01em}
.panel .sub{margin:0 0 18px;font-size:12px;color:var(--ink-3)}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-bottom:22px}
.kpi{padding:14px 16px;border-radius:12px}
.kpi .v{font-size:44px;font-weight:600;font-variant-numeric:tabular-nums;line-height:1.1}
.kpi .k{font-size:12px;color:var(--ink-3);margin-top:4px}
.table{width:100%;border-collapse:collapse}
.table th,.table td{text-align:left;padding:10px 12px;font-size:15px;border-bottom:1px solid var(--line)}
.table th{color:var(--ink-3);font-weight:500;font-size:12px}
.table tr:last-child td{border-bottom:0}
.num{font-variant-numeric:tabular-nums}
.tag{display:inline-block;padding:2px 8px;border-radius:6px;font-size:12px;background:var(--surface-2);color:var(--ink-2)}
.tag--on{background:color-mix(in oklab,var(--accent) 14%,transparent);color:var(--accent)}
.rowbtn{height:28px;padding:0 10px;border:0;border-radius:8px;background:color-mix(in oklab,var(--ink) 7%,transparent);color:var(--ink);font:inherit;font-size:12px;cursor:pointer}
.rowbtn:hover{background:color-mix(in oklab,var(--ink) 12%,transparent)}
.rowbtn:active{transform:scale(.96)}
.rowbtn--danger{color:#e2554f}
.rowbtn--danger:hover{background:color-mix(in oklab,#e2554f 12%,transparent)}
[data-theme="dark"]{--fw-body:350}
/* R7 暗色字重降一档（亮字在暗底会因光晕显得更粗） */
[data-theme="dark"] .panel h2,[data-theme="dark"] .kpi .v{font-weight:500}
[data-theme="dark"] .table th{font-weight:400}
.field{display:flex;align-items:center;gap:6px}
.field input{width:88px;height:30px;padding:0 8px;border:0;border-radius:8px;background:var(--surface-2);color:var(--ink);font:inherit;font-size:12px;appearance:none}
.field input:focus{outline:2px solid var(--accent);outline-offset:1px}
.tabbar{display:none}
@media (max-width:860px){
  .app{padding-bottom:96px}
  .panel{padding:14px}
  .table thead{display:none}
  .table,.table tbody,.table tr,.table td{display:block;width:100%}
  .table tr{padding:12px;margin-bottom:10px;border-radius:12px;background:color-mix(in oklab,var(--surface-2) 70%,transparent)}
  .table td{border:0;padding:3px 0;display:flex;align-items:center;justify-content:space-between;gap:12px}
  .table td::before{content:attr(data-label);color:var(--ink-3);font-size:12px;flex:none}
  .table td:empty{display:none}
  .tabbar{display:flex;position:fixed;left:12px;right:12px;bottom:calc(10px + env(safe-area-inset-bottom));height:62px;padding:5px;border-radius:999px;z-index:40;align-items:stretch;justify-content:space-around;background:color-mix(in oklab,var(--surface) 62%,transparent);-webkit-backdrop-filter:blur(20px) saturate(1.6);backdrop-filter:blur(20px) saturate(1.6);box-shadow:inset 0 1px 0 rgba(255,255,255,.6),inset 0 0 0 1px var(--line-2),0 12px 30px rgba(20,19,18,.18)}
  .tabbar a{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:2px;border-radius:999px;color:var(--ink-2);text-decoration:none;font-size:12px}
  .tabbar a svg{width:20px;height:20px}
  .tabbar a.is-active{color:var(--ink);background:color-mix(in oklab,var(--ink) 9%,transparent)}
}
"""


def _rail(active: str) -> str:
    items = "".join(
        f'<a class="rail__item{" is-active" if key == active else ""}" href="{href}" data-label="{label}">'
        f'<svg class="ico" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="{path}"/></svg>'
        f'<span class="rail__label">{label}</span></a>'
        for key, label, href, path in NAV
    )
    return f"""
    <aside class="rail lg" id="rail">
      <a class="rail__brand" href="/admin" aria-label="FakaBot 管理后台">
        <span class="brand__mark">🛠</span>
        <span class="rail__name">FakaBot</span>
      </a>
      <nav class="rail__nav">{items}</nav>
      <button class="rail__toggle" aria-label="展开导航" aria-expanded="false">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M9 18l6-6-6-6"/></svg>
        <span class="rail__label">展开</span>
      </button>
    </aside>"""


def _tabbar(active: str) -> str:
    items = "".join(
        f'<a href="{href}" class="{" is-active" if key == active else ""}">'
        f'<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="{path}"/></svg>'
        f"<span>{label}</span></a>"
        for key, label, href, path in NAV
    )
    return f'<nav class="tabbar" id="tabbar">{items}</nav>'


def shell(active: str, title: str, content: str) -> str:
    return f"""<!doctype html>
<html lang="zh-CN" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>{esc(title)} · FakaBot 管理</title>
<link rel="stylesheet" href="/static/tokens.css">
<link rel="stylesheet" href="/static/liquid.css">
<link rel="stylesheet" href="/static/rail.css">
<style>{STYLE}</style>
</head>
<body>
<div class="backdrop" aria-hidden="true"><i class="blob blob--a"></i><i class="blob blob--b"></i></div>
<div class="app">
  {_rail(active)}
  <header class="top"><div class="top__tools lg">
    <a class="btn btn--ghost" href="/admin/logout">退出</a>
  </div></header>
  <section class="glass panel lg lg--refr">{content}</section>
</div>
{_tabbar(active)}
<script src="/static/liquid.js" defer></script>
<script src="/static/rail.js" defer></script>
</body></html>"""


async def _session_tg_id(request: web.Request) -> int | None:
    cookie = request.cookies.get(COOKIE_NAME)
    if not cookie:
        return None
    return admin_auth.verify_session(cookie)


async def _require_admin(request: web.Request) -> int:
    tg_id = await _session_tg_id(request)
    if tg_id != ADMIN_TG_ID:
        raise web.HTTPFound("/admin/login")
    return tg_id


# ---------------- 登录 ----------------

async def login_page(request: web.Request) -> web.Response:
    token = request.query.get("token", "")
    tg_id = admin_auth.verify_link_token(token) if token else None
    if tg_id is None or tg_id != ADMIN_TG_ID:
        return web.Response(
            text=shell(
                "",
                "管理后台",
                '<h2>链接无效或已过期</h2><p class="sub">请回 Telegram 使用 /admin 重新生成链接。</p>',
            ),
            content_type="text/html",
            status=400,
        )
    body = f"""
    <h2>管理后台登录</h2>
    <p class="sub">Telegram 管理员身份已验证，请输入访问密码</p>
    <form method="post" action="/admin/login" class="login-form">
      <input type="hidden" name="token" value="{esc(token)}">
      <label class="field-label">访问密码</label>
      <input type="password" name="password" autofocus autocomplete="current-password">
      <button class="btn btn--primary" type="submit">登录</button>
    </form>"""
    style = """
    .login-form{max-width:340px;margin:40px auto 0}
    .login-form input{width:100%;height:44px;padding:0 14px;margin:8px 0 16px;border:0;border-radius:10px;background:var(--surface-2);color:var(--ink);font:inherit;appearance:none}
    .login-form input:focus{outline:2px solid var(--accent);outline-offset:2px}
    .field-label{font-size:12px;color:var(--ink-3)}
    .btn--primary{width:100%;justify-content:center}
    """
    return web.Response(
        text=shell("", "登录", f"<style>{style}</style>{body}"),
        content_type="text/html",
    )


async def login_submit(request: web.Request) -> web.Response:
    data = await request.post()
    token = data.get("token", "")
    password = data.get("password", "")
    tg_id = admin_auth.verify_link_token(token) if token else None
    if tg_id is None or tg_id != ADMIN_TG_ID:
        raise web.HTTPFound("/admin/login")
    if not admin_auth.verify_password(password):
        return web.Response(
            text=shell(
                "",
                "管理后台",
                '<h2>密码错误</h2><p class="sub"><a href="javascript:history.back()">返回重试</a></p>',
            ),
            content_type="text/html",
            status=401,
        )
    resp = web.HTTPFound("/admin")
    resp.set_cookie(
        COOKIE_NAME,
        admin_auth.make_session(tg_id),
        max_age=ADMIN_TOKEN_TTL_HOURS * 3600,
        httponly=True,
        samesite="Lax",
    )
    return resp


async def logout(request: web.Request) -> web.Response:
    resp = web.HTTPFound("/admin/login")
    resp.del_cookie(COOKIE_NAME)
    return resp


# ---------------- 概览 ----------------

async def overview(request: web.Request) -> web.Response:
    await _require_admin(request)
    s = db.count_stats()
    orders = db.list_orders_all(10)
    rows = "".join(
        f"<tr><td data-label='订单号'>{esc(o['order_no'])}</td>"
        f"<td data-label='商品'>{esc(o['product_name'])}</td>"
        f"<td data-label='数量'>{o['qty']}</td>"
        f"<td data-label='金额'>${o['amount']:.2f}</td>"
        f"<td data-label='状态'>{STATUS_LABEL.get(o['status'], esc(o['status']))}</td></tr>"
        for o in orders
    )
    content = f"""
    <h2>概览</h2>
    <p class="sub">FakaBot 运营数据总览</p>
    <div class="kpis">
      <div class="kpi lg-frost"><div class="v num">{s['users']}</div><div class="k">用户</div></div>
      <div class="kpi lg-frost"><div class="v num">{s['products']}</div><div class="k">上架商品</div></div>
      <div class="kpi lg-frost"><div class="v num">{s['orders']}</div><div class="k">订单</div></div>
      <div class="kpi lg-frost"><div class="v num">${s['revenue']:.2f}</div><div class="k">已收金额</div></div>
    </div>
    <h2 style="font-size:15px;font-weight:600;margin-bottom:10px">最近订单</h2>
    <table class="table"><thead><tr><th>订单号</th><th>商品</th><th>数量</th><th>金额</th><th>状态</th></tr></thead>
    <tbody>{rows or '<tr><td colspan="5">暂无订单</td></tr>'}</tbody></table>"""
    return web.Response(text=shell("overview", "概览", content), content_type="text/html")


# ---------------- 商品 ----------------

async def products_page(request: web.Request) -> web.Response:
    await _require_admin(request)
    products = db.list_all_products()
    rows = "".join(
        f"""<tr>
        <td data-label="ID">{p['id']}</td>
        <td data-label="名称">{esc(p['name'])}</td>
        <td data-label="价格">
          <form class="field" method="post" action="/admin/products/{p['id']}/save" style="display:inline-flex">
            <input type="number" step="0.01" name="price" value="{p['price']:.2f}" aria-label="价格">
            <input type="number" name="stock" value="{p['stock']}" aria-label="库存">
            <button class="rowbtn" type="submit">存</button>
          </form>
        </td>
        <td data-label="状态"><span class="tag{' tag--on' if p['active'] else ''}">{'上架' if p['active'] else '下架'}</span></td>
        <td data-label="操作">
          <form method="post" action="/admin/products/{p['id']}/toggle" style="display:inline">
            <button class="rowbtn{' rowbtn--danger' if p['active'] else ''}" type="submit">{'下架' if p['active'] else '上架'}</button>
          </form>
        </td>
        </tr>"""
        for p in products
    )
    content = f"""
    <h2>商品</h2>
    <p class="sub">改价格/库存后点「存」；上下架即时生效</p>
    <table class="table"><thead><tr><th>ID</th><th>名称</th><th>价格 / 库存</th><th>状态</th><th>操作</th></tr></thead>
    <tbody>{rows or '<tr><td colspan="5">暂无商品</td></tr>'}</tbody></table>"""
    return web.Response(text=shell("products", "商品", content), content_type="text/html")


async def product_toggle(request: web.Request) -> web.Response:
    await _require_admin(request)
    pid = int(request.match_info["pid"])
    p = db.get_product(pid)
    if p:
        db.update_product(pid, active=0 if p["active"] else 1)
    raise web.HTTPFound("/admin/products")


async def product_save(request: web.Request) -> web.Response:
    await _require_admin(request)
    pid = int(request.match_info["pid"])
    data = await request.post()
    try:
        price = float(data.get("price", ""))
        stock = int(data.get("stock", ""))
    except (TypeError, ValueError):
        raise web.HTTPFound("/admin/products")
    db.update_product(pid, price=round(price, 2), stock=max(0, stock))
    raise web.HTTPFound("/admin/products")


# ---------------- 订单 ----------------

async def orders_page(request: web.Request) -> web.Response:
    await _require_admin(request)
    orders = db.list_orders_all(50)
    rows = "".join(
        f"""<tr>
        <td data-label="订单号">{esc(o['order_no'])}</td>
        <td data-label="商品">{esc(o['product_name'])}</td>
        <td data-label="金额">${o['amount']:.2f}</td>
        <td data-label="状态">{STATUS_LABEL.get(o['status'], esc(o['status']))}</td>
        <td data-label="操作">
          {f'<form method="post" action="/admin/orders/{o["id"]}/deliver" style="display:inline"><button class="rowbtn" type="submit">发货</button></form>' if o['status'] == 'paid' else ''}
          {f'<form method="post" action="/admin/orders/{o["id"]}/refund" style="display:inline"><button class="rowbtn rowbtn--danger" type="submit">退款</button></form>' if o['status'] in ('paid', 'delivered') else ''}
        </td>
        </tr>"""
        for o in orders
    )
    content = f"""
    <h2>订单</h2>
    <p class="sub">已支付可发货，已支付/已发货可退款</p>
    <table class="table"><thead><tr><th>订单号</th><th>商品</th><th>金额</th><th>状态</th><th>操作</th></tr></thead>
    <tbody>{rows or '<tr><td colspan="5">暂无订单</td></tr>'}</tbody></table>"""
    return web.Response(text=shell("orders", "订单", content), content_type="text/html")


async def order_deliver(request: web.Request) -> web.Response:
    await _require_admin(request)
    oid = int(request.match_info["oid"])
    order = db.get_order(oid)
    if order and order["status"] == "paid":
        db.update_order_status(oid, "delivered")
    raise web.HTTPFound("/admin/orders")


async def order_refund(request: web.Request) -> web.Response:
    await _require_admin(request)
    oid = int(request.match_info["oid"])
    order = db.get_order(oid)
    if order and order["status"] in ("paid", "delivered"):
        db.update_order_status(oid, "refunded")
    raise web.HTTPFound("/admin/orders")


# ---------------- 用户 ----------------

async def users_page(request: web.Request) -> web.Response:
    await _require_admin(request)
    users = db.list_users(50)
    rows = "".join(
        f"<tr><td data-label='ID'>{u['id']}</td>"
        f"<td data-label='TG ID'>{u['tg_id']}</td>"
        f"<td data-label='用户名'>{esc(u['username'] or '-')}</td>"
        f"<td data-label='昵称'>{esc(u['first_name'] or '-')}</td></tr>"
        for u in users
    )
    content = f"""
    <h2>用户</h2>
    <p class="sub">最近 50 位用户</p>
    <table class="table"><thead><tr><th>ID</th><th>TG ID</th><th>用户名</th><th>昵称</th></tr></thead>
    <tbody>{rows or '<tr><td colspan="4">暂无用户</td></tr>'}</tbody></table>"""
    return web.Response(text=shell("users", "用户", content), content_type="text/html")


def setup_routes(app: web.Application) -> None:
    app.router.add_get("/admin/login", login_page)
    app.router.add_post("/admin/login", login_submit)
    app.router.add_get("/admin", overview)
    app.router.add_get("/admin/products", products_page)
    app.router.add_post("/admin/products/{pid}/toggle", product_toggle)
    app.router.add_post("/admin/products/{pid}/save", product_save)
    app.router.add_get("/admin/orders", orders_page)
    app.router.add_post("/admin/orders/{oid}/deliver", order_deliver)
    app.router.add_post("/admin/orders/{oid}/refund", order_refund)
    app.router.add_get("/admin/users", users_page)
    app.router.add_get("/admin/logout", logout)
