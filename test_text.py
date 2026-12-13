"""文案自定义（欢迎语 / 帮助 / 休业横幅 / 主菜单按钮）的回归测试。

用法: python test_text.py
用临时数据库，不需要 bot、不联网。
"""
import asyncio
import os
import shutil
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="fakabot-text-"))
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
import keyboards  # noqa: E402
import runtime  # noqa: E402
import wording  # noqa: E402
from config import ADMIN_TG_ID  # noqa: E402

PASSED = []


def ok(label: str) -> None:
    PASSED.append(label)
    print(f"[PASS] {label}")


class FakeUser:
    def __init__(self, first_name="清秋"):
        self.id = 30001
        self.username = "buyer"
        self.first_name = first_name


class FakeCb:
    """够用的消息目标：render() 走 answer()，键盘直接看传进来的对象。"""

    def __init__(self, first_name="清秋"):
        self.from_user = FakeUser(first_name)
        self.sent = []

    async def answer(self, text=None, **kw):
        self.sent.append((text, kw))


async def main() -> None:
    db.get_conn()
    app = http_server.create_app()
    client = TestClient(TestServer(app))
    await client.start_server()
    ck = {admin_web.COOKIE_NAME: admin_auth.make_session(ADMIN_TG_ID)}

    # ---------- 1. 默认文案 ----------
    assert wording.get("welcome_title") == "👋 你好，{name}！"
    assert "FakaBot" in wording.get("welcome_body")
    assert wording.is_overridden("welcome_title") is False
    assert wording.welcome("清秋") == "👋 你好，清秋！\n\n" + wording.get("welcome_body")
    ok("没改过时用代码里的默认文案（开箱即用）")

    assert wording.welcome("") .startswith("👋 你好！"), wording.welcome("")
    ok("没有昵称时 {name} 连同前面的逗号一起去掉（不会出现「你好，！」）")

    # ---------- 2. bot 端默认渲染 ----------
    cb = FakeCb()
    await handlers.show_main(cb)
    text = cb.sent[0][0]
    assert "👋 你好，清秋！" in text
    assert "选购" in str(cb.sent[0][1]["reply_markup"].inline_keyboard)
    ok("show_main 默认输出欢迎语 + 主菜单键盘")

    # ---------- 3. 面板页面 ----------
    r = await client.get("/admin/text", cookies=ck)
    html = await r.text()
    assert r.status == 200
    for needle in ("欢迎标题", "欢迎正文", "使用帮助", "休业横幅", "按钮：选购套餐", "textPreview"):
        assert needle in html, needle
    assert 'name="text_welcome_body"' in html and "<textarea" in html
    ok("面板「文案」页渲染出全部可编辑项 + 预览区")

    # ---------- 4. 改欢迎语 ----------
    r = await client.post(
        "/admin/text",
        data={
            "text_welcome_title": "🎉 欢迎光临 <b>YG 全球通讯</b>，{name}",
            "text_welcome_body": "本站只卖 eSIM，24 小时自动发货。",
        },
        cookies=ck, allow_redirects=False,
    )
    assert r.status == 302 and "k=ok" in r.headers["Location"], r.headers["Location"]
    assert wording.is_overridden("welcome_title") is True
    cb = FakeCb()
    await handlers.show_main(cb)
    text = cb.sent[0][0]
    assert "🎉 欢迎光临 <b>YG 全球通讯</b>，清秋" in text
    assert "24 小时自动发货" in text and "FakaBot" not in text
    ok("改完立刻生效（同一进程内下一次点 /start 就是新文案，不用重启）")

    # ---------- 5. 昵称转义 ----------
    cb = FakeCb(first_name="<script>x</script>")
    await handlers.show_main(cb)
    assert "<script>" not in cb.sent[0][0]
    assert "&lt;script&gt;" in cb.sent[0][0]
    ok("昵称做了 HTML 转义（昵称里放标签不会注入到消息里）")

    # ---------- 6. 只改一项不影响其他 ----------
    r = await client.post(
        "/admin/text", data={"text_btn_shop": "🌍 开始挑套餐"}, cookies=ck, allow_redirects=False,
    )
    assert r.status == 302
    kb_obj = keyboards.main_menu_kb()
    labels = [b.text for row in kb_obj.inline_keyboard for b in row]
    assert labels == ["🌍 开始挑套餐", "📦 我的订单", "❓ 使用帮助", "💬 联系客服"], labels
    ok("按钮文案可单独改，未提交的字段保持原样（不会把没提交的清空）")

    # ---------- 7. 清空 = 恢复默认 ----------
    r = await client.post(
        "/admin/text", data={"text_welcome_title": "   ", "text_btn_shop": ""},
        cookies=ck, allow_redirects=False,
    )
    assert r.status == 302
    assert wording.get("welcome_title") == "👋 你好，{name}！"
    assert wording.get("btn_shop") == "🛍️ 选购套餐"
    assert wording.is_overridden("welcome_title") is False
    ok("把某个字段清空并保存 = 该项恢复默认")
    assert wording.get("welcome_body") == "本站只卖 eSIM，24 小时自动发货。"

    # ---------- 8. 休业横幅可改 ----------
    runtime.set_value("shop_closed", "1")
    r = await client.post(
        "/admin/text", data={"text_closed_banner": "🛑 今天打烊，明天 9 点开门\n\n"},
        cookies=ck, allow_redirects=False,
    )
    assert r.status == 302
    cb = FakeCb()
    await handlers.show_main(cb)
    assert cb.sent[0][0].startswith("🛑 今天打烊，明天 9 点开门")
    ok("休业横幅改成自己的话，进店第一眼就是他写的那句")
    runtime.set_value("shop_closed", "0")

    # ---------- 9. 帮助文案 ----------
    r = await client.post(
        "/admin/text", data={"text_help": "有疑问直接找我：@yg_support"}, cookies=ck,
        allow_redirects=False,
    )
    assert r.status == 302
    assert wording.get("help") == "有疑问直接找我：@yg_support"
    ok("/help 与主菜单「使用帮助」按钮共用同一段可编辑文案")

    # ---------- 10. 全部恢复默认 ----------
    r = await client.post("/admin/text/reset", cookies=ck, allow_redirects=False)
    assert r.status == 302 and "k=ok" in r.headers["Location"]
    for key in wording.FIELDS:
        assert wording.is_overridden(key) is False, key
    assert wording.get("welcome_body").startswith("欢迎使用 <b>FakaBot</b>")
    ok(f"「全部恢复默认」把 {len(wording.FIELDS)} 项一次性清干净")

    logs = [lg["action"] for lg in db.recent_logs(30)]
    assert "shop.text" in logs
    ok("每次改文案都写 admin_logs（改了什么、谁改的）")

    # ---------- 11. 超长文案不拦（Telegram 自己会拒） ----------
    long_text = "😀" * 300
    r = await client.post("/admin/text", data={"text_welcome_body": long_text}, cookies=ck, allow_redirects=False)
    assert r.status == 302 and wording.get("welcome_body") == long_text
    ok("长文案原样保存（不做截断，避免悄悄吃掉用户内容）")

    await client.close()
    print(f"\n[PASS] 全部 {len(PASSED)} 项通过")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    finally:
        shutil.rmtree(_TMP, ignore_errors=True)
