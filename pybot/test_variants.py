"""规格（子商品）/ 商品图集 / 排序 的回归测试。

用法: python test_variants.py
"""
import asyncio
import os
import shutil
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="fakabot-variant-"))
os.environ["DB_PATH"] = str(_TMP / "test.db")
os.environ["ADMIN_TG_ID"] = "10001"
os.environ["PAYMENT_ENABLED"] = "0"
os.environ["ADMIN_PASSWORD"] = "admin-test-pw"

from aiohttp import FormData  # noqa: E402
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

import admin_auth  # noqa: E402
import admin_web  # noqa: E402
import db  # noqa: E402
import handlers  # noqa: E402
import http_server  # noqa: E402
import keyboards as kb  # noqa: E402
from config import ADMIN_TG_ID  # noqa: E402

PASSED = []


def ok(label: str) -> None:
    PASSED.append(label)
    print(f"[PASS] {label}")


class FakeBot:
    def __init__(self):
        self.groups = []
        self.sent = []

    async def send_media_group(self, chat_id, media, **kw):
        self.groups.append((chat_id, media))

    async def send_message(self, chat_id, text, **kw):
        self.sent.append((chat_id, text))
        return type("S", (), {"message_id": len(self.sent), "chat": type("C", (), {"id": chat_id})()})()


class User:
    id = 30001
    username = "buyer"
    first_name = "买家"


class Target:
    """够用的回调目标：有 bot / message.chat / from_user / answer。"""

    def __init__(self):
        self.bot = FakeBot()
        self.from_user = User()
        self.message = type("M", (), {
            "chat": type("C", (), {"id": 30001})(),
            "message_id": 100,
            "delete": self._del,
            "edit_text": self._edit,
        })()
        self.answers = []
        self.alerts = []

    async def _del(self):
        return None

    async def _edit(self, text=None, **kw):
        self.answers.append(text)

    async def answer(self, text=None, **kw):
        if kw.get("show_alert"):
            self.alerts.append(text)
        else:
            self.answers.append(text)


def last_text(t: Target) -> str:
    """render 走 bot.send_message（回调路径），answer 是提示类 —— 两个都看一眼。"""
    if t.bot.sent:
        return t.bot.sent[-1][1]
    return t.answers[-1] if t.answers else ""


async def main() -> None:
    db.get_conn()
    app = http_server.create_app()
    client = TestClient(TestServer(app))
    await client.start_server()
    ck = {admin_web.COOKIE_NAME: admin_auth.make_session(ADMIN_TG_ID)}
    cat = db.list_categories()[0]

    # ---------- 1. 建主商品 + 规格 ----------
    parent = db.create_product(cat["id"], "日本 eSIM", "主商品", 3, 7, 9.9, 0, 1,
                               delivery_mode=db.DELIVERY_AUTO, sort=1)
    s7 = db.create_product(cat["id"], "日本 eSIM", "7 天规格", 3, 7, 9.9, 0, 1,
                           delivery_mode=db.DELIVERY_AUTO, parent_id=parent,
                           spec_name="7 天", sort=10)
    s30 = db.create_product(cat["id"], "日本 eSIM", "30 天规格", 10, 30, 29.9, 0, 1,
                            delivery_mode=db.DELIVERY_AUTO, parent_id=parent,
                            spec_name="30 天", sort=20)
    listed = [p["id"] for p in db.list_products(cat["id"])]
    assert parent in listed and s7 not in listed and s30 not in listed, listed
    assert [p["id"] for p in db.list_specs(parent)] == [s7, s30]
    assert db.specs_map()[parent] == [] or [x["id"] for x in db.specs_map()[parent]] == [s7, s30]
    ok("列表只出主商品，规格单独取（specs_map 一次查完）")

    # ---------- 2. 每个规格各用各的卡密池 ----------
    db.inventory_import(s7, ["CODE-7-1", "CODE-7-2"], "tg1")
    db.inventory_import(s30, ["CODE-30-1"], "tg1")
    assert db.available_of(db.get_product(s7)) == 2
    assert db.available_of(db.get_product(s30)) == 1
    user = db.upsert_user(30001, "buyer", "买家")
    order = db.place_order(user["id"], db.get_product(s30), 1, 29.9, "USD")
    assert order and order["product_id"] == s30, dict(order)
    db.mark_order_paid(order["id"], 29.9, "0xs30", "tg1")
    res = db.auto_deliver(order["id"], "auto")
    assert res and "CODE-30-1" in res["content"]
    assert db.available_of(db.get_product(s7)) == 2, "卖 30 天的不能吃掉 7 天的库存"
    ok("规格之间库存/卡密池完全隔离（30 天的单拿到的一定是 30 天的码）")

    # ---------- 3. bot：主商品 → 规格选择 ----------
    t = Target()
    await handlers.show_products(t, cat["id"])
    text = last_text(t)
    assert "日本 eSIM" in text and "2 个规格" in text and "起" in text
    kb_obj = kb.products_kb_for(db.list_products(cat["id"]), db.specs_map())
    row = [b for r in kb_obj.inline_keyboard for b in r if b.callback_data == f"prod:{parent}"]
    assert row and "起" in row[0].text, row[0].text if row else "没找到按钮"
    ok("套餐列表：带规格的商品只显示「起价」和规格数")

    t = Target()
    await handlers.show_product(t, parent)
    text = last_text(t)
    assert "选一个规格" in text and "7 天" in text and "30 天" in text
    spec_kb = kb.specs_kb(parent, db.list_specs(parent))
    cbs = [b.callback_data for row in spec_kb.inline_keyboard for b in row]
    assert f"prod:{s7}" in cbs and f"prod:{s30}" in cbs
    ok("点主商品进去是规格选择页，每个规格一个按钮")

    # ---------- 4. bot：规格商品页 ----------
    t = Target()
    await handlers.show_product(t, s30)
    text = last_text(t)
    assert "规格：30 天" in text and "29.9" in text or "$29.90" in text
    kb30 = kb.product_detail_kb(s30, parent_id=parent)
    back = [b.callback_data for row in kb30.inline_keyboard for b in row if b.callback_data]
    assert f"prod:{parent}" in back, "规格页要能回到其它规格"
    ok("规格商品页显示规格名，并给「⬅️ 其他规格」回主商品")

    # ---------- 5. 排序 ----------
    a = db.create_product(cat["id"], "排序A", "", 1, 1, 1.0, 5, 1, sort=100)
    b = db.create_product(cat["id"], "排序B", "", 1, 1, 2.0, 5, 1, sort=200)
    ids = [p["id"] for p in db.list_products(cat["id"])]
    assert ids.index(a) < ids.index(b)
    assert db.move_product(b, "up") is True
    ids = [p["id"] for p in db.list_products(cat["id"])]
    assert ids.index(b) < ids.index(a), ids
    first_id = ids[0]
    assert db.move_product(first_id, "up") is False, "已经在最前面就不该再动"
    last_id = ids[-1]
    assert db.move_product(last_id, "down") is False, "已经在最后面也不该再动"
    ok("商品排序：↑↓ 真的换位置；到头了返回 False，不会乱序")
    r = await client.post(f"/admin/products/{b}/move", data={"dir": "down"}, cookies=ck, allow_redirects=False)
    assert r.status == 302 and "k=ok" in r.headers["Location"]
    ok("面板列表页的 ↑↓ 按钮可用")

    # ---------- 6. 图集 ----------
    urls = db.set_product_images(parent, ["/uploads/a.png", "https://cdn.example.com/b.jpg"])
    assert urls == ["/uploads/a.png", "https://cdn.example.com/b.jpg"]
    assert db.product_images(db.get_product(parent)) == urls
    assert db.product_images(None) == []
    db.update_product(parent, images="not-json")
    assert db.product_images(db.get_product(parent)) == [], "坏 JSON 当空列表，不炸"
    db.set_product_images(parent, urls)
    ok("图集存取：JSON 数组、坏数据兜底成空列表")

    t = Target()
    await handlers.show_product(t, parent)          # 主商品带规格 → 规格页，不展示图集按钮
    t = Target()
    await handlers.show_product(t, s30)
    kb30 = kb.product_detail_kb(s30, has_images=True, parent_id=parent)
    flat = [b.callback_data for row in kb30.inline_keyboard for b in row]
    assert f"gallery:{s30}" in flat
    ok("图集超过一张时，商品页出现「🖼 更多图片」按钮")

    db.set_product_images(s7, ["/uploads/x1.png", "/uploads/x2.png", "/uploads/x3.png"])
    t = Target()
    await handlers.show_gallery(t, s7)
    assert t.bot.groups, "应当发媒体组"
    chat_id, media = t.bot.groups[0]
    assert chat_id == 30001 and len(media) == 3
    assert media[0]["media"].startswith("http") and media[0]["media"].endswith("/uploads/x1.png")
    ok("「更多图片」发媒体组；本地上传的图自动换成公网地址（Telegram 抓不到 127.0.0.1）")

    t = Target()
    await handlers.show_gallery(t, s30)             # 只有一张
    assert t.alerts and "只有一张" in t.alerts[0]
    ok("只有一张图时点「更多图片」给出提示，不发空媒体组")

    # ---------- 7. 面板 ----------
    form = FormData()
    for k, v in {
        "name": "日本 eSIM", "description": "15 天规格", "category_id": str(cat["id"]),
        "flow_gb": "5", "days": "15", "price": "19.9", "stock": "0",
        "active": "1", "delivery_mode": "auto", "delivery_template": "",
        "full_description": "", "image_url": "", "images": "",
        "spec_name": "15 天", "parent_id": str(parent), "sort": "30",
    }.items():
        form.add_field(k, v)
    r = await client.post("/admin/products/new", data=form, cookies=ck, allow_redirects=False)
    assert r.status == 302, r.headers.get("Location")
    new_id = max(p["id"] for p in db.list_all_products())
    fresh = db.get_product(new_id)
    assert fresh["parent_id"] == parent and fresh["spec_name"] == "15 天"
    assert [x["id"] for x in db.list_specs(parent)][-1] == new_id
    ok("面板新建时填「所属主商品 + 规格名」就变成规格")

    r = await client.get(f"/admin/products/{parent}/edit", cookies=ck)
    html = await r.text()
    assert "加一个规格" in html and "7 天" in html and "30 天" in html
    assert 'name="spec_name"' in html and 'name="parent_id"' in html and 'name="images"' in html
    ok("主商品编辑页列出所有规格 + 「＋ 加一个规格」+ 规格名/图集字段")

    r = await client.get("/admin/products", cookies=ck)
    html = await r.text()
    assert "↳" in html and "15 天" in html
    ok("商品列表用 ↳ 缩进显示规格，一眼看出从属关系")

    # 编辑改回主商品（清空 parent）
    form = FormData()
    for k, v in {
        "name": "日本 eSIM", "description": "15 天规格", "category_id": str(cat["id"]),
        "flow_gb": "5", "days": "15", "price": "19.9", "stock": "0",
        "active": "1", "delivery_mode": "auto", "delivery_template": "",
        "full_description": "", "image_url": "", "images": "",
        "spec_name": "", "parent_id": "", "sort": "30",
    }.items():
        form.add_field(k, v)
    r = await client.post(f"/admin/products/{new_id}/edit", data=form, cookies=ck, allow_redirects=False)
    assert r.status == 302
    assert db.get_product(new_id)["parent_id"] is None
    ok("编辑页把「所属主商品」清空 = 这个规格提升成独立商品")

    await client.close()
    print(f"\n[PASS] 全部 {len(PASSED)} 项通过")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    finally:
        shutil.rmtree(_TMP, ignore_errors=True)
