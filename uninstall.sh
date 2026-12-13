#!/usr/bin/env bash
# FakaBot 一键卸载
#
#   ./uninstall.sh            停容器、删容器和镜像；**保留** data/ 与 .env
#   ./uninstall.sh --purge    连数据、配置、备份、定时任务一起删（会二次确认）
#   ./uninstall.sh --purge --yes   不问了，直接删（危险操作，确认过再用）
set -euo pipefail
cd "$(dirname "$0")"

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; NC='\033[0m'
PURGE=0
ASSUME_YES=0
for arg in "$@"; do
  case "$arg" in
    --purge) PURGE=1 ;;
    --yes|-y) ASSUME_YES=1 ;;
    -h|--help) sed -n '2,8p' "$0"; exit 0 ;;
    *) echo -e "${RED}未知参数：$arg${NC}"; exit 1 ;;
  esac
done

confirm() {
  [ "$ASSUME_YES" = "1" ] && return 0
  local ans
  read -rp "$1 [y/N]: " ans
  case "$ans" in [yY]*) return 0 ;; *) return 1 ;; esac
}

echo -e "${YELLOW}===== FakaBot 卸载 =====${NC}"

# 1. 先看现在有什么
if command -v docker >/dev/null 2>&1 && [ -f docker-compose.yml ]; then
  echo "当前容器："
  docker compose ps 2>/dev/null || true
fi

# 2. 停并删容器
if confirm "停掉并删除容器？"; then
  docker compose down --remove-orphans 2>/dev/null || docker compose down 2>/dev/null || true
  echo -e "${GREEN}✅ 容器已删除${NC}"
else
  echo "取消，什么都没动"; exit 0
fi

# 3. 删镜像
if confirm "删掉构建出来的镜像？（下次装要重新 build）"; then
  docker image rm fakabot:latest 2>/dev/null || true
  echo -e "${GREEN}✅ 镜像已删除${NC}"
fi

if [ "$PURGE" != "1" ]; then
  echo ""
  echo -e "${GREEN}===== 卸载完成（数据还在）=====${NC}"
  echo -e "保留：data/（数据库、卡密、备份）、.env（配置）"
  echo -e "想连数据一起删：${YELLOW}./uninstall.sh --purge${NC}"
  echo -e "想重新装回来：${YELLOW}./install.sh${NC}"
  exit 0
fi

# 4. --purge：删数据
echo ""
echo -e "${RED}接下来会永久删除数据库、卡密池、备份和配置，无法恢复。${NC}"
if [ -d data ]; then
  du -sh data 2>/dev/null || true
fi

if confirm "确认删除 data/（数据库 + 卡密 + 上传图片 + 备份）？"; then
  rm -rf data
  echo -e "${GREEN}✅ data/ 已删除${NC}"
fi
if confirm "确认删除 .env 与构建版本文件？"; then
  rm -f .env .build-info autoupdate.log
  rm -rf .autoupdate.lock
  echo -e "${GREEN}✅ .env / .build-info / 日志已删除${NC}"
fi

# 5. 摘掉定时任务
if command -v crontab >/dev/null 2>&1 && crontab -l 2>/dev/null | grep -q 'autoupdate.sh'; then
  if confirm "摘掉「自动更新」的 crontab？"; then
    crontab -l 2>/dev/null | grep -v 'autoupdate.sh' | crontab - || true
    echo -e "${GREEN}✅ crontab 已清理${NC}"
  fi
fi

echo ""
echo -e "${GREEN}===== 卸载完成 =====${NC}"
echo "代码目录还留着，确认不要了可以直接：rm -rf $(pwd)"
