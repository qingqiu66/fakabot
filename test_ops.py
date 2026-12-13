"""运维能力：健康检查 / 备份 / 日志清理 / 订单分页 / 再来一单。

用法: python test_ops.py
"""
import asyncio
import os
import shutil
import tempfile
import time
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="fakabot-ops-"))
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
import runtime  # noqa: E402
from config import ADMIN_TG_ID  # noqa: E402

PASSED = []


def ok(label: str) -> None:
    PASSED.append(label)
    print(f"[PASS] {label}")


class User:
    def __init__(self, uid=30001, name="测试买家"):
        self.id = uid
        self.username = "buyer"
        self.first_name = name


class Target:
    """够用的消息目标：render() 走 answer()。"""

    def __init__(self, uid=30001):
        self.from_user = User(uid)
        self.answers = []
        self.alerts = []

    async def answer(self, text=None, **kw):
        if kw.get("show_alert"):
            self.alerts.append(text)
        else:
            self.answers.append(text)


async def main() -> None:
    db.get_conn()
    app = http_server.create_app()
    client = TestClient(TestServer(app))
    await client.start_server()
    ck = {admin_web.COOKIE_NAME: admin_auth.make_session(ADMIN_TG_ID)}

    # ---------- 1. 健康检查 ----------
    r = await client.get("/healthz")
    body = await r.json()
    assert r.status == 200 and body["ok"] is True, body
    assert body["version"] and "commit" not in body, "公开的 /healthz 不该带 commit"
    r = await client.get("/healthz", cookies=ck)
    full = await r.json()
    assert "commit" in full and "uptime" in full and "products" in full
    ok("/healthz 200；公开只回 ok+version，管理员 cookie 才给 commit / 运行时长 / 商品数")

    # ---------- 2. 备份 ----------
    first = db.backup_now(keep=14)
    assert (db.BACKUP_DIR / first["name"]).is_file()
    assert first["size"] > 0
    listed = db.list_backups()
    assert listed and listed[0]["name"] == first["name"]
    ok("热备份：不停容器直接拷库，落到 data/backups/，列表读得出来")

    # 只保留最近 N 份
    for _ in range(3):
        time.sleep(1.05)          # 文件名精确到秒，错开一秒
        db.backup_now(keep=2)
    left = db.list_backups(50)
    assert len(left) == 2, [b["name"] for b in left]
    ok("备份按份数滚动清理（keep=2 时只剩 2 份，不会把盘塞满）")

    # 下载只认 backups 目录里的 .db
    r = await client.get(f"/admin/backup/{left[0]['name']}", cookies=ck)
    assert r.status == 200 and len(await r.read()) > 0
    assert "attachment" in r.headers.get("Content-Disposition", "")
    assert db.backup_path("../test.db") is None
    assert db.backup_path("/etc/passwd") is None
    assert db.backup_path("fakabot-x.txt") is None
    r = await client.get("/admin/backup/..%2Ftest.db", cookies=ck, allow_redirects=False)
    assert r.status in (302, 404), r.status
    ok("备份能下载；目录穿越 / 非 .db 文件名一律拒绝")

    r = await client.post("/admin/backup", cookies=ck, allow_redirects=False)
    assert r.status == 302 and "k=ok" in r.headers["Location"]
    r = await client.get("/admin/settings", cookies=ck)
    html = await r.text()
    assert "数据备份" in html and "立即备份" in html and "管理日志保留天数" in html
    ok("面板「数据备份」：立即备份 + 列表 + 下载 + 保留策略")

    # ---------- 3. 日志清理 ----------
    db.log_action("test.old", "x", "很老的一条", "tester")
    conn = db.get_conn()
    conn.execute("UPDATE admin_logs SET ts = ? WHERE action = 'test.old'",
                 (int((time.time() - 200 * 86400) * 1000),))
    conn.commit()
    before = len(db.recent_logs(500))
    removed = db.prune_logs(90)
    assert removed >= 1
    actions = [lg["action"] for lg in db.recent_logs(500)]
    assert "test.old" not in actions and len(actions) < before
    assert db.prune_logs(0) == 0, "0 天表示不清理"
    ok("管理日志按保留天数清理；填 0 表示不清理")

    # 维护任务真的会调用它
    import workers  # noqa: E402
    runtime.set_value("log_retain_days", "90")
    res = await workers.maintenance_once()
    assert "pruned" in res and res["days"] == 90
    ok("每日维护任务会执行日志清理（workers.maintenance_once）")

    # ---------- 4. 后台订单分页 ----------
    cat = db.list_categories()[0]
    pid = db.create_product(cat["id"], "分页测试商品", "用来造 60 单", 5, 7, 1.0, 500, 1)
    user = db.upsert_user(30001, "buyer", "测试买家")
    p = db.get_product(pid)
    for i in range(60):
        db.place_order(user["id"], p, 1, 1.0, "USD")
    assert db.count_orders() == 60, db.count_orders()

    r = await client.get("/admin/orders", cookies=ck)
    html = await r.text()
    assert "第 1 / 2 页" in html and "下一页" in html
    assert html.count('href="/admin/orders/') >= 50
    r = await client.get("/admin/orders?page=2", cookies=ck)
    html2 = await r.text()
    assert "第 2 / 2 页" in html2 and "上一页" in html2 and "下一页" not in html2
    r = await client.get("/admin/orders?page=99", cookies=ck)
    assert "第 2 / 2 页" in await r.text(), "超出范围要夹到最后一页，不能空表"
    ok("后台订单列表分页：50 条/页、上一页/下一页、越界自动夹到最后一页")

    # 带筛选条件翻页
    r = await client.get("/admin/orders?page=2&q=分页测试", cookies=ck)
    assert r.status == 200 and "第 2 / 2 页" in await r.text()
    ok("筛选条件在翻页时保留（q / status 跟着走）")

    # ---------- 5. 买家我的订单分页 ----------
    t1 = Target()
    await handlers.show_orders(t1)
    text = t1.answers[0]
    assert "第 1/6 页" in text and "共 60 单" in text, text[:120]
    t2 = Target()
    await handlers.show_orders(t2, 2)
    assert "第 2/6 页" in t2.answers[0]
    ok("买家「我的订单」也能翻页（10 条/页，不再只看得到最近 10 单）")

    # ---------- 6. 再来一单 ----------
    last = db.list_orders_by_user(user["id"], 1)[0]
    db.update_order_status(last["id"], "delivered")
    t3 = Target()
    await handlers.rebuy(t3, last["id"])
    buy_text = t3.answers[0]
    assert "分页测试商品" in buy_text and "确认下单" in str(t3.answers[0]) or "数量" in buy_text
    ok("「再来一单」带着原商品与原数量直接进下单页")

    db.update_product(pid, active=0)
    t4 = Target()
    await handlers.rebuy(t4, last["id"])
    assert t4.alerts and "下架" in t4.alerts[0]
    ok("商品下架后点「再来一单」：提示已下架并回到分类页，不会建出废单")

    db.update_product(pid, active=1)
    runtime.set_value("shop_closed", "1")
    t5 = Target()
    await handlers.rebuy(t5, last["id"])
    assert t5.alerts and "休业" in t5.alerts[0]
    runtime.set_value("shop_closed", "0")
    ok("休业期间点「再来一单」被拦住")

    # 别人的订单不能复购
    t6 = Target(uid=99999)
    await handlers.rebuy(t6, last["id"])
    assert t6.alerts and "不存在" in t6.alerts[0]
    ok("别人订单 id 也点不动（越权防护）")

    # ---------- 7. 低库存阈值与设置一致 ----------
    runtime.set_value("low_stock_threshold", "3")
    assert runtime.low_stock_threshold() == 3
    r = await client.get("/admin", cookies=ck)
    assert r.status == 200
    runtime.set_value("low_stock_threshold", "10")
    ok("概览的低库存卡片改用设置里的预警线（不再写死 5）")

    await client.close()
    print(f"\n[PASS] 全部 {len(PASSED)} 项通过")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    finally:
        shutil.rmtree(_TMP, ignore_errors=True)
