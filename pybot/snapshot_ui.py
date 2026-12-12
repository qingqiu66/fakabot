"""把管理后台的各页面渲染成静态快照，用于 UI 规范门禁与离线预览。

用法：
    python snapshot_ui.py            # 输出到 _ui_snapshot/
    node <skill>/scripts/check-ui-spec.mjs _ui_snapshot     # 跑 R1–R39 门禁

要点：
- 用临时数据库，不碰 data/fakabot.db；
- 直接打开 _ui_snapshot/*.html 也能看（资源链接改写成相对路径 static/）。
"""
import asyncio
import shutil
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="fakabot-snap-"))
import os

os.environ.setdefault("DB_PATH", str(_TMP / "snap.db"))

from aiohttp import web  # noqa: E402
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

import admin_auth  # noqa: E402
import admin_web  # noqa: E402
import db  # noqa: E402
import http_server  # noqa: E402
from config import ADMIN_TG_ID  # noqa: E402

OUT = Path(__file__).resolve().parent / "_ui_snapshot"
STATIC = Path(__file__).resolve().parent / "static"

PAGES = [
    ("login", "/admin/login"),
    ("overview", "/admin"),
    ("products", "/admin/products"),
    ("product-new", "/admin/products/new"),
    ("categories", "/admin/categories"),
    ("orders", "/admin/orders"),
    ("order-detail", "/admin/orders/1"),
    ("order-delivered", "/admin/orders/2"),
    ("users", "/admin/users"),
    ("user-detail", "/admin/users/1"),
    ("pay", "/admin/pay"),
    ("settings", "/admin/settings"),
]


def seed() -> None:
    db.get_conn()
    u = db.upsert_user(6148622342, "yg", "YG")
    u2 = db.upsert_user(777001, "buyer02", "小张")
    cat = db.list_categories()[0]
    p = db.list_products(cat["id"])[0]
    p2 = db.list_products(cat["id"])[1]
    o1 = db.create_order(u["id"], p["id"], p["name"], 2, round(p["price"] * 2, 2), p["currency"])
    db.mark_order_paid(o1["id"], 9.0, "0xdeadbeefdeadbeef", "tg1")
    o2 = db.create_order(u2["id"], p2["id"], p2["name"], 1, p2["price"], p2["currency"])
    db.deliver_order(o2["id"], "eSIM 激活码 LPA:1$rsp.example.com$ABC-123-456\n激活链接 https://esim.example.com/a/1\n有效期至 2026-12-31", "tg1", True)
    db.create_order(u["id"], p["id"], p["name"], 3, round(p["price"] * 3, 2), p["currency"])
    db.set_order_note(o1["id"], "客户电话确认，走线下转账", "tg1")
    db.user_set_ban(u2["id"], False, "tg1")


async def render() -> None:
    seed()
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    shutil.copytree(STATIC, OUT / "static")

    app = http_server.create_app()
    client = TestClient(TestServer(app))
    await client.start_server()
    ck = {admin_web.COOKIE_NAME: admin_auth.make_session(ADMIN_TG_ID)}
    token = admin_auth.make_link_token(ADMIN_TG_ID)
    for name, path in PAGES:
        url = f"{path}?token={token}" if name == "login" else path
        r = await client.get(url, cookies=ck if name != "login" else None)
        html = await r.text()
        html = html.replace('href="/static/', 'href="static/').replace('src="/static/', 'src="static/')
        (OUT / f"{name}.html").write_text(html, encoding="utf-8")
        print(f"{name:16} {r.status} {len(html):6}  {path}")
    await client.close()
    shutil.rmtree(_TMP, ignore_errors=True)
    print(f"\n输出: {OUT}")


if __name__ == "__main__":
    asyncio.run(render())
