"""后台任务：订单超时关闭（释放预留库存，并通知买家）。

只做一件事，但它是"发卡"链路的保险丝：没有它，pending 订单会永久占着库存，
用户半小时后再付款照样能成功，而库存/价格可能早就变了。
"""
import asyncio
import logging

import db
import notify
import runtime

log = logging.getLogger("fakabot.worker")


async def expire_once() -> list:
    ttl = runtime.order_expire_minutes()
    orders = db.expire_pending_orders(ttl)
    for order in orders:
        user = db.get_user_by_order(order["id"])
        if not user:
            continue
        await notify.send(
            user["tg_id"],
            f"⌛ 订单 <code>{order['order_no']}</code> 超过 {ttl} 分钟未支付，已自动关闭。\n"
            f"库存已释放，需要的话重新下单即可。",
        )
    if orders:
        log.info("expired %d pending orders", len(orders))
    return orders


async def expire_loop(interval: int = 60) -> None:
    while True:
        try:
            await expire_once()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - 一轮失败不能停掉循环
            log.exception("expire worker failed")
        await asyncio.sleep(interval)
