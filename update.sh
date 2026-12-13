#!/usr/bin/env bash
# 服务器一键更新：备份数据库 → 拉代码 → 重建镜像 → 重启 → 打印状态与日志
#
#   cd /opt/fakabot        # 换成你服务器上的实际目录
#   chmod +x update.sh           # 只需要第一次
#   ./update.sh
#
# 为什么必须 docker compose up -d --build：
#   static/*.css、static/*.js、admin_web.py 都打进镜像（Dockerfile 里 COPY . .），
#   只 restart 跑的还是旧镜像，界面不会变。
set -euo pipefail
cd "$(dirname "$0")"

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; NC='\033[0m'

command -v git >/dev/null 2>&1 || { echo -e "${RED}❌ 没有 git${NC}"; exit 1; }
docker compose version >/dev/null 2>&1 || { echo -e "${RED}❌ 没有 docker compose 插件${NC}"; exit 1; }

echo -e "${GREEN}===== FakaBot 更新 =====${NC}"
echo -e "${YELLOW}[0/4] 备份数据库${NC}"
if [ -d data ]; then
  docker compose stop bot >/dev/null 2>&1 || true
  BK="data-backup-$(date +%Y%m%d-%H%M%S)"
  cp -a data "$BK"
  echo "   已备份到 $BK"
else
  echo "   没有 data/ 目录，跳过（首次部署用 deploy.sh）"
fi

echo -e "${YELLOW}[1/4] 拉取代码${NC}"
git pull --ff-only

# 把这次构建对应的 commit 与时间写进镜像，面板「版本与更新」与 /version 靠它认版本
{
  git rev-parse HEAD 2>/dev/null || echo unknown
  date +%s
} > .build-info
echo "   构建版本: $(head -1 .build-info) @ $(date '+%F %T')"

echo -e "${YELLOW}[2/4] 重建镜像并启动${NC}"
# 容器以 UID 10001（非 root）运行：老部署的 data/ 是 root 建的，这里把归属交出去
# （已经是 10001 的话 chown 是无操作；不是 root 就跳过并提示）
if [ -d data ]; then
  chown -R 10001:10001 data 2>/dev/null || \
    echo -e "${YELLOW}   ⚠️  data/ 归属没改成 10001，容器可能写不了数据库；用 root 跑：chown -R 10001:10001 data${NC}"
fi
docker compose up -d --build

# 更新完成后清掉面板排的队（宿主机已经执行过了）
rm -f data/update.request

echo -e "${YELLOW}[3/4] 服务状态${NC}"
sleep 3
docker compose ps

echo -e "${YELLOW}[4/4] 最近日志${NC}"
docker compose logs --tail=40

echo ""
echo -e "${GREEN}✅ 更新完成${NC}"
echo -e "管理后台: $((grep -E '^ADMIN_BASE_URL=' .env 2>/dev/null | cut -d= -f2- | grep -v '^$') || echo 'http://<服务器IP>:8899')/admin"
echo -e "持续看日志: ${YELLOW}docker compose logs -f${NC}"
