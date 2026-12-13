"""运行时配置：数据库 admin_settings 优先，.env 兜底。

管理面板「支付」页写入这里，epusdt / handlers / http_server 每次调用都重新读，
所以改完立即生效 —— 不用改 .env，也不用重启进程。
.env 仍然是"首次启动的默认值"，清空 DB 里的键就回落到 .env。

键名统一 pay_ / order_ / shop_ 前缀，见 DEFAULTS。
"""
from __future__ import annotations

import logging
import time

import db
from config import (
    ADMIN_BASE_URL,
    ADMIN_TG_ID,
    BOT_TOKEN,
    CNY_PER_USD,
    EPUSDT_AUTH_TOKEN,
    EPUSDT_URL,
    HTTP_HOST,
    HTTP_PORT,
    NOTIFY_URL,
    ORDER_EXPIRE_MINUTES,
    PAY_FIAT,
    PAYMENT_ENABLED,
    PROXY_URL,
    TRADE_TYPE,
    UPDATE_CHECK_MINUTES,
)

# 交易网络（BEpusdt trade-type）→ 展示名；面板下拉与 bot 支付键盘共用这份
TRADE_TYPES: list[tuple[str, str]] = [
    ("usdt.bep20", "BSC (BEP20)"),
    ("usdt.trc20", "TRON (TRC20)"),
    ("usdt.erc20", "Ethereum (ERC20)"),
    ("usdt.arbitrum", "Arbitrum"),
    ("usdt.polygon", "Polygon"),
    ("usdt.aptos", "Aptos"),
    ("usdt.plasma", "Plasma"),
    ("usdc.polygon", "USDC (Polygon)"),
]

TRADE_TYPE_LABEL = dict(TRADE_TYPES)

# key -> .env 兜底值
DEFAULTS: dict[str, str] = {
    "pay_enabled": "1" if PAYMENT_ENABLED else "0",
    "pay_gateway_url": EPUSDT_URL,
    "pay_auth_token": EPUSDT_AUTH_TOKEN,
    # 单选时代的默认网络（保留做兜底），多选用 pay_trade_types（逗号分隔）
    "pay_trade_type": TRADE_TYPE,
    "pay_trade_types": TRADE_TYPE,
    "pay_fiat": PAY_FIAT,
    "pay_rate": f"{CNY_PER_USD:g}",
    "pay_notify_url": NOTIFY_URL,
    "pay_redirect_url": f"http://{HTTP_HOST}:{HTTP_PORT}/paid",
    "order_expire_minutes": str(ORDER_EXPIRE_MINUTES),
    "shop_closed": "0",
    # 风控：待付单上限（防止刷单占库存 / 占金额尾号）
    "max_pending_orders": "3",
    "max_unpaid_per_hour": "8",
    # 低库存预警：卡密池可用数 ≤ 这个值就提醒管理员补货
    "low_stock_threshold": "10",
    # 联系客服
    "support_enabled": "1",
    "support_hours": "09:00-23:00",   # 留空 = 全天在线
    "support_links": "",              # 每行一个：名称|https://t.me/xxx
    "support_faq": "",                # 每行一个：问题|答案
    # 数据维护
    "backup_keep": "14",              # 保留最近几份自动备份
    "log_retain_days": "90",          # 管理日志保留天数，0 = 不清理
    # 环境（.env 的这几项也能在面板「设置 → 环境」改；改了要重启才生效）
    "env_bot_token": BOT_TOKEN,
    "env_admin_tg_id": str(ADMIN_TG_ID or ""),
    "env_proxy_url": PROXY_URL,
    "env_http_host": HTTP_HOST,
    "env_http_port": str(HTTP_PORT),
    "env_base_url": ADMIN_BASE_URL,      # 对外地址（https://your.domain 或 http://1.2.3.4:8899）
    "env_update_check_minutes": str(UPDATE_CHECK_MINUTES),
}

# 面板里"只读展示"的键说明
LABELS = {
    "pay_enabled": "支付总开关",
    "pay_gateway_url": "网关地址",
    "pay_auth_token": "对接令牌",
    "pay_trade_type": "默认交易网络",
    "pay_fiat": "计价法币",
    "pay_rate": "USD→CNY 汇率",
    "pay_notify_url": "到账回调地址",
    "pay_redirect_url": "支付完成跳转",
    "order_expire_minutes": "订单有效期（分钟）",
    "shop_closed": "店铺休业",
}


# ---------- 读写 ----------

def get(key: str, default: str | None = None) -> str:
    """DB 有值用 DB，否则用 DEFAULTS（.env），再否则用传入 default。"""
    value = db.get_setting(key)
    if value is not None:
        return value
    if key in DEFAULTS:
        return DEFAULTS[key]
    return "" if default is None else default


def set_value(key: str, value: str) -> None:
    db.set_setting(key, str(value))


def set_many(pairs: dict[str, str]) -> None:
    for k, v in pairs.items():
        set_value(k, v)


def reset(key: str) -> None:
    db.delete_setting(key)


def get_int(key: str, default: int = 0) -> int:
    try:
        return int(float(get(key)))
    except (TypeError, ValueError):
        return default


def get_float(key: str, default: float = 0.0) -> float:
    try:
        return float(get(key))
    except (TypeError, ValueError):
        return default


def get_bool(key: str) -> bool:
    return get(key).strip().lower() in ("1", "true", "yes", "on")


# ---------- 支付 ----------

def trade_types() -> list[str]:
    """启用的交易网络（面板勾选哪些就返回哪些，顺序按 TRADE_TYPES 表）。

    兼容老数据：只存了单选的 pay_trade_type 时，当成"只勾了这一个"。
    """
    raw = get("pay_trade_types") or ""
    picked = {p.strip() for p in raw.split(",") if p.strip()}
    valid = [code for code, _ in TRADE_TYPES if code in picked]
    if valid:
        return valid
    single = (get("pay_trade_type") or TRADE_TYPE).strip()
    return [single] if single in TRADE_TYPE_LABEL else [TRADE_TYPES[0][0]]


def set_trade_types(codes: list[str]) -> list[str]:
    """保存勾选的网络（按表顺序、去重、过滤未知），返回真正保存下来的列表。"""
    picked = [code for code, _ in TRADE_TYPES if code in set(codes)]
    if not picked:
        picked = [TRADE_TYPES[0][0]]
    set_many({
        "pay_trade_types": ",".join(picked),
        "pay_trade_type": picked[0],   # 兼容旧字段：拿第一个当默认
    })
    return picked


def pay_config() -> dict:
    """当前生效的支付配置（每次调用都读，改完即生效）。"""
    fiat = (get("pay_fiat") or "USD").upper()
    if fiat not in ("USD", "CNY"):
        fiat = "USD"
    enabled_types = trade_types()
    trade_type = enabled_types[0]
    return {
        "enabled": get_bool("pay_enabled"),
        "url": get("pay_gateway_url").strip().rstrip("/"),
        "token": get("pay_auth_token"),
        "trade_types": enabled_types,
        "trade_type": trade_type,
        "trade_type_label": TRADE_TYPE_LABEL.get(trade_type, trade_type),
        "trade_type_labels": [TRADE_TYPE_LABEL.get(c, c) for c in enabled_types],
        "fiat": fiat,
        "rate": get_float("pay_rate", 7.2) or 7.2,
        "notify_url": get("pay_notify_url").strip(),
        "redirect_url": get("pay_redirect_url").strip(),
        "expire_minutes": max(1, get_int("order_expire_minutes", 15)),
    }


def pay_enabled() -> bool:
    return get_bool("pay_enabled")


def shop_closed() -> bool:
    return get_bool("shop_closed")


def order_expire_minutes() -> int:
    return max(1, get_int("order_expire_minutes", 15))


def max_pending_orders() -> int:
    """同一用户同时挂着的待付单上限。"""
    return max(1, get_int("max_pending_orders", 3))


def max_unpaid_per_hour() -> int:
    """同一用户一小时内可创建的待付单上限。"""
    return max(1, get_int("max_unpaid_per_hour", 8))


def low_stock_threshold() -> int:
    """卡密池可用数低于等于该值时提醒管理员；0 = 关闭预警。"""
    return max(0, get_int("low_stock_threshold", 10))


def backup_keep() -> int:
    """自动备份保留份数，最少 1 份。"""
    return max(1, get_int("backup_keep", 14))


def log_retain_days() -> int:
    """管理日志保留天数；0 = 不清理。"""
    return max(0, get_int("log_retain_days", 90))


# ---------- 环境（.env 项，面板可改；改完需要重启才生效的那几个） ----------

def bot_token() -> str:
    return str(get("env_bot_token", BOT_TOKEN) or "").strip()


def admin_tg_id() -> int:
    """管理员 Telegram ID。填了非法值就回落到 .env，避免把自己锁在门外。"""
    val = get_int("env_admin_tg_id", 0)
    return val if val > 0 else int(ADMIN_TG_ID or 0)


def proxy_url() -> str:
    return str(get("env_proxy_url", PROXY_URL) or "").strip()


def http_host() -> str:
    return str(get("env_http_host", HTTP_HOST) or "").strip() or "127.0.0.1"


def http_port() -> int:
    val = get_int("env_http_port", 0)
    return val if 1 <= val <= 65535 else int(HTTP_PORT)


def update_check_minutes() -> int:
    """自动检查更新的间隔（分钟）；0 = 关闭。"""
    return max(0, get_int("env_update_check_minutes", UPDATE_CHECK_MINUTES))


_BIND_ALL = {"0.0.0.0", "::", "[::]", "*", ""}


def host_for_url() -> str:
    """拿来做链接的主机名。

    `0.0.0.0` 只是「监听所有网卡」，不是能访问的地址 —— 拼进链接就是废链接，
    所以退回本机的局域网 IP。
    """
    host = http_host()
    return local_lan_ip() if host in _BIND_ALL else host


def local_lan_ip() -> str:
    """本机对外网卡的 IP（UDP 连接不发包，只是让内核选路）。"""
    try:
        import socket

        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
        finally:
            s.close()
        return ip if ip and ip != "0.0.0.0" else "127.0.0.1"
    except Exception:  # noqa: BLE001 - 没网卡就退回本地
        return "127.0.0.1"


K_AUTO_BASE = "auto_base_url"


def auto_base_url() -> str:
    """自动识别出来的对外地址（启动探测 / 从面板访问记录里学）。"""
    return str(get(K_AUTO_BASE, "") or "").strip().rstrip("/")


def note_request_host(host: str, scheme: str = "http") -> None:
    """从访问面板的请求里学对外地址。

    只让已登录的请求进来（调用方保证），这样 Host 头就是你自己真正在用的地址。
    本机回环访问不学 —— 那不能代表对外地址。
    """
    if base_url_configured():
        return
    host = (host or "").strip()
    if not host:
        return
    hostname = host.split(":")[0].strip("[]").lower()
    if hostname in ("localhost", "127.0.0.1", "0.0.0.0", "::1"):
        return
    base = f"{(scheme or 'http').strip()}://{host}".rstrip("/")
    if auto_base_url() != base:
        set_value(K_AUTO_BASE, base)


# 多个回显服务轮流试：国内/国外网络能通的各不相同
IP_ECHO_URLS = (
    "https://ipv4.icanhazip.com",
    "https://api-ipv4.ip.sb/ip",
    "https://v4.ident.me",
    "http://ip-api.com/line/?fields=query",
    "https://api.ipify.org",
)


def _valid_ip(text: str) -> str:
    """从回显内容里挑出 IP；只要 IPv4（IPv6 还得加方括号，没必要）。"""
    import re

    m = re.search(r"\b(\d{1,3}(?:\.\d{1,3}){3})\b", text or "")
    if not m:
        return ""
    ip = m.group(1)
    return ip if all(0 <= int(p) <= 255 for p in ip.split(".")) else ""


async def detect_public_base(timeout: float = 4.0) -> str:
    """启动后探一次公网 IP，让 /admin 链接先能用；探不到就算了。"""
    if base_url_configured() or auto_base_url():
        return auto_base_url()
    import aiohttp

    for url in IP_ECHO_URLS:
        try:
            async with aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=timeout)
            ) as s:
                async with s.get(url) as r:
                    ip = _valid_ip(await r.text())
        except Exception:  # noqa: BLE001 - 被墙/没网都正常，换下一个
            continue
        if ip:
            base = f"http://{ip}:{http_port()}"
            set_value(K_AUTO_BASE, base)
            logging.info("自动识别对外地址：%s", base)
            return base
    return ""


async def autodetect_loop() -> None:
    """启动时探一次；没探到就每半小时再试（网络恢复后能补上）。"""
    import asyncio

    await asyncio.sleep(3)
    while True:
        try:
            got = await detect_public_base()
            if got:
                return
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            logging.debug("自动识别对外地址失败", exc_info=True)
        await asyncio.sleep(1800)


def base_url_configured() -> bool:
    """有没有手动配过对外地址（ADMIN_BASE_URL / 面板「对外地址」）。"""
    return bool(str(get("env_base_url", ADMIN_BASE_URL) or "").strip())


def base_url() -> str:
    """对外地址：手动配置 → 自动识别 → http://本机IP:端口。"""
    configured = str(get("env_base_url", ADMIN_BASE_URL) or "").strip().rstrip("/")
    if configured:
        return configured
    auto = auto_base_url()
    if auto:
        return auto
    return f"http://{host_for_url()}:{http_port()}"


def normalize_notify_url(raw: str) -> str:
    """把用户填的回调地址补全成合法 URL。

    `199.188.100.183` → `http://199.188.100.183:8899/epusdt/notify`
    网关只认带协议、带 /epusdt/notify 路径的地址，缺一个就报「地址不合法」。
    """
    text = (raw or "").strip()
    if not text:
        return ""
    if "://" not in text:
        text = "http://" + text.lstrip("/")
    from urllib.parse import urlparse, urlunparse

    p = urlparse(text)
    scheme = p.scheme if p.scheme in ("http", "https") else "http"
    netloc = p.netloc
    if not netloc:
        return ""
    # 只填了裸 IP 没写端口：就是本机直连，补上面板端口
    import re as _re

    if ":" not in netloc and _re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}", netloc):
        netloc = f"{netloc}:{http_port()}"
    path = p.path or ""
    if path in ("", "/"):
        path = "/epusdt/notify"
    return urlunparse((scheme, netloc, path, "", p.query, ""))


def notify_url() -> str:
    """真正发给网关的回调地址（面板配的 → .env → 自动识别地址拼）。"""
    configured = normalize_notify_url(str(get("pay_notify_url", NOTIFY_URL) or ""))
    if configured:
        return configured
    return f"{base_url().rstrip('/')}/epusdt/notify"


# ---------- 联系客服 ----------

def support_enabled() -> bool:
    return get_bool("support_enabled")


def support_hours() -> tuple[int, int] | None:
    """营业时间 (起, 止) 小时，跨夜用 起>止 表示；空/写错返回 None = 全天。"""
    raw = get("support_hours", "").strip()
    if not raw:
        return None
    try:
        a, b = raw.replace("：", ":").split("-", 1)
        start = int(a.strip().split(":")[0])
        end = int(b.strip().split(":")[0])
    except (ValueError, AttributeError):
        return None
    if not (0 <= start <= 24 and 0 <= end <= 24) or start == end:
        return None
    return start, end


def support_online(now_hour: int | None = None) -> bool:
    """现在是否在客服在线时段内（服务器本地时间）。没设时段＝一直在线。"""
    span = support_hours()
    if span is None:
        return True
    hour = time.localtime().tm_hour if now_hour is None else now_hour
    start, end = span
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end      # 跨夜，比如 20-02


def support_pairs(key: str) -> list[tuple[str, str]]:
    """把 support_links / support_faq 这种「一行一条 名称|内容」解析成列表。"""
    out: list[tuple[str, str]] = []
    for line in str(get(key, "") or "").splitlines():
        line = line.strip()
        if not line or "|" not in line:
            continue
        left, right = line.split("|", 1)
        left, right = left.strip(), right.strip()
        if left and right:
            out.append((left[:40], right[:500]))
    return out


def to_fiat(amount: float, currency: str, fiat: str | None = None, rate: float | None = None) -> float:
    """把订单金额（商品币种）换成网关计价法币的数值。"""
    fiat = (fiat or pay_config()["fiat"]).upper()
    rate = rate if rate is not None else pay_config()["rate"]
    value = float(amount or 0)
    if currency == fiat:
        return round(value, 2)
    if currency == "USD" and fiat == "CNY":
        return round(value * rate, 2)
    if currency == "CNY" and fiat == "USD":
        return round(value / rate, 2) if rate else round(value, 2)
    return round(value, 2)


def masked_token(token: str | None = None) -> str:
    """面板展示用：只露前 4 后 2。"""
    raw = get("pay_auth_token") if token is None else (token or "")
    raw = str(raw or "")
    if not raw:
        return ""
    if len(raw) <= 8:
        return raw[:1] + "*" * max(1, len(raw) - 2) + raw[-1:]
    return f"{raw[:4]}…{raw[-2:]}"


def summary() -> list[dict]:
    """面板设置页用的键值总览（敏感值脱敏）。"""
    out = []
    for key, label in LABELS.items():
        value = get(key)
        if key == "pay_auth_token":
            value = masked_token(value)
        out.append({"key": key, "label": label, "value": value})
    return out
