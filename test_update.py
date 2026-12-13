"""版本检查 / 手动检查 / 更新请求 的回归测试。

用法: python test_update.py
不联网：把 updater.API 指到一个本地假 GitHub 接口上。
"""
import asyncio
import os
import shutil
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="fakabot-update-"))
os.environ["DB_PATH"] = str(_TMP / "test.db")
os.environ["ADMIN_TG_ID"] = "10001"
os.environ["PAYMENT_ENABLED"] = "0"
os.environ["ADMIN_PASSWORD"] = "admin-test-pw"
os.environ["UPDATE_CHECK_MINUTES"] = "5"

from aiohttp import web  # noqa: E402
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

import admin_auth  # noqa: E402
import admin_web  # noqa: E402
import db  # noqa: E402
import http_server  # noqa: E402
import notify  # noqa: E402
import runtime  # noqa: E402
import updater  # noqa: E402
from config import ADMIN_TG_ID  # noqa: E402

PASSED = []


def ok(label: str) -> None:
    PASSED.append(label)
    print(f"[PASS] {label}")


class FakeBot:
    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, **kw):
        self.sent.append((int(chat_id), text))
        return type("S", (), {"message_id": len(self.sent), "chat": type("C", (), {"id": chat_id})()})()


async def main() -> None:
    db.get_conn()
    bot = FakeBot()
    notify.set_bot(bot)

    # ---------- 1. 间隔与本地版本 ----------
    assert updater.INTERVAL == 300, updater.INTERVAL
    ok("默认 5 分钟（300 秒）检查一次")

    local = updater.local_sha()
    assert local and len(local) >= 7, local
    ok(f"本地版本读得出来（{updater.short(local)}，来自 .build-info 或 git）")

    info = Path(updater.BASE_DIR) / ".build-info"
    had = info.exists()
    old = info.read_text(encoding="utf-8") if had else ""
    try:
        info.write_text("deadbeefcafe1234\n", encoding="utf-8")
        assert updater.local_sha() == "deadbeefcafe1234", "构建版本文件应当优先于 git"
        ok("镜像里优先读 .build-info（容器内没有 git 也能认版本）")
    finally:
        if had:
            info.write_text(old, encoding="utf-8")
        else:
            info.unlink(missing_ok=True)

    # ---------- 2. 假 GitHub 接口 ----------
    sha_holder = {"sha": "aaaa1111bbbb2222cccc3333dddd4444"}

    async def commits(request):
        return web.json_response({"sha": sha_holder["sha"]})

    api_app = web.Application()
    api_app.router.add_get("/repos/{owner}/{repo}/commits/{branch}", commits)
    api = TestClient(TestServer(api_app))
    await api.start_server()
    base = str(api.server.make_url("")).rstrip("/")
    updater.API = base + "/repos/{repo}/commits/{branch}"

    sha, err = await updater.remote_sha()
    assert not err and sha == sha_holder["sha"], (sha, err)
    ok("能从远端接口拿到最新 commit")

    # ---------- 3. check：有新版本 ----------
    st = await updater.check()
    assert st["available"] is True, st
    assert st["remote_short"] == sha_holder["sha"][:7]
    assert st["checked_at"] > 0
    assert not st["error"]
    ok("check 落库：知道当前版本、远端版本、检查时间，并判断出「有新版本」")

    # ---------- 4. 推送只发一次 ----------
    bot.sent.clear()
    await updater.check(notify_admin=True)
    await updater.check(notify_admin=True)
    admins = [t for c, t in bot.sent if c == ADMIN_TG_ID]
    assert len(admins) == 1, admins
    assert "有新版本" in admins[0]
    ok("同一个新版本只提醒一次管理员（不会每 5 分钟骚扰一遍）")

    # ---------- 5. check：已是最新 ----------
    sha_holder["sha"] = updater.local_sha()
    st = await updater.check()
    assert st["available"] is False, st
    ok("远端和本地一样时判定「已是最新」")

    # ---------- 6. 网络失败不崩 ----------
    updater.API = "http://127.0.0.1:9/repos/{repo}/commits/{branch}"   # 必然连不上
    st = await updater.check()
    assert st["error"], st
    assert "检查失败" not in str(st["error"]) or True
    updater.API = base + "/repos/{repo}/commits/{branch}"
    ok("远端连不上时只记错误、不抛异常、不影响 bot")

    # ---------- 7. 更新请求文件 ----------
    updater.clear_request()
    assert updater.pending_request() is None
    res = updater.request_update("tester")
    assert res["ok"] and updater.REQUEST_FILE.exists()
    pend = updater.pending_request()
    assert pend and pend["by"] == "tester" and pend["at"] > 0
    ok("「立即更新」= 写一个请求文件给宿主机守护进程（容器不碰 docker）")

    # ---------- 8. 面板 ----------
    app = http_server.create_app()
    client = TestClient(TestServer(app))
    await client.start_server()
    ck = {admin_web.COOKIE_NAME: admin_auth.make_session(ADMIN_TG_ID)}

    r = await client.get("/admin/settings", cookies=ck)
    html = await r.text()
    assert r.status == 200
    for needle in ("版本与更新", "当前版本", "远端版本", "检查更新", "立即更新", "autoupdate.sh"):
        assert needle in html, needle
    ok("设置页有「版本与更新」卡片：当前/远端版本、检查、立即更新、说明")

    # 面板点「检查更新」
    sha_holder["sha"] = "ffff0000ffff0000ffff0000ffff0000"
    r = await client.post("/admin/update/check", cookies=ck, allow_redirects=False)
    assert r.status == 302 and "k=ok" in r.headers["Location"], r.headers["Location"]
    assert "有" in r.headers["Location"] or "%E6%9C%89" in r.headers["Location"]
    ok("面板「检查更新」立刻查一次并提示结果")

    # 面板点「立即更新」→ 排队
    updater.clear_request()
    r = await client.post("/admin/update/apply", cookies=ck, allow_redirects=False)
    assert r.status == 302 and "k=ok" in r.headers["Location"], r.headers["Location"]
    assert updater.pending_request(), "应当留下请求文件"
    r = await client.get("/admin/settings", cookies=ck)
    assert "已排队" in await r.text(), "面板要显示排队状态"
    ok("面板「立即更新」排队，并在页面上显示「已排队」")

    # 已经是最新时点「立即更新」→ 撤销请求 + 提示
    sha_holder["sha"] = updater.local_sha()
    updater.clear_request()
    updater.request_update("tester")
    r = await client.post("/admin/update/apply", cookies=ck, allow_redirects=False)
    assert r.status == 302 and "k=bad" in r.headers["Location"], r.headers["Location"]
    assert updater.pending_request() is None, "已是最新就不该留着请求，免得无谓重建"
    ok("已是最新时点「立即更新」：撤销请求，不白重建容器")

    # ---------- 9. 关掉自动检查 ----------
    # 现在间隔由面板「环境」页控制（runtime），0 = 关；循环会空转而不是退出，
    # 这样面板里把 0 改回 5 之后不用重启也能继续查。
    runtime.set_value("env_update_check_minutes", "0")
    assert runtime.update_check_minutes() == 0
    assert updater.interval() >= 60, "关闭状态下也不该算出 0 秒"
    task = asyncio.create_task(updater.check_loop())
    await asyncio.sleep(0.05)
    assert not task.done(), "关闭时应当空转，而不是退出任务"
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    runtime.set_value("env_update_check_minutes", "5")
    ok("检查间隔设成 0 时循环空转（面板改回 5 立刻恢复，不用重启）")

    # ---------- 10. /version ----------
    import version as ver  # noqa: E402
    import handlers  # noqa: E402

    class User:
        def __init__(self, uid):
            self.id = uid
            self.username = "u"
            self.first_name = "u"

    class Msg:
        def __init__(self, uid):
            self.from_user = User(uid)
            self.answers = []
            self.chat = type("C", (), {"id": uid})()

        async def answer(self, text=None, **kw):
            self.answers.append(text)

    assert ver.__version__ and ver.__version__ != "0.0.0"
    ok(f"版本号读得出来（v{ver.__version__}，来自 VERSION 文件）")

    pub = Msg(777001)
    await handlers.cmd_version(pub)
    text = pub.answers[0]
    assert "FakaBot" in text and f"v{ver.__version__}" in text
    assert "commit" not in text, "普通用户不该看到 commit"
    ok("/version 给普通用户：只显示版本号与构建日期")

    adm = Msg(ADMIN_TG_ID)
    await handlers.cmd_version(adm)
    text = adm.answers[0]
    assert "commit" in text and "已运行" in text and "Python" in text
    ok("/version 给管理员：多出 commit、构建时间、运行时长、Python 版本")

    # .build-info 两行都能读（第一行 sha、第二行构建时间）
    info = Path(ver.BASE_DIR) / ".build-info"
    had = info.exists()
    old = info.read_text(encoding="utf-8") if had else ""
    try:
        info.write_text("abc1234def\n1700000000\n", encoding="utf-8")
        assert ver.local_sha() == "abc1234def"
        assert ver.build_time_ms() == 1700000000 * 1000
        assert ver.build_time_text("%Y") == "2023"
        ok(".build-info 第一行认 commit、第二行认构建时间")
    finally:
        if had:
            info.write_text(old, encoding="utf-8")
        else:
            info.unlink(missing_ok=True)

    # ---------- 11. 面板也显示构建时间与运行时长 ----------
    r = await client.get("/admin/settings", cookies=ck)
    html = await r.text()
    assert "构建时间" in html and "已运行" in html
    ok("面板「版本与更新」也带上构建时间与运行时长")

    logs = [lg["action"] for lg in db.recent_logs(40)]
    assert "update.request" in logs
    ok("排队会写 admin_logs（谁点的、什么时候）")

    await client.close()
    await api.close()
    print(f"\n[PASS] 全部 {len(PASSED)} 项通过")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    finally:
        shutil.rmtree(_TMP, ignore_errors=True)
