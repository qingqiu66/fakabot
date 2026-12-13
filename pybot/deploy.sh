#!/usr/bin/env bash
set -euo pipefail

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; NC='\033[0m'

echo -e "${GREEN}===== FakaBot 一键部署 =====${NC}"

# 1. 检查 Docker
if ! command -v docker >/dev/null 2>&1; then
  echo -e "${RED}❌ 未检测到 Docker，请先安装：curl -fsSL https://get.docker.com | sh${NC}"
  exit 1
fi
docker compose version >/dev/null 2>&1 || { echo -e "${RED}❌ 缺少 docker compose 插件，请升级 Docker${NC}"; exit 1; }

# 2. 读取配置
echo -e "${YELLOW}请输入配置（带 [] 的可直接回车用默认值）${NC}"
read -rp "BOT_TOKEN: " BOT_TOKEN
[ -z "$BOT_TOKEN" ] && { echo -e "${RED}❌ BOT_TOKEN 不能为空${NC}"; exit 1; }
read -rp "ADMIN_TG_ID: " ADMIN_TG_ID
read -rp "EPUSDT_URL [http://127.0.0.1:8080]: " EPUSDT_URL; EPUSDT_URL=${EPUSDT_URL:-http://127.0.0.1:8080}
read -rp "EPUSDT_AUTH_TOKEN: " EPUSDT_AUTH_TOKEN
read -rp "NOTIFY_URL [http://127.0.0.1:8899/epusdt/notify]: " NOTIFY_URL; NOTIFY_URL=${NOTIFY_URL:-http://127.0.0.1:8899/epusdt/notify}
read -rp "PROXY_URL [留空=直连]: " PROXY_URL

# 3. 生成 .env
cat > .env <<EOF
BOT_TOKEN=${BOT_TOKEN}
ADMIN_TG_ID=${ADMIN_TG_ID}
DB_PATH=data/fakabot.db
ORDER_EXPIRE_MINUTES=15
EPUSDT_URL=${EPUSDT_URL}
EPUSDT_AUTH_TOKEN=${EPUSDT_AUTH_TOKEN}
HTTP_HOST=0.0.0.0
HTTP_PORT=8899
NOTIFY_URL=${NOTIFY_URL}
PAYMENT_ENABLED=1
PROXY_URL=${PROXY_URL}
EOF
echo -e "${GREEN}✅ .env 已生成${NC}"

# 4. 构建并启动
echo -e "${GREEN}正在构建镜像并启动...${NC}"
git rev-parse HEAD > .build-info 2>/dev/null || echo unknown > .build-info
date +%s >> .build-info
docker compose up -d --build

sleep 3
echo ""
docker compose ps
echo ""
echo -e "${GREEN}✅ 部署完成！${NC}"
echo -e "查看日志: ${YELLOW}docker compose logs -f${NC}"
echo -e "停止: ${YELLOW}docker compose down${NC}"
