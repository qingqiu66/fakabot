"""FakaBot 入口：同时启动 aiogram 长轮询 + HTTP 回调服务。"""
import asyncio
import logging

import aiohttp
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiohttp import web

import config
import db
import runtime
from handlers import router
from http_server import create_app, set_bot
from updater import check_loop
from workers import expire_loop, maintenance_loop


async def main() -> None:
    db.get_conn()  # 初始化数据库 + 种子数据

    # 这些都能在面板「设置 → 环境」改；改完要重启进程（面板有「保存并重启」）
    bot_token = runtime.bot_token()
    if not bot_token:
        raise RuntimeError(
            "缺少 BOT_TOKEN。运行 ./install.sh 生成 .env，或直接填在面板「设置 → 环境」。"
        )
    proxy = runtime.proxy_url()
    host, port = runtime.http_host(), runtime.http_port()

    # Telegram 在大陆需走代理；代理留空则直连
    session = AiohttpSession(proxy=proxy) if proxy else None
    runner = None
    try:
        bot = Bot(
            token=bot_token,
            default=DefaultBotProperties(parse_mode="HTML"),
            session=session,
        )
        dp = Dispatcher()
        dp.include_router(router)
        set_bot(bot)

        # HTTP 回调服务（接收 USDT 到账通知）
        web_app = create_app()
        runner = web.AppRunner(web_app)
        await runner.setup()
        site = web.TCPSite(runner, host, port)
        await site.start()
        logging.info(f"🔔 支付回调服务: http://{host}:{port}/epusdt/notify")

        await bot.set_my_commands(
            [
                {"command": "start", "description": "开始 / 主菜单"},
                {"command": "shop", "description": "选购 eSIM 套餐"},
                {"command": "orders", "description": "我的订单"},
                {"command": "admin", "description": "管理面板"},
                {"command": "help", "description": "使用帮助"},
                {"command": "version", "description": "版本信息"},
            ]
        )

        logging.info("🤖 FakaBot 已启动（long polling）...")
        logging.info(f"   数据库: {config.DB_PATH}")
        logging.info(f"   支付网关: {runtime.pay_config()['url']}")
        if proxy:
            logging.info(f"   代理: {proxy}")

        # 订单超时关闭：释放预留库存 + 通知买家（每 60 秒一轮）
        asyncio.create_task(expire_loop())
        # 版本检查：每 5 分钟问一次 GitHub，有新版本推给管理员（不自动改代码）
        asyncio.create_task(check_loop())
        # 数据维护：每天清一次过期的管理日志
        asyncio.create_task(maintenance_loop())
        # 对外地址：没手动配就自动探一次（/admin 链接要用）
        asyncio.create_task(runtime.autodetect_loop())

        await dp.start_polling(bot)
    finally:
        if runner:
            await runner.cleanup()
        if session:
            await session.close()


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logging.info("已停止")
