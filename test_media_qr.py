"""商品图片 / 收款二维码 / 交易号唯一 的回归测试。

用法: python test_media_qr.py
用临时数据库，不联网、不需要 bot、不调用网关。
"""
import asyncio
import io
import os
import shutil
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="fakabot-media-"))
os.environ["DB_PATH"] = str(_TMP / "test.db")
os.environ["ADMIN_TG_ID"] = "10001"
os.environ["PAYMENT_ENABLED"] = "0"
os.environ["ADMIN_PASSWORD"] = "admin-test-pw"

from aiohttp import FormData  # noqa: E402
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

import admin_auth  # noqa: E402
import admin_web  # noqa: E402
import db  # noqa: E402
import http_server  # noqa: E402
import media  # noqa: E402
import payqr  # noqa: E402
from config import ADMIN_TG_ID  # noqa: E402

PASSED = []


def ok(label: str) -> None:
    PASSED.append(label)
    print(f"[PASS] {label}")


PNG_1PX = bytes.fromhex(
    "89504e470d0a1a0a0000000d494844520000000100000001080600000"
    "01f15c4890000000a49444154789c6360000002000001e221bc330000"
    "000049454e44ae426082"
)


async def main() -> None:
    db.get_conn()
    app = http_server.create_app()
    client = TestClient(TestServer(app))
    await client.start_server()
    ck = {admin_web.COOKIE_NAME: admin_auth.make_session(ADMIN_TG_ID)}

    # ---------- 1. 二维码 ----------
    assert payqr.available(), "segno 没装上，收款码功能会退化成文字"
    png = payqr.address_png("TXk9YpU4rDkPz7bWq2mN5vL8sXc1aB3dE6fG7hJ8kL9mN")
    assert png and png[:8] == b"\x89PNG\r\n\x1a\n", png[:8]
    assert len(png) > 200
    assert payqr.address_png("") is None and payqr.address_png("   ") is None
    ok("收款地址能生成合法 PNG（纯本地，不需要浏览器）")

    # ---------- 2. 图片存储 ----------
    url = media.save_upload("cover.png", PNG_1PX)
    assert url.startswith("/uploads/") and url.endswith(".png")
    again = media.save_upload("copy-of-cover.png", PNG_1PX)
    assert again == url, "同一张图应复用同一个文件"
    files = list(media.UPLOAD_DIR.iterdir())
    assert len(files) == 1, files

    # 扩展名以「文件内容」为准，不认用户传的文件名：
    # 真 PNG 就算叫 .exe 也存成 .png；不是图片就算叫 .png 也拒
    disguised = media.save_upload("payload.exe", PNG_1PX)
    assert disguised.endswith(".png"), disguised
    for bad_name, bad_data, needle in (
        ("evil.png", b"<?php system($_GET[1]); ?>", "不是图片"),
        ("x.png", b"<svg xmlns='http://www.w3.org/2000/svg'><script/></svg>", "不是图片"),
        ("x.png", b"GIF89a" + b"\x00" * 20, "不是图片"),
        ("a.png", b"", "空文件"),
        ("a.png", b"x" * (6 * 1024 * 1024), "5MB"),
    ):
        try:
            media.save_upload(bad_name, bad_data)
            raise AssertionError(f"应当拒绝 {bad_name}/{len(bad_data)} 字节")
        except ValueError as exc:
            assert needle in str(exc), exc
    ok("上传：按哈希命名去重；只认文件头（php / svg / gif 伪装成 .png 一律拒绝）")

    # ---------- 3. 图片 → 发送源 ----------
    assert media.photo_source("https://cdn.example.com/a.png") == "https://cdn.example.com/a.png"
    assert media.photo_source("") is None
    assert media.photo_source("/uploads/missing.png") is None, "文件不在就该返回 None 而不是炸"
    assert media.photo_source("/etc/passwd") is None, "只认 /uploads/ 下的文件"
    assert media.photo_source("/uploads/../app.db") is None, "不能跑出上传目录"
    ok("图片来源：外链直传、本地上传读字节、目录穿越被挡住")

    # ---------- 4. 面板：新建带图商品 ----------
    cat = db.list_categories()[0]
    form = FormData()
    for k, v in {
        "name": "带图商品", "description": "短描述", "category_id": str(cat["id"]),
        "flow_gb": "5", "days": "7", "price": "9.90", "stock": "20",
        "active": "1", "delivery_mode": "manual", "delivery_template": "",
        "full_description": "覆盖 30 国，支持热点。", "image_url": "",
    }.items():
        form.add_field(k, v)
    form.add_field("image_file", io.BytesIO(PNG_1PX), filename="pic.png", content_type="image/png")
    r = await client.post("/admin/products/new", data=form, cookies=ck, allow_redirects=False)
    assert r.status == 302 and "k=ok" in r.headers["Location"], r.headers["Location"]
    pid = max(p["id"] for p in db.list_all_products())
    p = db.get_product(pid)
    assert p["image_url"].startswith("/uploads/"), dict(p)
    assert p["full_description"] == "覆盖 30 国，支持热点。"
    ok("面板新建商品可上传封面图 + 写长介绍（multipart）")

    r = await client.get(p["image_url"])
    assert r.status == 200 and r.headers["Content-Type"].startswith("image/"), r.headers
    ok("上传的图片能通过 /uploads/ 访问（bot 与页面共用）")

    r = await client.get(f"/admin/products/{pid}/edit", cookies=ck)
    html = await r.text()
    assert "封面图链接" in html and "商品长介绍" in html and 'class="thumb"' in html
    ok("商品编辑页显示封面图预览与长介绍输入框")

    # ---------- 5. 面板：清空封面图 ----------
    form = FormData()
    for k, v in {
        "name": "带图商品", "description": "短描述", "category_id": str(cat["id"]),
        "flow_gb": "5", "days": "7", "price": "9.90", "stock": "20",
        "active": "1", "delivery_mode": "manual", "delivery_template": "",
        "full_description": "", "image_url": "",
    }.items():
        form.add_field(k, v)
    r = await client.post(f"/admin/products/{pid}/edit", data=form, cookies=ck, allow_redirects=False)
    assert r.status == 302
    assert db.get_product(pid)["image_url"] == ""
    ok("编辑页清空链接并保存 = 撤掉封面图（不会偷偷留着旧图）")

    # ---------- 6. 坏图片给出明确提示 ----------
    form = FormData()
    for k, v in {
        "name": "坏图商品", "description": "", "category_id": str(cat["id"]),
        "flow_gb": "", "days": "7", "price": "1.00", "stock": "1",
        "active": "1", "delivery_mode": "manual", "delivery_template": "",
        "full_description": "", "image_url": "",
    }.items():
        form.add_field(k, v)
    form.add_field("image_file", io.BytesIO(b"MZ\x90\x00"), filename="virus.exe", content_type="application/octet-stream")
    r = await client.post("/admin/products/new", data=form, cookies=ck, allow_redirects=False)
    assert r.status == 302 and "k=bad" in r.headers["Location"], r.headers["Location"]
    ok("上传非法文件被拒，且不建商品，提示就地上报")

    # ---------- 7. 交易号唯一：同一笔钱不能核销两单 ----------
    user = db.upsert_user(30001, "buyer", "买家")
    p1 = db.get_product(1)
    oa = db.place_order(user["id"], p1, 1, p1["price"], p1["currency"])
    ob = db.place_order(user["id"], p1, 1, p1["price"], p1["currency"])
    tx = "0xdeadbeefdeadbeefdeadbeefdeadbeef"
    assert db.mark_order_paid(oa["id"], p1["price"], tx, "tg1") is not None
    assert db.payment_tx_owner(tx) == oa["id"]
    assert db.mark_order_paid(ob["id"], p1["price"], tx, "tg1") is None, "同一 tx 不能核销第二单"
    assert db.get_order(ob["id"])["status"] == "pending", "被拒绝的单必须保持原状"
    assert db.get_order(oa["id"])["status"] == "paid"
    ok("同一链上交易号只能核销一个订单（第二单被拒并留在待付款）")

    logs = [lg["action"] for lg in db.logs_for_target(f"#{ob['id']}", 10)]
    assert "payment.dup_tx" in logs, logs
    ok("冲突会写 payment.dup_tx 日志，方便事后对账")

    # 面板上直接点「确认收款」也要拦住
    r = await client.post(
        f"/admin/orders/{ob['id']}/paid", data={"actual": "1.00", "tx": tx},
        cookies=ck, allow_redirects=False,
    )
    assert r.status == 302 and "k=bad" in r.headers["Location"], r.headers["Location"]
    assert db.get_order(ob["id"])["status"] == "pending"
    ok("面板手动确认收款提交重复交易号同样被拦")

    # 换一个自己的交易号可以正常确认
    assert db.mark_order_paid(ob["id"], p1["price"], "0xunique0001", "tg1") is not None
    ok("换独立交易号后正常核销（没有误伤）")

    # 唯一索引真的建上了
    idx = db.get_conn().execute(
        "SELECT name FROM sqlite_master WHERE type='index' AND name='idx_pay_tx'"
    ).fetchone()
    assert idx, "idx_pay_tx 没建上"
    try:
        db.get_conn().execute(
            "INSERT INTO payments (order_id, provider, actual_amount, block_tx, status, created_at, updated_at)"
            " VALUES (?, 'test', 1, ?, 'paid', 0, 0)",
            (oa["id"], "0xunique0001"),
        )
        db.get_conn().commit()
        raise AssertionError("唯一索引没生效")
    except Exception as exc:
        assert "UNIQUE" in str(exc).upper(), exc
        db.get_conn().rollback()
    ok("数据库层还有唯一索引兜底（并发写同一 tx 直接 IntegrityError）")

    # ---------- 8. 低库存提醒冷却 ----------
    assert db.low_stock_gate(pid, 360) is True, "第一次应当提醒"
    assert db.low_stock_gate(pid, 360) is False, "冷却期内不重复提醒"
    ok("低库存提醒有冷却：同一商品 6 小时内只推一次")

    # ---------- 9. bot 端：有图发图，没图发文字 ----------
    import handlers  # noqa: E402
    from aiogram.types import BufferedInputFile  # noqa: E402

    class FakeBot:
        def __init__(self):
            self.photos = []
            self.texts = []

        async def send_photo(self, chat_id, photo, **kw):
            self.photos.append((chat_id, photo, kw))

        async def send_message(self, chat_id, text, **kw):
            self.texts.append((chat_id, text, kw))
            return type("S", (), {"message_id": len(self.texts) + 900, "chat": FakeChat()})()

    class FakeChat:
        id = 555000

    class FakeMsg:
        def __init__(self):
            self.chat = FakeChat()
            self.message_id = 700
            self.deleted = False

        async def delete(self):
            self.deleted = True

        async def edit_text(self, text, **kw):
            self.deleted = False

    class FakeUser:
        id = 30001
        username = "buyer"
        first_name = "买家"

    class FakeCb:
        """够用的 CallbackQuery 替身：有 bot / message / from_user / answer。"""

        def __init__(self):
            self.bot = FakeBot()
            self.message = FakeMsg()
            self.from_user = FakeUser()
            self.answers = []

        async def answer(self, text=None, **kw):
            self.answers.append((text, kw.get("show_alert", False)))

    # 有封面图的商品 → 发图 + 删掉被点穿的那条消息
    pic_pid = db.create_product(
        cat["id"], "有图商品", "带封面", 5, 7, 9.9, 20, 1,
        image_url=url, full_description="长介绍在这里。",
    )
    cb = FakeCb()
    await handlers.show_product(cb, pic_pid)
    assert len(cb.bot.photos) == 1, cb.bot.photos
    chat_id, photo, kw = cb.bot.photos[0]
    assert chat_id == FakeChat.id
    assert isinstance(photo, BufferedInputFile), type(photo)
    assert "有图商品" in kw["caption"] and kw["reply_markup"] is not None
    assert cb.message.deleted, "图发出去后应删掉上一条，避免聊天记录里堆两条"
    assert not cb.answers, "发图成功就不该再发一条文字"
    ok("bot：有封面图 → 发图 + caption + 键盘，并删掉被点穿的消息")

    # 没有图的商品 → 照旧发文字
    plain_pid = db.create_product(cat["id"], "无图商品", "纯文字", 5, 7, 9.9, 20, 1)
    cb2 = FakeCb()
    await handlers.show_product(cb2, plain_pid)
    assert not cb2.bot.photos and cb2.bot.texts, (cb2.bot.photos, cb2.bot.texts)
    assert "无图商品" in cb2.bot.texts[0][1]
    assert cb2.message.deleted, "点旧消息时删掉它，新内容发到最底部"
    ok("bot：没有封面图时发文字卡片（并删掉被点穿的那条）")

    # 图片文件被删了（比如误删 data/uploads）→ 自动退回文字，不报错
    orphan = db.create_product(cat["id"], "图丢商品", "文件没了", 5, 7, 9.9, 20, 1,
                               image_url="/uploads/nope-not-here.png")
    cb3 = FakeCb()
    await handlers.show_product(cb3, orphan)
    assert not cb3.bot.photos and cb3.bot.texts
    ok("bot：封面图文件丢了会自动退回文字卡片（不崩、不空白消息）")

    # 长介绍页
    cb4 = FakeCb()
    await handlers.show_product_detail(cb4, pic_pid)
    assert cb4.bot.texts and "长介绍在这里" in cb4.bot.texts[0][1]
    ok("bot：商品详情页输出长介绍")

    await client.close()
    print(f"\n[PASS] 全部 {len(PASSED)} 项通过")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    finally:
        shutil.rmtree(_TMP, ignore_errors=True)
