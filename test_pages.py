"""管理后台各页面冒烟测试。"""
import asyncio

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

import admin_auth
import admin_web
import db
from config import ADMIN_TG_ID


async def main() -> None:
    db.get_conn()
    app = web.Application()
    admin_web.setup_routes(app)
    client = TestClient(TestServer(app))
    await client.start_server()
    ck = {admin_web.COOKIE_NAME: admin_auth.make_session(ADMIN_TG_ID)}

    for path in [
        "/admin", "/admin/products", "/admin/products/new",
        "/admin/orders", "/admin/users", "/admin/settings", "/admin/categories",
    ]:
        r = await client.get(path, cookies=ck)
        print(path, "->", r.status)
        assert r.status == 200, path
    print("[PASS] pages")

    r = await client.post(
        "/admin/products/new",
        data={"name": "测试新增", "description": "d", "category_id": "1",
              "flow_gb": "5", "days": "7", "price": "1.5", "stock": "10"},
        cookies=ck, allow_redirects=False,
    )
    assert r.status == 302
    print("[PASS] create product")

    r = await client.post("/admin/products/1/edit",
        data={"name": "改名", "description": "d", "category_id": "1",
              "flow_gb": "", "days": "3", "price": "2.0", "stock": "5"},
        cookies=ck, allow_redirects=False)
    assert r.status == 302
    print("[PASS] edit product")

    r = await client.post("/admin/categories/new",
        data={"name": "新分类", "sort": "20"}, cookies=ck, allow_redirects=False)
    assert r.status == 302
    print("[PASS] create category")

    r = await client.post("/admin/settings/password",
        data={"password": "newpass123", "password2": "newpass123"},
        cookies=ck, allow_redirects=False)
    assert r.status == 302
    assert admin_auth.verify_password("newpass123")
    print("[PASS] change password")

    r = await client.get("/admin/orders", cookies=ck)
    assert r.status == 200
    r = await client.get("/admin/users?q=test", cookies=ck)
    assert r.status == 200
    print("[PASS] search pages")

    r = await client.get("/admin/orders/export", cookies=ck)
    assert r.status == 200 and "text/csv" in r.headers.get("Content-Type", "")
    print("[PASS] orders export csv")

    r = await client.get("/admin/users/999", cookies=ck)
    assert r.status == 200
    print("[PASS] user detail")

    await client.close()
    print("[PASS] all pages smoke passed")


if __name__ == "__main__":
    asyncio.run(main())
