"""管理后台 Web 页面（aiohttp）。

双因子登录：/admin 链接 token（短随机串，DB）+ 密码（scrypt）。
会话：短随机 token（cookie）+ ML-DSA 签名存 DB。
面板：概览 / 商品 / 订单 / 用户 / 设置，可直接操作数据。
UI：液态玻璃 + 胶囊导航 + 移动端底部标签栏（ui-interaction-spec）。
"""
import os

from aiohttp import web

import admin_auth
import db
from config import (
    ADMIN_TG_ID,
    ADMIN_TOKEN_TTL_HOURS,
    DB_PATH,
    EPUSDT_URL,
    PAYMENT_ENABLED,
    TRADE_TYPE,
)
from text import esc

COOKIE_NAME = "fakabot_admin"

NAV = [
    ("overview", "概览", "/admin", "M3 13h8V3H3v10zm0 8h8v-6H3v6zm10 0h8V11h-8v10zm0-18v6h8V3h-8z"),
    ("products", "商品", "/admin/products", "M20 6h-2.18c.11-.31.18-.65.18-1a2.996 2.996 0 0 0-5.5-1.65l-.5.67-.5-.68C10.96 2.54 10.05 2 9 2 7.34 2 6 3.34 6 5c0 .35.07.69.18 1H4c-1.11 0-1.99.89-1.99 2L2 19c0 1.11.89 2 2 2h16c1.11 0 2-.89 2-2V8c0-1.11-.89-2-2-2zm-5-2c.55 0 1 .45 1 1s-.45 1-1 1-1-.45-1-1 .45-1 1-1zM9 4c.55 0 1 .45 1 1s-.45 1-1 1-1-.45-1-1 .45-1 1-1zm11 15H4v-2h16v2zm0-5H4V8h5.08L7 10.83 8.62 12 11 8.76l1-1.36 1 1.36L15.38 12 17 10.83 14.92 8H20v6z"),
    ("orders", "订单", "/admin/orders", "M19 3H5c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h14c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2zm-7 14H7v-2h5v2zm4-4H7v-2h9v2zm0-4H7V7h9v2z"),
    ("users", "用户", "/admin/users", "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zm0 2c-3.33 0-6 1.34-6 3v1h12v-1c0-1.66-2.67-3-6-3z"),
    ("settings", "设置", "/admin/settings", "M19.14 12.94c.04-.3.06-.61.06-.94 0-.32-.02-.64-.07-.94l2.03-1.58a.49.49 0 0 0 .12-.61l-1.92-3.32a.488.488 0 0 0-.59-.22l-2.39.96c-.5-.38-1.03-.7-1.62-.94l-.36-2.54a.484.484 0 0 0-.48-.41h-3.84c-.24 0-.43.17-.47.41l-.36 2.54c-.59.24-1.13.57-1.62.94l-2.39-.96c-.22-.08-.47 0-.59.22L2.74 8.87c-.12.21-.08.47.12.61l2.03 1.58c-.05.3-.09.63-.09.94s.02.64.07.94l-2.03 1.58a.49.49 0 0 0-.12.61l1.92 3.32c.12.22.37.29.59.22l2.39-.96c.5.38 1.03.7 1.62.94l.36 2.54c.05.24.24.41.48.41h3.84c.24 0 .44-.17.47-.41l.36-2.54c.59-.24 1.13-.56 1.62-.94l2.39.96c.22.08.47 0 .59-.22l1.92-3.32c.12-.22.07-.47-.12-.61l-2.01-1.58zM12 15.6c-1.98 0-3.6-1.62-3.6-3.6s1.62-3.6 3.6-3.6 3.6 1.62 3.6 3.6-1.62 3.6-3.6 3.6z"),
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
.kpi--warn .v{color:var(--accent)}
.trendwrap{padding:12px 8px 4px;border-radius:12px;margin-bottom:4px}
.trend{width:100%;height:120px;display:block}
.table{width:100%;border-collapse:collapse}
.table th,.table td{text-align:left;padding:10px 12px;font-size:15px;border-bottom:1px solid var(--line);vertical-align:middle}
.table th{color:var(--ink-3);font-weight:500;font-size:12px}
.table tr:last-child td{border-bottom:0}
.num{font-variant-numeric:tabular-nums}
.tag{display:inline-block;padding:2px 8px;border-radius:6px;font-size:12px;background:var(--surface-2);color:var(--ink-2)}
.tag--on{background:color-mix(in oklab,var(--accent) 14%,transparent);color:var(--accent)}
.rowbtn{height:28px;padding:0 10px;border:0;border-radius:8px;background:color-mix(in oklab,var(--ink) 7%,transparent);color:var(--ink);font:inherit;font-size:12px;cursor:pointer;text-decoration:none;display:inline-flex;align-items:center}
.rowbtn:hover{background:color-mix(in oklab,var(--ink) 12%,transparent)}
.rowbtn:active{transform:scale(.96)}
.rowbtn--danger{color:#e2554f}
.rowbtn--danger:hover{background:color-mix(in oklab,#e2554f 12%,transparent)}
.inline{display:inline}
.toolbar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:16px}
.toolbar form{display:flex;gap:6px;align-items:center}
.input{height:34px;padding:0 10px;border:0;border-radius:8px;background:var(--surface-2);color:var(--ink);font:inherit;font-size:15px;appearance:none}
.input:focus{outline:2px solid var(--accent);outline-offset:1px}
.select{height:34px;padding:0 8px;border:0;border-radius:8px;background:var(--surface-2);color:var(--ink);font:inherit;font-size:15px}
.btn{display:inline-flex;align-items:center;gap:6px;height:34px;padding:0 14px;border:0;border-radius:8px;background:var(--surface-2);color:var(--ink);font:inherit;font-size:15px;cursor:pointer;text-decoration:none}
.btn:active{transform:scale(.96)}
.btn--primary{background:var(--accent);color:var(--accent-ink)}
.btn--primary:hover{filter:brightness(1.06)}
.form{max-width:640px}
.form-row{display:flex;flex-direction:column;gap:6px;margin-bottom:14px}
.form-row label{font-size:12px;color:var(--ink-3)}
.form-grid{display:grid;grid-template-columns:1fr 1fr;gap:0 16px}
.form-actions{display:flex;gap:10px;margin-top:8px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}
.mini{padding:14px;border-radius:12px}
.mini b{font-size:15px;font-weight:600}
.mini p{margin:6px 0 0;font-size:12px;color:var(--ink-3)}
.tabbar{display:none}
[data-theme="dark"]{--fw-body:350}
[data-theme="dark"] .panel h2,[data-theme="dark"] .kpi .v{font-weight:500}
[data-theme="dark"] .table th{font-weight:400}
@media (max-width:860px){
  .app{padding-bottom:110px}
  .panel{padding:14px}
  .form-grid{grid-template-columns:1fr}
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


def _trend_svg(data) -> str:
    """近 N 天订单趋势折线（无坐标轴，迷你图）。"""
    values = [d["orders"] for d in data]
    mx = max(values) or 1
    w, h = 600, 120
    n = len(values)
    pts = []
    for i, v in enumerate(values):
        x = 10 + i * (w - 20) / max(1, n - 1)
        y = h - 12 - (v / mx) * (h - 34)
        pts.append(f"{x:.1f},{y:.1f}")
    path = "M " + " L ".join(pts)
    return (
        f'<div class="trendwrap lg-frost"><svg viewBox="0 0 {w} {h}" class="trend" '
        f'preserveAspectRatio="none" role="img" aria-label="近 {n} 天订单趋势">'
        f'<path d="{path}" fill="none" stroke="var(--accent)" stroke-width="2" '
        f'stroke-linejoin="round" stroke-linecap="round"/></svg></div>'
    )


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
      <button class="btn btn--primary" type="submit" style="width:100%;justify-content:center">登录</button>
    </form>"""
    style = """
    .login-form{max-width:340px;margin:40px auto 0}
    .login-form input{width:100%;height:44px;padding:0 14px;margin:8px 0 16px;border:0;border-radius:10px;background:var(--surface-2);color:var(--ink);font:inherit;appearance:none}
    .login-form input:focus{outline:2px solid var(--accent);outline-offset:2px}
    .field-label{font-size:12px;color:var(--ink-3)}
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
    t = db.today_stats()
    trend = db.daily_stats(14)
    orders = db.list_orders_all(10)
    rows = "".join(
        f"<tr><td data-label='订单号'>{esc(o['order_no'])}</td>"
        f"<td data-label='商品'>{esc(o['product_name'])}</td>"
        f"<td data-label='数量'>{o['qty']}</td>"
        f"<td data-label='金额' class='num'>${o['amount']:.2f}</td>"
        f"<td data-label='状态'>{STATUS_LABEL.get(o['status'], esc(o['status']))}</td>"
        f"<td data-label='操作'><a class='rowbtn' href='/admin/orders/{o['id']}'>查看</a></td></tr>"
        for o in orders
    )
    pending_card = (
        f'<div class="kpi lg-frost kpi--warn"><div class="v num">{t["pending"]}</div><div class="k">待发货</div></div>'
        if t["pending"]
        else ""
    )
    content = f"""
    <h2>概览</h2>
    <p class="sub">FakaBot 运营数据总览</p>
    <div class="kpis">
      <div class="kpi lg-frost"><div class="v num">{s['users']}</div><div class="k">用户</div></div>
      <div class="kpi lg-frost"><div class="v num">{s['products']}</div><div class="k">上架商品</div></div>
      <div class="kpi lg-frost"><div class="v num">{s['orders']}</div><div class="k">总订单</div></div>
      <div class="kpi lg-frost"><div class="v num">${s['revenue']:.2f}</div><div class="k">总收入</div></div>
      <div class="kpi lg-frost"><div class="v num">{t['orders']}</div><div class="k">今日订单</div></div>
      <div class="kpi lg-frost"><div class="v num">${t['revenue']:.2f}</div><div class="k">今日收入</div></div>
      {pending_card}
    </div>
    <h2 style="font-size:15px;font-weight:600;margin-bottom:10px">近 14 天订单趋势</h2>
    {_trend_svg(trend)}
    <h2 style="font-size:15px;font-weight:600;margin:20px 0 10px">最近订单</h2>
    <table class="table"><thead><tr><th>订单号</th><th>商品</th><th>数量</th><th>金额</th><th>状态</th><th>操作</th></tr></thead>
    <tbody>{rows or '<tr><td colspan="6">暂无订单</td></tr>'}</tbody></table>"""
    return web.Response(text=shell("overview", "概览", content), content_type="text/html")


# ---------------- 商品 ----------------

async def products_page(request: web.Request) -> web.Response:
    await _require_admin(request)
    products = db.list_all_products()
    cats = {c["id"]: c["name"] for c in db.list_categories()}
    rows = "".join(
        f"""<tr>
        <td data-label="ID">{p['id']}</td>
        <td data-label="名称">{esc(p['name'])}</td>
        <td data-label="分类">{esc(cats.get(p['category_id'], '-'))}</td>
        <td data-label="价格" class="num">${p['price']:.2f}</td>
        <td data-label="库存" class="num">{p['stock']}</td>
        <td data-label="状态"><span class="tag{' tag--on' if p['active'] else ''}">{'上架' if p['active'] else '下架'}</span></td>
        <td data-label="操作">
          <a class="rowbtn" href="/admin/products/{p['id']}/edit">编辑</a>
          <form class="inline" method="post" action="/admin/products/{p['id']}/toggle">
            <button class="rowbtn" type="submit">{'下架' if p['active'] else '上架'}</button>
          </form>
          <form class="inline" method="post" action="/admin/products/{p['id']}/delete"
                onsubmit="return confirm('确定删除该商品？')">
            <button class="rowbtn rowbtn--danger" type="submit">删除</button>
          </form>
        </td>
        </tr>"""
        for p in products
    )
    content = f"""
    <h2>商品</h2>
    <p class="sub">新增 / 编辑 / 上下架 / 删除，分类可单独管理</p>
    <div class="toolbar">
      <a class="btn btn--primary" href="/admin/products/new">＋ 新增商品</a>
      <a class="btn" href="/admin/categories">管理分类</a>
    </div>
    <table class="table"><thead><tr><th>ID</th><th>名称</th><th>分类</th><th>价格</th><th>库存</th><th>状态</th><th>操作</th></tr></thead>
    <tbody>{rows or '<tr><td colspan="7">暂无商品</td></tr>'}</tbody></table>"""
    return web.Response(text=shell("products", "商品", content), content_type="text/html")


def _product_form(p, cats, action: str, title: str) -> str:
    flow = "" if p is None or p["flow_gb"] is None else p["flow_gb"]
    cat_opts = "".join(
        f'<option value="{c["id"]}"{" selected" if p and p["category_id"] == c["id"] else ""}>{esc(c["name"])}</option>'
        for c in cats
    )
    name = esc(p["name"]) if p else ""
    desc = esc(p["description"]) if p else ""
    days = p["days"] if p else 30
    price = f"{p['price']:.2f}" if p else "1.00"
    stock = p["stock"] if p else 100
    active = "checked" if (p is None or p["active"]) else ""
    return f"""
    <h2>{title}</h2>
    <form class="form" method="post" action="{action}">
      <div class="form-row"><label>名称</label><input class="input" name="name" value="{name}" required></div>
      <div class="form-row"><label>描述</label><input class="input" name="description" value="{desc}"></div>
      <div class="form-grid">
        <div class="form-row"><label>分类</label><select class="select" name="category_id">{cat_opts}</select></div>
        <div class="form-row"><label>流量 GB（留空=无限）</label><input class="input" name="flow_gb" type="number" step="0.1" value="{flow}"></div>
        <div class="form-row"><label>有效期（天）</label><input class="input" name="days" type="number" value="{days}" required></div>
        <div class="form-row"><label>价格（USD）</label><input class="input" name="price" type="number" step="0.01" value="{price}" required></div>
        <div class="form-row"><label>库存</label><input class="input" name="stock" type="number" value="{stock}" required></div>
        <div class="form-row"><label>上架</label><label><input type="checkbox" name="active" value="1" {active}> 启用</label></div>
      </div>
      <div class="form-actions">
        <button class="btn btn--primary" type="submit">保存</button>
        <a class="btn" href="/admin/products">取消</a>
      </div>
    </form>"""


async def product_new_page(request: web.Request) -> web.Response:
    await _require_admin(request)
    cats = db.list_categories()
    content = _product_form(None, cats, "/admin/products/new", "新增商品")
    return web.Response(text=shell("products", "新增商品", content), content_type="text/html")


async def product_new_submit(request: web.Request) -> web.Response:
    await _require_admin(request)
    d = await request.post()
    try:
        flow = float(d["flow_gb"]) if d.get("flow_gb") else None
        db.create_product(
            int(d["category_id"]), d["name"], d.get("description", ""),
            flow, int(d["days"]), round(float(d["price"]), 2),
            max(0, int(d["stock"])), 1 if d.get("active") else 0,
        )
    except (KeyError, ValueError, TypeError):
        pass
    raise web.HTTPFound("/admin/products")


async def product_edit_page(request: web.Request) -> web.Response:
    await _require_admin(request)
    p = db.get_product(int(request.match_info["pid"]))
    if not p:
        raise web.HTTPFound("/admin/products")
    cats = db.list_categories()
    content = _product_form(p, cats, f"/admin/products/{p['id']}/edit", "编辑商品")
    return web.Response(text=shell("products", "编辑商品", content), content_type="text/html")


async def product_edit_submit(request: web.Request) -> web.Response:
    await _require_admin(request)
    pid = int(request.match_info["pid"])
    d = await request.post()
    try:
        flow = float(d["flow_gb"]) if d.get("flow_gb") else None
        db.update_product(
            pid,
            name=d.get("name"), description=d.get("description", ""),
            category_id=int(d["category_id"]), flow_gb=flow,
            days=int(d["days"]), price=round(float(d["price"]), 2),
            stock=max(0, int(d["stock"])),
            active=1 if d.get("active") else 0,
        )
    except (KeyError, ValueError, TypeError):
        pass
    raise web.HTTPFound("/admin/products")


async def product_toggle(request: web.Request) -> web.Response:
    await _require_admin(request)
    pid = int(request.match_info["pid"])
    p = db.get_product(pid)
    if p:
        db.update_product(pid, active=0 if p["active"] else 1)
    raise web.HTTPFound("/admin/products")


async def product_delete(request: web.Request) -> web.Response:
    await _require_admin(request)
    db.delete_product(int(request.match_info["pid"]))
    raise web.HTTPFound("/admin/products")


# ---------------- 分类 ----------------

async def categories_page(request: web.Request) -> web.Response:
    await _require_admin(request)
    cats = db.list_categories()
    rows = "".join(
        f"<tr><td data-label='ID'>{c['id']}</td>"
        f"<td data-label='名称'>{esc(c['name'])}</td>"
        f"<td data-label='排序'>{c['sort']}</td>"
        f"<td data-label='操作'><form class='inline' method='post' action='/admin/categories/{c['id']}/delete'>"
        f"<button class='rowbtn rowbtn--danger' type='submit'>删除</button></form></td></tr>"
        for c in cats
    )
    content = f"""
    <h2>分类</h2>
    <p class="sub">国家/地区分类</p>
    <div class="toolbar">
      <form method="post" action="/admin/categories/new">
        <input class="input" name="name" placeholder="分类名称" required>
        <input class="input" name="sort" type="number" value="10" style="width:80px">
        <button class="btn btn--primary" type="submit">新增</button>
      </form>
      <a class="btn" href="/admin/products">返回商品</a>
    </div>
    <table class="table"><thead><tr><th>ID</th><th>名称</th><th>排序</th><th>操作</th></tr></thead>
    <tbody>{rows or '<tr><td colspan="4">暂无分类</td></tr>'}</tbody></table>"""
    return web.Response(text=shell("products", "分类", content), content_type="text/html")


async def category_new(request: web.Request) -> web.Response:
    await _require_admin(request)
    d = await request.post()
    try:
        db.create_category(d["name"], int(d.get("sort", 10)))
    except (KeyError, ValueError):
        pass
    raise web.HTTPFound("/admin/categories")


async def category_delete(request: web.Request) -> web.Response:
    await _require_admin(request)
    db.delete_category(int(request.match_info["cid"]))
    raise web.HTTPFound("/admin/categories")


# ---------------- 订单 ----------------

async def orders_page(request: web.Request) -> web.Response:
    await _require_admin(request)
    status = request.query.get("status", "")
    q = request.query.get("q", "")
    orders = db.search_orders(status=status or None, q=q or None, limit=100)
    rows = "".join(
        f"""<tr>
        <td data-label="订单号">{esc(o['order_no'])}</td>
        <td data-label="商品">{esc(o['product_name'])}</td>
        <td data-label="金额" class="num">${o['amount']:.2f}</td>
        <td data-label="状态">{STATUS_LABEL.get(o['status'], esc(o['status']))}</td>
        <td data-label="操作"><a class="rowbtn" href="/admin/orders/{o['id']}">详情</a></td>
        </tr>"""
        for o in orders
    )
    opts = "".join(
        f'<option value="{k}"{" selected" if status == k else ""}>{v}</option>'
        for k, v in [("", "全部状态")] + list(STATUS_LABEL.items())
    )
    content = f"""
    <h2>订单</h2>
    <p class="sub">搜索订单号/商品名，按状态筛选</p>
    <div class="toolbar">
      <form method="get" action="/admin/orders">
        <input class="input" name="q" value="{esc(q)}" placeholder="搜索订单号/商品">
        <select class="select" name="status">{opts}</select>
        <button class="btn" type="submit">筛选</button>
        <a class="btn" href="/admin/orders">重置</a>
      </form>
      <a class="btn" href="/admin/orders/export">导出 CSV</a>
    </div>
    <table class="table"><thead><tr><th>订单号</th><th>商品</th><th>金额</th><th>状态</th><th>操作</th></tr></thead>
    <tbody>{rows or '<tr><td colspan="5">暂无订单</td></tr>'}</tbody></table>"""
    return web.Response(text=shell("orders", "订单", content), content_type="text/html")


async def order_detail_page(request: web.Request) -> web.Response:
    await _require_admin(request)
    o = db.get_order_detail(int(request.match_info["oid"]))
    if not o:
        raise web.HTTPFound("/admin/orders")
    addr = o["address"] or "-"
    tx = o["block_tx"] or "-"
    pay_status = o["pay_status"] or "-"
    content = f"""
    <h2>订单 #{o['id']}</h2>
    <p class="sub">{esc(o['order_no'])}</p>
    <div class="cards">
      <div class="mini lg-frost"><b>商品</b><p>{esc(o['product_name'])} × {o['qty']}</p></div>
      <div class="mini lg-frost"><b>金额</b><p>${o['amount']:.2f}</p></div>
      <div class="mini lg-frost"><b>状态</b><p>{STATUS_LABEL.get(o['status'], esc(o['status']))}</p></div>
      <div class="mini lg-frost"><b>支付状态</b><p>{esc(pay_status)}</p></div>
      <div class="mini lg-frost"><b>收款地址</b><p style="word-break:break-all">{esc(addr)}</p></div>
      <div class="mini lg-frost"><b>链上交易</b><p style="word-break:break-all">{esc(tx)}</p></div>
    </div>
    <div class="form-actions" style="margin-top:18px">
      {f'<form class="inline" method="post" action="/admin/orders/{o["id"]}/deliver"><button class="btn btn--primary" type="submit">发货</button></form>' if o['status'] == 'paid' else ''}
      {f'<form class="inline" method="post" action="/admin/orders/{o["id"]}/refund"><button class="btn" type="submit">退款</button></form>' if o['status'] in ('paid', 'delivered') else ''}
      <a class="btn" href="/admin/orders">返回列表</a>
    </div>"""
    return web.Response(text=shell("orders", "订单详情", content), content_type="text/html")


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


async def orders_export(request: web.Request) -> web.Response:
    await _require_admin(request)
    status = request.query.get("status", "")
    q = request.query.get("q", "")
    orders = db.search_orders(status=status or None, q=q or None, limit=10000)
    lines = ["订单号,商品,数量,金额,状态,创建时间(ms)"]
    for o in orders:
        name = str(o["product_name"]).replace(",", " ")
        lines.append(
            f"{o['order_no']},{name},{o['qty']},{o['amount']:.2f},{o['status']},{o['created_at']}"
        )
    csv = "\ufeff" + "\n".join(lines)
    return web.Response(
        text=csv,
        content_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=fakabot-orders.csv"},
    )


# ---------------- 用户 ----------------

async def users_page(request: web.Request) -> web.Response:
    await _require_admin(request)
    q = request.query.get("q", "")
    users = db.search_users(q=q or None, limit=100)
    rows = "".join(
        f"<tr><td data-label='ID'>{u['id']}</td>"
        f"<td data-label='TG ID'>{u['tg_id']}</td>"
        f"<td data-label='用户名'>{esc(u['username'] or '-')}</td>"
        f"<td data-label='昵称'>{esc(u['first_name'] or '-')}</td>"
        f"<td data-label='操作'><a class='rowbtn' href='/admin/users/{u['id']}'>详情</a></td></tr>"
        for u in users
    )
    content = f"""
    <h2>用户</h2>
    <p class="sub">搜索用户名/昵称/TG ID</p>
    <div class="toolbar">
      <form method="get" action="/admin/users">
        <input class="input" name="q" value="{esc(q)}" placeholder="搜索用户">
        <button class="btn" type="submit">搜索</button>
        <a class="btn" href="/admin/users">重置</a>
      </form>
    </div>
    <table class="table"><thead><tr><th>ID</th><th>TG ID</th><th>用户名</th><th>昵称</th><th>操作</th></tr></thead>
    <tbody>{rows or '<tr><td colspan="5">暂无用户</td></tr>'}</tbody></table>"""
    return web.Response(text=shell("users", "用户", content), content_type="text/html")


async def user_detail_page(request: web.Request) -> web.Response:
    await _require_admin(request)
    u = db.get_user_detail(int(request.match_info["uid"]))
    if not u:
        raise web.HTTPFound("/admin/users")
    st = db.user_stats(u["id"])
    orders = db.list_user_orders(u["id"], 50)
    rows = "".join(
        f"<tr><td data-label='订单号'>{esc(o['order_no'])}</td>"
        f"<td data-label='商品'>{esc(o['product_name'])}</td>"
        f"<td data-label='金额' class='num'>${o['amount']:.2f}</td>"
        f"<td data-label='状态'>{STATUS_LABEL.get(o['status'], esc(o['status']))}</td>"
        f"<td data-label='操作'><a class='rowbtn' href='/admin/orders/{o['id']}'>详情</a></td></tr>"
        for o in orders
    )
    content = f"""
    <h2>用户 #{u['id']}</h2>
    <p class="sub">{esc(u['username'] or '-')} · {esc(u['first_name'] or '-')} · TG {u['tg_id']}</p>
    <div class="kpis" style="margin-bottom:18px">
      <div class="kpi lg-frost"><div class="v num">{st['c']}</div><div class="k">有效订单</div></div>
      <div class="kpi lg-frost"><div class="v num">${st['s']:.2f}</div><div class="k">消费总额</div></div>
    </div>
    <table class="table"><thead><tr><th>订单号</th><th>商品</th><th>金额</th><th>状态</th><th>操作</th></tr></thead>
    <tbody>{rows or '<tr><td colspan="5">暂无订单</td></tr>'}</tbody></table>
    <div class="form-actions" style="margin-top:16px"><a class="btn" href="/admin/users">返回列表</a></div>"""
    return web.Response(text=shell("users", "用户详情", content), content_type="text/html")


# ---------------- 设置 ----------------

async def settings_page(request: web.Request) -> web.Response:
    await _require_admin(request)
    db_size = os.path.getsize(DB_PATH) if os.path.exists(DB_PATH) else 0
    pay_state = "已启用" if PAYMENT_ENABLED else "测试模式（不下单支付）"
    content = f"""
    <h2>设置</h2>
    <p class="sub">访问密码与系统信息</p>
    <h2 style="font-size:15px;font-weight:600;margin:16px 0 10px">访问密码</h2>
    <form class="form" method="post" action="/admin/settings/password">
      <div class="form-row"><label>新密码（至少 6 位）</label>
        <input class="input" name="password" type="password" required minlength="6"></div>
      <div class="form-row"><label>确认新密码</label>
        <input class="input" name="password2" type="password" required minlength="6"></div>
      <div class="form-actions">
        <button class="btn btn--primary" type="submit">保存密码</button>
      </div>
    </form>
    <h2 style="font-size:15px;font-weight:600;margin:24px 0 10px">系统信息</h2>
    <div class="cards">
      <div class="mini lg-frost"><b>数据库</b><p>{db_size / 1024:.1f} KB</p></div>
      <div class="mini lg-frost"><b>支付网关</b><p style="word-break:break-all">{esc(EPUSDT_URL)}</p></div>
      <div class="mini lg-frost"><b>交易类型</b><p>{esc(TRADE_TYPE)}</p></div>
      <div class="mini lg-frost"><b>支付状态</b><p>{pay_state}</p></div>
      <div class="mini lg-frost"><b>Bot</b><p>FakaBot · aiogram</p></div>
    </div>"""
    return web.Response(text=shell("settings", "设置", content), content_type="text/html")


async def settings_password(request: web.Request) -> web.Response:
    await _require_admin(request)
    d = await request.post()
    pw = d.get("password", "")
    pw2 = d.get("password2", "")
    if pw and pw == pw2 and len(pw) >= 6:
        admin_auth.set_password(pw)
    raise web.HTTPFound("/admin/settings")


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
    app.router.add_post("/admin/products/{pid}/delete", product_delete)
    app.router.add_get("/admin/categories", categories_page)
    app.router.add_post("/admin/categories/new", category_new)
    app.router.add_post("/admin/categories/{cid}/delete", category_delete)
    app.router.add_get("/admin/orders", orders_page)
    app.router.add_get("/admin/orders/export", orders_export)
    app.router.add_get("/admin/orders/{oid}", order_detail_page)
    app.router.add_post("/admin/orders/{oid}/deliver", order_deliver)
    app.router.add_post("/admin/orders/{oid}/refund", order_refund)
    app.router.add_get("/admin/users", users_page)
    app.router.add_get("/admin/users/{uid}", user_detail_page)
    app.router.add_get("/admin/settings", settings_page)
    app.router.add_post("/admin/settings/password", settings_password)
