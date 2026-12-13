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

网关地址 / 对接令牌 / 交易网络不再从模块常量取，而是每次调用读 runtime（面板可改，即改即生效）。
"""
import hashlib
import hmac
import json
import logging
import time

import aiohttp

import runtime


def _val_str(v) -> str:
    """参数值转签名字符串，对齐 Go 的 json 数字序列化风格。"""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        if v == int(v):
            return str(int(v))
        return str(v)
    return str(v)


def current_token(token: str | None = None) -> str:
    """当前生效的对接令牌；空字符串意味着谁都能伪造回调。"""
    if token is not None:
        return str(token)
    return str(runtime.pay_config()["token"] or "")


def sign(params: dict, token: str | None = None) -> str:
    secret = current_token(token)
    items = sorted(
        (k, _val_str(v)) for k, v in params.items() if v is not None and v != ""
    )
    raw = "&".join(f"{k}={v}" for k, v in items) + secret
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


def verify_sign(params: dict, token: str | None = None) -> bool:
    """验签。**令牌为空直接拒绝** —— 没有密钥时签名等于明文，谁都能伪造「已支付」。"""
    signature = params.get("signature")
    if not signature:
        return False
    secret = current_token(token)
    if not secret:
        logging.error("拒绝回调：EPUSDT_AUTH_TOKEN 未配置，签名无法校验（任何人都能伪造）")
        return False
    others = {k: v for k, v in params.items() if k != "signature"}
    return hmac.compare_digest(sign(others, secret), str(signature))


async def create_order(
    order_id: str,
    amount: float,
    notify_url: str | None = None,
    redirect_url: str | None = None,
    fiat: str | None = None,
    trade_type: str | None = None,
    name: str = "",
    url: str | None = None,
    token: str | None = None,
) -> dict:
    """创建 USDT 支付订单，返回网关 JSON（含收款地址 token 与应转 USDT）。"""
    cfg = runtime.pay_config()
    base = (url or cfg["url"] or "").rstrip("/")
    token = cfg["token"] if token is None else token
    fiat = (fiat or cfg["fiat"] or "USD").upper()
    trade_type = trade_type or cfg["trade_type"]

    if not base:
        return {"status_code": 0, "message": "未配置支付网关地址", "data": None}

    params = {
        "order_id": str(order_id),
        # 兜底也要是合法 URL：网关对 notify_url 做校验，缺协议/路径直接拒单
        "notify_url": runtime.normalize_notify_url(
            notify_url or cfg["notify_url"] or f"{base}/notify"
        ),
        "redirect_url": redirect_url or cfg["redirect_url"] or base,
        "amount": float(amount),
        "fiat": fiat,
        "trade_type": trade_type,
    }
    if name:
        params["name"] = name
    params["signature"] = sign(params, token)

    api = f"{base}/api/v1/order/create-transaction"
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                api, json=params, timeout=aiohttp.ClientTimeout(total=15)
            ) as resp:
                status = resp.status
                text = await resp.text()
    except Exception as exc:  # 网络不通 / 网关没起：noqa: BLE001
        return {
            "status_code": 0,
            "message": f"无法连接网关 {base}：{exc}",
            "data": None,
            "raw": "",
        }

    try:
        return json.loads(text)
    except Exception:
        return {"status_code": status, "message": "invalid json", "raw": text[:500]}


async def probe(trade_type: str | None = None) -> dict:
    """面板「测试连接」：先探网关可达性，再用签名下一笔 0.01 的测试单。

    返回 {ok, reachable, http_status, signed, probe_status, message}
    注意：真的会在网关上留一笔「连通性测试」订单（金额 0.01），mock 网关无所谓；
    生产上用完可以把那笔测试单手工关掉。
    """
    cfg = runtime.pay_config()
    out = {
        "ok": False,
        "reachable": False,
        "http_status": None,
        "token_set": bool(cfg["token"]),
        "probe_status": None,
        "message": "",
    }
    base = cfg["url"]
    if not base:
        out["message"] = "网关地址为空，先填地址再测"
        return out

    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(base, timeout=aiohttp.ClientTimeout(total=8)) as resp:
                out["http_status"] = resp.status
                out["reachable"] = True
    except Exception as exc:  # noqa: BLE001
        out["message"] = f"连不上 {base}：{exc}"
        return out

    resp = await create_order(
        f"PROBE{int(time.time())}",
        0.01,
        name="连通性测试",
        trade_type=trade_type or cfg["trade_type"],
    )
    out["probe_status"] = resp.get("status_code")
    out["message"] = str(resp.get("message") or resp.get("raw") or "")
    out["ok"] = resp.get("status_code") == 200 and bool(resp.get("data"))
    return out
