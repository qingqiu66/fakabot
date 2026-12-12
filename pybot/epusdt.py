"""v03413/BEpusdt 支付网关对接（MD5 签名，兼容旧 EPUSDT 插件）。

接口:
  POST {EPUSDT_URL}/api/v1/order/create-transaction
  请求参数: order_id, notify_url, redirect_url(必填), amount(法币,可选),
            fiat(默认 CNY,支持 USD), trade_type(默认 usdt.trc20), name, signature
  签名: 非空参数(不含 signature)按 key ASCII 字典序 key=value& 拼接 + API Token，MD5 小写
        数字按 Go 风格转字符串(42.0 -> "42", 28.88 -> "28.88")

回调:
  POST notify_url，参数 trade_id/order_id/amount/actual_amount/token/block_transaction_id/status/signature
  验签同请求。status: 1=等待 2=成功 3=超时。成功时返回字符串 "success"。
"""
import hashlib
import json

import aiohttp

from config import EPUSDT_URL, EPUSDT_AUTH_TOKEN


def _val_str(v) -> str:
    """参数值转签名字符串，对齐 Go 的 json 数字序列化风格。"""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        if v == int(v):
            return str(int(v))
        return str(v)
    return str(v)


def sign(params: dict, token: str = EPUSDT_AUTH_TOKEN) -> str:
    items = sorted(
        (k, _val_str(v)) for k, v in params.items() if v is not None and v != ""
    )
    raw = "&".join(f"{k}={v}" for k, v in items) + token
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


def verify_sign(params: dict, token: str = EPUSDT_AUTH_TOKEN) -> bool:
    signature = params.get("signature")
    if not signature:
        return False
    others = {k: v for k, v in params.items() if k != "signature"}
    return sign(others, token) == str(signature)


async def create_order(
    order_id: str,
    amount: float,
    notify_url: str,
    redirect_url: str,
    fiat: str = "USD",
    trade_type: str = "usdt.trc20",
    name: str = "",
) -> dict:
    """创建 USDT 支付订单，返回网关 JSON（含收款地址 token 与应转 USDT）。"""
    params = {
        "order_id": str(order_id),
        "notify_url": notify_url,
        "redirect_url": redirect_url,
        "amount": amount,
        "fiat": fiat,
        "trade_type": trade_type,
    }
    if name:
        params["name"] = name
    params["signature"] = sign(params)

    url = f"{EPUSDT_URL.rstrip('/')}/api/v1/order/create-transaction"
    async with aiohttp.ClientSession() as session:
        async with session.post(
            url, json=params, timeout=aiohttp.ClientTimeout(total=15)
        ) as resp:
            status = resp.status
            text = await resp.text()

    try:
        return json.loads(text)
    except Exception:
        return {"status_code": status, "message": "invalid json", "raw": text[:500]}
