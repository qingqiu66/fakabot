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
import runtime  # noqa: E402
from config import ADMIN_TG_ID  # noqa: E402

OUT = Path(__file__).resolve().parent / "_ui_snapshot"
STATIC = Path(__file__).resolve().parent / "static"

PAGES = [
    ("login", "/admin/login"),
    ("overview", "/admin"),
    ("products", "/admin/products"),
    ("product-new", "/admin/products/new"),
    ("product-edit", "/admin/products/{pool}/edit"),
    ("product-pool", "/admin/products/{pool}/pool"),
    ("categories", "/admin/categories"),
    ("coupons", "/admin/coupons"),
    ("tickets", "/admin/tickets"),
    ("orders", "/admin/orders"),
    ("order-detail", "/admin/orders/1"),
    ("order-delivered", "/admin/orders/2"),
    ("users", "/admin/users"),
    ("user-detail", "/admin/users/1"),
    ("pay", "/admin/pay"),
    ("text", "/admin/text"),
    ("support", "/admin/support"),
    ("support-thread", "/admin/support/{uid}"),
    ("settings", "/admin/settings"),
]


def seed() -> int:
    db.get_conn()
    u = db.upsert_user(10000001, "demo_admin", "演示管理员")
    u2 = db.upsert_user(777001, "buyer02", "小张")
    # 正式装出来是空白的，快照自己造分类和商品
    cat = db.get_category(db.create_category("🇯🇵 日本", 1))
    db.create_category("🇰🇷 韩国", 2)
    db.create_category("🇸🇬 新加坡", 3)

    # 种子数据里不再预置商品（正式装出来是空的），快照自己造几条演示数据
    p_id = db.create_product(cat["id"], "日本 5GB / 5天", "SoftBank 网络，含数据漫游", 5, 5, 4.5, 100, 1)
    p2_id = db.create_product(cat["id"], "日本 10GB / 10天", "KDDI 网络，4G/5G 高速", 10, 10, 8.0, 80, 1)
    p = db.get_product(p_id)
    p2 = db.get_product(p2_id)

    o1 = db.create_order(u["id"], p["id"], p["name"], 2, round(p["price"] * 2, 2), p["currency"])
    db.mark_order_paid(o1["id"], 9.0, "0xdeadbeefdeadbeef", "tg1")
    o2 = db.create_order(u2["id"], p2["id"], p2["name"], 1, p2["price"], p2["currency"])
    db.deliver_order(o2["id"], "eSIM 激活码 LPA:1$rsp.example.com$ABC-123-456\n激活链接 https://esim.example.com/a/1\n有效期至 2026-12-31", "tg1", True)
    db.create_order(u["id"], p["id"], p["name"], 3, round(p["price"] * 3, 2), p["currency"])
    db.set_order_note(o1["id"], "客户电话确认，走线下转账", "tg1")
    db.user_set_ban(u2["id"], False, "tg1")

    # 一个自动发货商品 + 卡密池，供卡密池页面快照用
    pid = db.create_product(cat["id"], "日本 3GB / 3天（自动发货）", "卡密池演示", 3, 3, 3.99, 0, 1,
                            delivery_mode=db.DELIVERY_AUTO,
                            image_url="/uploads/demo.png",
                            full_description="覆盖日本全国，落地自动激活。\n支持热点共享，不限速。\n激活步骤：设置 → 蜂窝网络 → 添加 eSIM → 扫描二维码。")
    db.inventory_import(pid, ["LPA:1$rsp.example.com$CODE-001", "LPA:1$rsp.example.com$CODE-002",
                              "LPA:1$rsp.example.com$CODE-003"], "tg1")
    o3 = db.place_order(u2["id"], db.get_product(pid), 1, 3.99, "USD")
    db.mark_order_paid(o3["id"], 3.99, "0xauto", "tg1")
    db.auto_deliver(o3["id"], "auto")

    # 优惠券 + 售后工单，供对应页面快照
    runtime.set_trade_types(["usdt.bep20", "usdt.trc20", "usdt.polygon"])
    db.create_coupon("SAVE10", "percent", 10, min_amount=5, max_uses=100, per_user=1, by="tg1")
    db.create_coupon("MINUS2", "amount", 2, min_amount=8, product_id=p["id"], by="tg1")
    db.create_ticket(o2["id"], u2["id"], "redeliver", "激活码提示已过期，麻烦补发一条。", by="user")
    db.watch_stock(pid, 777001)

    # 客服会话（一个已回复、一个待回复），供客服页与会话页快照
    db.log_support(u2["id"], u2["tg_id"], "in", "卡密提示已过期，麻烦看下", "text", admin_msg_id=9001)
    db.log_support(u2["id"], u2["tg_id"], "out", "收到，已经补发一条，请查收。", "text", by="tg1")
    db.log_support(u["id"], u["tg_id"], "in", "eSIM 支持热点共享吗？日本落地能用吗？", "text", admin_msg_id=9002)
    runtime.set_value(
        "support_faq",
        "eSIM 多久能用？|付款后 1 分钟内自动发到聊天里，落地自动激活。\n"
        "能换设备吗？|二维码只能安装一次，换机请先联系客服补发。",
    )
    runtime.set_value("support_links", "客服群|https://t.me/example_group")
    return pid, u["id"]


async def render() -> None:
    pid, support_uid = seed()
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    shutil.copytree(STATIC, OUT / "static")
    # 快照里用一张真二维码当封面图，保证 <img> 不是碎图
    (OUT / "uploads").mkdir(exist_ok=True)
    try:
        import segno
        segno.make("https://example.com/esim", error="m").save(
            OUT / "uploads" / "demo.png", kind="png", scale=4, border=2
        )
    except Exception:  # noqa: BLE001 - 没装 segno 就留个空目录，页面照样渲染
        pass

    app = http_server.create_app()
    client = TestClient(TestServer(app))
    await client.start_server()
    ck = {admin_web.COOKIE_NAME: admin_auth.make_session(ADMIN_TG_ID)}
    token = admin_auth.make_link_token(ADMIN_TG_ID)
    for name, path in PAGES:
        path = path.replace("{pool}", str(pid)).replace("{uid}", str(support_uid))
        url = f"{path}?token={token}" if name == "login" else path
        r = await client.get(url, cookies=ck if name != "login" else None)
        html = await r.text()
        html = html.replace('href="/static/', 'href="static/').replace('src="/static/', 'src="static/')
        html = html.replace('src="/uploads/', 'src="uploads/')
        (OUT / f"{name}.html").write_text(html, encoding="utf-8")
        print(f"{name:16} {r.status} {len(html):6}  {path}")
    await client.close()
    shutil.rmtree(_TMP, ignore_errors=True)
    print(f"\n输出: {OUT}")


if __name__ == "__main__":
    asyncio.run(render())
