import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_TG_ID = int(os.getenv("ADMIN_TG_ID", "0") or "0")
DB_PATH = os.getenv("DB_PATH", str(BASE_DIR / "data" / "fakabot.db"))
ORDER_EXPIRE_MINUTES = int(os.getenv("ORDER_EXPIRE_MINUTES", "15"))

# ===== USDT 支付网关（EPUSDT / Bepusdt）=====
# 网关地址（本地测试指向 mock_epusdt，生产指向真实 Bepusdt 容器）
EPUSDT_URL = os.getenv("EPUSDT_URL", "http://127.0.0.1:8080")
# 网关认证 Token（Bepusdt 的 AUTH_TOKEN）
EPUSDT_AUTH_TOKEN = os.getenv("EPUSDT_AUTH_TOKEN", "123234")

# bot 自己的 HTTP 回调服务（接收网关到账通知）
HTTP_HOST = os.getenv("HTTP_HOST", "127.0.0.1")
HTTP_PORT = int(os.getenv("HTTP_PORT", "8899"))
# 回调地址；留空则自动 = http://{HTTP_HOST}:{HTTP_PORT}/epusdt/notify
NOTIFY_URL = os.getenv("NOTIFY_URL", "")

# Telegram 代理（大陆需走代理，如 Clash 的 http://127.0.0.1:7890；留空则直连）
PROXY_URL = os.getenv("PROXY_URL", "http://127.0.0.1:7890")

# 支付开关：1=走 BEpusdt 网关，0=测试模式（下单不发起支付，直接落库）
PAYMENT_ENABLED = os.getenv("PAYMENT_ENABLED", "0") == "1"

# 交易类型（BEpusdt trade-type）：usdt.bep20 / usdt.trc20 / usdt.erc20 / usdc.polygon 等
TRADE_TYPE = os.getenv("TRADE_TYPE", "usdt.bep20")
# 计价法币（网关 amount 的单位）：USD / CNY
PAY_FIAT = os.getenv("PAY_FIAT", "USD")
# 美元→人民币汇率（法币设为 CNY 时按它换算；面板里也能改）
CNY_PER_USD = float(os.getenv("CNY_PER_USD", "7.2"))

# ===== 管理后台 =====
# 管理后台访问密码（双击保护：Telegram 管理员身份 + 此密码）
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "123456")
# 临时登录链接有效期（小时）
ADMIN_TOKEN_TTL_HOURS = int(os.getenv("ADMIN_TOKEN_TTL_HOURS", "24"))
# 管理后台对外地址（生成链接用），留空则用 http://HTTP_HOST:HTTP_PORT
ADMIN_BASE_URL = os.getenv("ADMIN_BASE_URL", "")

# ===== 自动更新检查 =====
# 从哪个仓库查最新提交（owner/repo）
GITHUB_REPO = os.getenv("GITHUB_REPO", "qingqiu66/qqfakabot")
GITHUB_BRANCH = os.getenv("GITHUB_BRANCH", "master")
# 公开仓库不需要 token；私有仓库或撞 GitHub 限速时填一个（只读权限即可）
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")
# 多久查一次（分钟），0 = 关掉自动检查
UPDATE_CHECK_MINUTES = int(os.getenv("UPDATE_CHECK_MINUTES", "5") or "0")
