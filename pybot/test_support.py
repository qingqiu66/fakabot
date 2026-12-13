"""联系客服（双向消息中转 / FAQ / 面板收件箱）的回归测试。

用法: python test_support.py
用临时数据库；管理员和用户都用假的 Telegram 对象，不联网。
"""
import asyncio
import os
import shutil
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="fakabot-support-"))
os.environ["DB_PATH"] = str(_TMP / "test.db")
os.environ["ADMIN_TG_ID"] = "10001"
os.environ["PAYMENT_ENABLED"] = "0"
os.environ["ADMIN_PASSWORD"] = "admin-test-pw"

from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

import admin_auth  # noqa: E402
import admin_web  # noqa: E402
import db  # noqa: E402
import handlers  # noqa: E402
import http_server  # noqa: E402
import notify  # noqa: E402
import runtime  # noqa: E402
import wording  # noqa: E402
from config import ADMIN_TG_ID  # noqa: E402

PASSED = []


def ok(label: str) -> None:
    PASSED.append(label)
    print(f"[PASS] {label}")


class Sent:
    def __init__(self, mid):
        self.message_id = mid


class FakeBot:
    def __init__(self):
        self.sent = []          # (chat_id, text)
        self.photos = []        # (chat_id, file_id, caption)
        self._mid = 5000

    def _next(self):
        self._mid += 1
        return self._mid

    async def send_message(self, chat_id, text, **kw):
        self.sent.append((int(chat_id), text))
        return Sent(self._next())

    async def send_photo(self, chat_id, photo, **kw):
        self.photos.append((int(chat_id), photo, kw.get("caption", "")))
        return Sent(self._next())

    def to(self, chat_id):
        return [t for c, t in self.sent if c == int(chat_id)]


class FakeUser:
    def __init__(self, uid, first_name="小张", username="buyer02"):
        self.id = uid
        self.first_name = first_name
        self.username = username


class FakeMsg:
    def __init__(self, text="", user=None, bot=None, photo=None,
                 caption="", reply_to_message=None):
        self.text = text
        self.caption = caption
        self.from_user = user
        self.bot = bot
        self.photo = photo
        self.reply_to_message = reply_to_message
        self.answers = []

    async def answer(self, text=None, **kw):
        self.answers.append(text)


class FakeReply:
    def __init__(self, message_id):
        self.message_id = message_id


async def main() -> None:
    db.get_conn()
    bot = FakeBot()
    http_server.set_bot(bot)          # notify 也共用这个 bot

    app = http_server.create_app()
    client = TestClient(TestServer(app))
    await client.start_server()
    ck = {admin_web.COOKIE_NAME: admin_auth.make_session(ADMIN_TG_ID)}
    buyer = db.upsert_user(777001, "buyer02", "小张")

    # ---------- 1. 关闭客服 ----------
    runtime.set_value("support_enabled", "0")
    labels = [b.text for row in __import__("keyboards").main_menu_kb().inline_keyboard for b in row]
    assert not any("客服" in x for x in labels), labels
    m = FakeMsg(user=FakeUser(777001), bot=bot)
    await handlers.show_support(m)
    assert "暂未开放" in m.answers[0]
    ok("关掉客服后：主菜单不出现入口，直接访问也只提示暂未开放")

    # ---------- 2. 开启与客服页 ----------
    runtime.set_value("support_enabled", "1")
    runtime.set_value("support_hours", "09:00-23:00")
    runtime.set_value("support_faq", "多久能用？|付款后 1 分钟自动发。\n能换设备吗？|二维码只能装一次。")
    runtime.set_value("support_links", "客服群|https://t.me/example_group\n坏链接|javascript:alert(1)")
    labels = [b.text for row in __import__("keyboards").main_menu_kb().inline_keyboard for b in row]
    assert any("客服" in x for x in labels), labels

    m = FakeMsg(user=FakeUser(777001), bot=bot)
    await handlers.show_support(m)
    page = m.answers and None
    ok("开启后主菜单出现客服按钮")

    # ---------- 3. 客服页内容 ----------
    class Target:
        def __init__(self):
            self.from_user = FakeUser(777001)
            self.out = None

        async def answer(self, text=None, **kw):
            self.out = (text, kw)

    tg = Target()
    await handlers.show_support(tg)
    text, kw = tg.out
    assert "联系客服" in text and "09:00–23:00" in text
    kb = kw["reply_markup"].inline_keyboard
    flats = [(b.text, b.callback_data or b.url) for row in kb for b in row]
    assert ("❓ 多久能用？", "support:faq:0") in flats
    assert any(x[1] == "https://t.me/example_group" for x in flats), flats
    assert not any("javascript" in str(x[1]) for x in flats), "非 http 链接必须被丢掉"
    assert ("✍️ 直接留言", "support:write") in flats
    ok("客服页：招呼语 + 客服时间 + FAQ 按钮 + 外部客服（只滤 http）+ 留言入口")

    # ---------- 4. 在线时段 ----------
    assert runtime.support_online(9) is True and runtime.support_online(22) is True
    assert runtime.support_online(3) is False
    runtime.set_value("support_hours", "20:00-02:00")
    assert runtime.support_online(23) is True and runtime.support_online(1) is True
    assert runtime.support_online(12) is False
    runtime.set_value("support_hours", "")
    assert runtime.support_online() is True
    runtime.set_value("support_hours", "乱写")
    assert runtime.support_online() is True, "写错就退回全天，不能把客服弄成永远离线"
    runtime.set_value("support_hours", "09:00-23:00")
    ok("客服时间：普通时段 / 跨夜 / 留空 / 写错 都按预期处理")

    # ---------- 5. 买家发消息 → 转给管理员 ----------
    bot.sent.clear()
    m = FakeMsg(text="eSIM 支持热点吗？", user=FakeUser(777001), bot=bot)
    await handlers.on_text(m)
    admin_msgs = bot.to(ADMIN_TG_ID)
    assert len(admin_msgs) == 1 and "客服消息" in admin_msgs[0]
    assert "777001" in admin_msgs[0] and "支持热点吗" in admin_msgs[0]
    assert m.answers and "已收到" in m.answers[0]
    rows = db.support_messages_for(buyer["id"])
    assert len(rows) == 1 and rows[0]["direction"] == "in" and rows[0]["admin_msg_id"]
    ok("买家发的文本转成「客服消息」推给管理员，并落库（记下转发消息 id）")

    # ---------- 6. 管理员 reply → 回到买家 ----------
    admin_mid = rows[0]["admin_msg_id"]
    bot.sent.clear()
    reply = FakeMsg(
        text="支持热点，日本落地自动激活。",
        user=FakeUser(ADMIN_TG_ID, "YG", "yg"),
        bot=bot,
        reply_to_message=FakeReply(admin_mid),
    )
    await handlers.on_text(reply)
    assert bot.to(777001) and "客服回复" in bot.to(777001)[0]
    assert "支持热点" in bot.to(777001)[0]
    assert reply.answers and "已回复" in reply.answers[0]
    rows = db.support_messages_for(buyer["id"])
    assert rows[-1]["direction"] == "out" and rows[-1]["by"] == "admin"
    assert db.support_unread(buyer["id"]) == 0, "回复后未读应清零"
    ok("管理员在 Telegram 里 reply 那条转发消息 = 直接回给买家，并留档")

    # ---------- 7. 未读数 ----------
    m = FakeMsg(text="还有一个问题：能开票吗？", user=FakeUser(777001), bot=bot)
    await handlers.on_text(m)
    assert db.support_unread(buyer["id"]) == 1
    assert db.support_unread() >= 1
    stats = db.support_stats()
    assert stats["unread"] >= 1 and stats["threads"] >= 1
    ok("未读数按买家和总量都算得出来（面板红点用）")

    # ---------- 8. 面板：会话列表与详情 ----------
    r = await client.get("/admin/support", cookies=ck)
    html = await r.text()
    assert r.status == 200
    assert "联系客服" in html and "客服设置" in html and "小张" in html
    assert "多久能用" in html and "example_group" in html
    r = await client.get(f"/admin/support/{buyer['id']}", cookies=ck)
    detail = await r.text()
    assert r.status == 200 and "支持热点" in detail and "msg--in" in detail and "msg--out" in detail
    assert db.support_unread(buyer["id"]) == 0, "打开会话即视为已读"
    ok("面板：会话列表 + 会话详情（气泡），打开即已读")

    # ---------- 9. 面板回复 ----------
    bot.sent.clear()
    r = await client.post(
        f"/admin/support/{buyer['id']}/reply",
        data={"body": "可以开票，付款后私聊我抬头。"},
        cookies=ck, allow_redirects=False,
    )
    assert r.status == 302 and "k=ok" in r.headers["Location"], r.headers["Location"]
    assert bot.to(777001) and "可以开票" in bot.to(777001)[0]
    assert db.support_messages_for(buyer["id"])[-1]["direction"] == "out"
    ok("面板里直接打字回复，买家立刻收到（走 bot 私聊）")

    # ---------- 10. 截图也能转 ----------
    bot.photos.clear()

    class Photo:
        file_id = "AgAC-photo-1"

    photo_msg = FakeMsg(user=FakeUser(777001), bot=bot, photo=[Photo()], caption="报错截图")
    await handlers.on_photo(photo_msg)
    assert bot.photos and bot.photos[0][0] == ADMIN_TG_ID
    assert "报错截图" in bot.photos[0][2] and "客服消息" in bot.photos[0][2]
    assert db.support_messages_for(buyer["id"])[-1]["kind"] == "photo"
    ok("买家发截图：原图 + 用户信息一起转给管理员")

    # ---------- 11. 限流 ----------
    handlers._support_hits.clear()
    n_ok = 0
    for i in range(handlers.SUPPORT_RATE_LIMIT + 3):
        m = FakeMsg(text=f"连发测试 {i}", user=FakeUser(888002, "刷屏", "spam"), bot=bot)
        await handlers.on_text(m)
        if m.answers and "已收到" in m.answers[0]:
            n_ok += 1
    assert n_ok == handlers.SUPPORT_RATE_LIMIT, n_ok
    ok(f"限流：{handlers.SUPPORT_RATE_WINDOW} 秒内最多转 {handlers.SUPPORT_RATE_LIMIT} 条，超了提示慢一点")

    # ---------- 12. FAQ 回调 ----------
    class Cb:
        def __init__(self):
            self.from_user = FakeUser(777001)
            self.data = "support:faq:0"
            self.message = type("M", (), {"answer": self._ans, "edit_text": self._edit})()
            self.out = None

        async def _ans(self, text=None, **kw):
            self.out = text

        async def _edit(self, text=None, **kw):
            self.out = text

        async def answer(self, text=None, **kw):
            self.out = text

    cb = Cb()
    await handlers.on_callback(cb)
    assert cb.out and "付款后 1 分钟自动发" in cb.out
    ok("点 FAQ 直接在 bot 里看答案，不占用客服时间")

    # ---------- 13. 设置保存 ----------
    r = await client.post(
        "/admin/support/settings",
        data={"enabled": "1", "hours": "10:00-22:00",
              "links": "客服群|https://t.me/x", "faq": "问|答"},
        cookies=ck, allow_redirects=False,
    )
    assert r.status == 302 and "k=ok" in r.headers["Location"]
    assert runtime.get("support_hours") == "10:00-22:00"
    assert runtime.support_pairs("support_faq") == [("问", "答")]
    r = await client.post("/admin/support/settings", data={"hours": ""}, cookies=ck, allow_redirects=False)
    assert runtime.support_enabled() is False, "没勾启用就是关掉"
    ok("面板保存客服设置；不勾启用即关闭")

    # ---------- 14. 文案里的客服话术可改 ----------
    assert "客服" in wording.get("support_intro")
    r = await client.post(
        "/admin/text", data={"text_support_intro": "🎧 客服在，有事直说"}, cookies=ck,
        allow_redirects=False,
    )
    assert r.status == 302 and wording.get("support_intro") == "🎧 客服在，有事直说"
    ok("客服招呼语在「文案」页一起改")

    await client.close()
    print(f"\n[PASS] 全部 {len(PASSED)} 项通过")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    finally:
        shutil.rmtree(_TMP, ignore_errors=True)
