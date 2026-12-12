"""管理后台 Web 页面（aiohttp）。

双因子登录：
1. /admin/login?token=xxx —— token 由 bot 的 /admin 命令生成（ML-DSA 签名，24h 有效）
2. 访问密码 —— scrypt 校验
登录成功后设置 ML-DSA 签名的会话 cookie。
"""
from aiohttp import web

import admin_auth
import db
from config import ADMIN_TG_ID, ADMIN_TOKEN_TTL_HOURS
from text import esc

COOKIE_NAME = "fakabot_admin"

STYLE = """
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,'Segoe UI',sans-serif;background:#0f1115;color:#e6e6e6;padding:24px}
.card{max-width:1100px;margin:0 auto}
h1{font-size:20px;margin-bottom:16px}
h2{font-size:15px;margin:24px 0 10px;color:#9aa0aa}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px}
.stat{background:#171a21;border:1px solid #262b36;border-radius:10px;padding:14px}
.stat .v{font-size:22px;font-weight:600}
.stat .k{color:#8b93a1;font-size:12px;margin-top:4px}
table{width:100%;border-collapse:collapse;background:#171a21;border-radius:10px;overflow:hidden}
th,td{text-align:left;padding:10px 12px;font-size:13px;border-bottom:1px solid #232833}
th{color:#8b93a1;font-weight:500}
tr:last-child td{border-bottom:none}
form{background:#171a21;border:1px solid #262b36;border-radius:10px;padding:24px;max-width:360px;margin:80px auto}
input{width:100%;padding:10px 12px;border-radius:8px;border:1px solid #2b313d;background:#0f1115;color:#e6e6e6;margin:8px 0 16px}
button{width:100%;padding:10px;border:none;border-radius:8px;background:#3b82f6;color:#fff;font-size:14px;cursor:pointer}
.err{color:#f87171}
a{color:#60a5fa}
</style>
"""

STATUS_LABEL = {
    "pending": "⏳ 待支付",
    "paid": "💳 已支付",
    "delivered": "✅ 已发货",
    "expired": "⌛ 已过期",
    "refunded": "↩️ 已退款",
    "cancelled": "❌ 已取消",
}


def _page(title: str, body: str) -> str:
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{esc(title)}</title>{STYLE}</head><body>{body}</body></html>"
    )


async def _session_tg_id(request: web.Request) -> int | None:
    cookie = request.cookies.get(COOKIE_NAME)
    if not cookie:
        return None
    return admin_auth.verify_session(cookie)


async def login_page(request: web.Request) -> web.Response:
    token = request.query.get("token", "")
    tg_id = admin_auth.verify_link_token(token) if token else None
    if tg_id is None or tg_id != ADMIN_TG_ID:
        return web.Response(
            text=_page(
                "管理后台",
                '<div class="card"><h1>链接无效或已过期</h1>'
                "<p>请回 Telegram 使用 /admin 重新生成链接。</p></div>",
            ),
            content_type="text/html",
            status=400,
        )
    body = f"""
    <form method="post" action="/admin/login">
      <h1>管理后台登录</h1>
      <input type="hidden" name="token" value="{token}">
      <label>访问密码</label>
      <input type="password" name="password" autofocus />
      <button type="submit">登录</button>
    </form>"""
    return web.Response(text=_page("管理后台登录", body), content_type="text/html")


async def login_submit(request: web.Request) -> web.Response:
    data = await request.post()
    token = data.get("token", "")
    password = data.get("password", "")
    tg_id = admin_auth.verify_link_token(token) if token else None
    if tg_id is None or tg_id != ADMIN_TG_ID:
        return web.Response(
            text=_page("管理后台", '<div class="card"><h1>链接无效</h1></div>'),
            content_type="text/html",
            status=400,
        )
    if not admin_auth.verify_password(password):
        return web.Response(
            text=_page(
                "管理后台",
                '<div class="card"><h1 class="err">密码错误</h1>'
                "<a href='javascript:history.back()'>返回重试</a></div>",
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


async def dashboard(request: web.Request) -> web.Response:
    tg_id = await _session_tg_id(request)
    if tg_id != ADMIN_TG_ID:
        raise web.HTTPFound("/admin/login")

    stats = db.count_stats()
    orders = db.list_orders_all(20)
    products = db.list_all_products()

    order_rows = "".join(
        f"<tr><td>#{o['id']}</td><td>{esc(o['order_no'])}</td>"
        f"<td>{esc(o['product_name'])}</td><td>{o['qty']}</td>"
        f"<td>${o['amount']:.2f}</td>"
        f"<td>{STATUS_LABEL.get(o['status'], esc(o['status']))}</td></tr>"
        for o in orders
    )
    product_rows = "".join(
        f"<tr><td>{p['id']}</td><td>{esc(p['name'])}</td>"
        f"<td>${p['price']:.2f}</td><td>{p['stock']}</td>"
        f"<td>{'上架' if p['active'] else '下架'}</td></tr>"
        for p in products
    )

    body = f"""
    <div class="card">
      <h1>🛠️ 管理后台
        <a href="/admin/logout" style="float:right;font-size:13px">退出登录</a>
      </h1>
      <div class="grid">
        <div class="stat"><div class="v">👥 {stats['users']}</div><div class="k">用户</div></div>
        <div class="stat"><div class="v">📦 {stats['products']}</div><div class="k">上架商品</div></div>
        <div class="stat"><div class="v">🧾 {stats['orders']}</div><div class="k">订单</div></div>
        <div class="stat"><div class="v">💰 ${stats['revenue']:.2f}</div><div class="k">已收金额</div></div>
      </div>
      <h2>最近订单</h2>
      <table><thead><tr><th>#</th><th>订单号</th><th>商品</th><th>数量</th><th>金额</th><th>状态</th></tr></thead>
      <tbody>{order_rows or '<tr><td colspan=6>暂无订单</td></tr>'}</tbody></table>
      <h2>商品</h2>
      <table><thead><tr><th>ID</th><th>名称</th><th>价格</th><th>库存</th><th>状态</th></tr></thead>
      <tbody>{product_rows}</tbody></table>
    </div>"""
    return web.Response(text=_page("管理后台", body), content_type="text/html")


async def logout(request: web.Request) -> web.Response:
    resp = web.HTTPFound("/admin/login")
    resp.del_cookie(COOKIE_NAME)
    return resp


def setup_routes(app: web.Application) -> None:
    app.router.add_get("/admin/login", login_page)
    app.router.add_post("/admin/login", login_submit)
    app.router.add_get("/admin", dashboard)
    app.router.add_get("/admin/logout", logout)
