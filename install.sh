#!/usr/bin/env bash
# FakaBot 一键安装
#
#   ./install.sh              交互式（会问 BOT_TOKEN 等）
#   ./install.sh --yes        非交互：沿用已有 .env，没有就复制模板
#   ./install.sh --no-cron    不装「自动更新」定时任务
#
# 做完之后：docker compose ps 里 bot 是 Up，面板在 http://<地址>:8899/admin
set -euo pipefail
cd "$(dirname "$0")"

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; BLUE='\033[0;34m'; NC='\033[0m'
ASSUME_YES=0
WANT_CRON=1
for arg in "$@"; do
  case "$arg" in
    --yes|-y) ASSUME_YES=1 ;;
    --no-cron) WANT_CRON=0 ;;
    -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
    *) echo -e "${RED}未知参数：$arg${NC}"; exit 1 ;;
  esac
done

step() { echo -e "\n${BLUE}== $* ==${NC}"; }
ok()   { echo -e "${GREEN}✅ $*${NC}"; }
die()  { echo -e "${RED}❌ $*${NC}"; exit 1; }

ask() {  # ask "提示" "默认值" -> 打印回答
  local prompt="$1" def="${2:-}" ans
  if [ "$ASSUME_YES" = "1" ] || [ ! -t 0 ]; then echo "$def"; return; fi
  if [ -n "$def" ]; then read -rp "$prompt [$def]: " ans; else read -rp "$prompt: " ans; fi
  echo "${ans:-$def}"
}

# ---------- 1. 环境检查 ----------
step "1/6 检查环境"
command -v docker >/dev/null 2>&1 || die "没装 Docker。先跑：curl -fsSL https://get.docker.com | sh"
docker compose version >/dev/null 2>&1 || die "docker compose 插件不可用，升级 Docker 到 20.10+"
ok "Docker $(docker --version | awk '{print $3}' | tr -d ,)"

if [ ! -f docker-compose.yml ] || [ ! -f Dockerfile ]; then
  die "请在仓库根目录执行（找不到 docker-compose.yml / Dockerfile）"
fi

# ---------- 2. 生成 .env ----------
step "2/6 配置 .env"
if [ -f .env ]; then
  ok "已有 .env，沿用（要重配就先 mv .env .env.bak）"
else
  [ -f .env.production.example ] || die "找不到 .env.production.example"
  BOT_TOKEN="$(ask 'BOT_TOKEN（@BotFather 拿）')"
  [ -n "$BOT_TOKEN" ] || die "BOT_TOKEN 不能为空"
  ADMIN_TG_ID="$(ask 'ADMIN_TG_ID（你的 Telegram 数字 ID）')"
  [ -n "$ADMIN_TG_ID" ] || die "ADMIN_TG_ID 不能为空"
  ADMIN_PASSWORD="$(ask '面板访问密码（至少 6 位）' '123456')"
  EPUSDT_URL="$(ask 'Bepusdt 网关地址' 'http://127.0.0.1:8080')"
  EPUSDT_AUTH_TOKEN="$(ask 'Bepusdt AUTH_TOKEN' '')"
  NOTIFY_URL="$(ask '公网回调地址（可留空，之后在面板填）' '')"
  PROXY_URL="$(ask 'Telegram 代理（海外 VPS 留空）' '')"
  # 生成登录链接要用；留空的话 bot 只能用监听地址拼，链接会打不开
  DETECTED_IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
  DEFAULT_BASE="http://${DETECTED_IP:-127.0.0.1}:8899"
  BASE_URL="$(ask '对外地址（公网 IP 或域名，生成登录链接用）' "$DEFAULT_BASE")"

  cat > .env <<EOF
# 由 install.sh 生成。面板「设置 → 环境」/「支付」页改的值会覆盖这里
BOT_TOKEN=${BOT_TOKEN}
ADMIN_TG_ID=${ADMIN_TG_ID}
ADMIN_PASSWORD=${ADMIN_PASSWORD}
DB_PATH=data/fakabot.db
ORDER_EXPIRE_MINUTES=15

EPUSDT_URL=${EPUSDT_URL}
EPUSDT_AUTH_TOKEN=${EPUSDT_AUTH_TOKEN}
PAYMENT_ENABLED=1
HTTP_HOST=0.0.0.0
HTTP_PORT=8899
# 对外地址：/admin 登录链接、支付回调地址都用它（0.0.0.0 是监听地址，不能当链接用）
ADMIN_BASE_URL=${BASE_URL}
NOTIFY_URL=${NOTIFY_URL}
PROXY_URL=${PROXY_URL}
UPDATE_CHECK_MINUTES=5
EOF
  chmod 600 .env
  ok ".env 已生成（权限 600）"
fi

# ---------- 3. 版本戳 + data 目录权限 ----------
step "3/6 写入构建版本、准备数据目录"
{
  git rev-parse HEAD 2>/dev/null || echo unknown
  date +%s
} > .build-info
ok "版本 $(head -1 .build-info | cut -c1-7)"

# 容器以 UID 10001（非 root）运行，宿主机上的 data/ 必须让它能写
mkdir -p data
if [ "$(id -u)" = "0" ]; then
  chown -R 10001:10001 data 2>/dev/null && ok "data/ 归属已交给容器用户 10001" \
    || echo -e "${YELLOW}⚠️  chown data 失败，容器可能写不了数据库${NC}"
else
  echo -e "${YELLOW}⚠️  不是 root：如果容器起不来（data 写不进去），用 root 跑一次：sudo chown -R 10001:10001 data${NC}"
fi

# ---------- 4. 构建并启动 ----------
step "4/6 构建镜像并启动（第一次要几分钟）"
docker compose up -d --build
ok "容器已启动"

# ---------- 5. 健康检查 ----------
step "5/6 等它起来"
PORT="$(grep -E '^HTTP_PORT=' .env | cut -d= -f2- || echo 8899)"
PORT="${PORT:-8899}"
for i in $(seq 1 30); do
  if python3 - "$PORT" <<'PY' 2>/dev/null
import sys, urllib.request
port = sys.argv[1]
r = urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=2)
sys.exit(0 if r.status == 200 else 1)
PY
  then ok "健康检查通过（/healthz 200）"; HEALTHY=1; break; fi
  sleep 2
done
if [ "${HEALTHY:-0}" != "1" ]; then
  echo -e "${YELLOW}⚠️  60 秒内没等到健康检查，先看日志：${NC}"
  docker compose logs --tail=40
fi

# ---------- 6. 可选：自动更新 ----------
step "6/6 自动更新（可选）"
if [ "$WANT_CRON" = "1" ] && [ "$ASSUME_YES" = "0" ]; then
  ANS="$(ask '装「每 5 分钟自动拉代码重建」的定时任务吗？(y/N)' 'n')"
  case "$ANS" in [yY]*) WANT_CRON=1 ;; *) WANT_CRON=0 ;; esac
fi
if [ "$WANT_CRON" = "1" ]; then
  chmod +x autoupdate.sh update.sh 2>/dev/null || true
  ./autoupdate.sh --install-cron || echo -e "${YELLOW}定时任务没装上，可以之后手动跑 ./autoupdate.sh --install-cron${NC}"
else
  echo "跳过。之后想开：./autoupdate.sh --install-cron"
fi

# ---------- 收尾 ----------
IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
IP="${IP:-<服务器IP>}"
echo ""
echo -e "${GREEN}===== 安装完成 =====${NC}"
echo -e "管理面板   ${BLUE}http://${IP}:${PORT}/admin${NC}"
echo -e "健康检查   http://${IP}:${PORT}/healthz"
echo -e "登录方式   在 Telegram 给 bot 发 ${YELLOW}/admin${NC}，拿一次性登录链接（24 小时有效）"
echo -e "面板密码   ${YELLOW}$(grep -E '^ADMIN_PASSWORD=' .env | cut -d= -f2-)${NC}  ← 登录后记得改"
echo -e "看日志     docker compose logs -f"
echo -e "改配置     面板「设置 → 环境」/「支付」页，或直接改 .env 后 ${YELLOW}./update.sh${NC}"
echo -e "卸载       ./uninstall.sh"
