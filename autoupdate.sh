#!/usr/bin/env bash
# 宿主机自动更新守护：每 5 分钟看一次，有新 commit 或面板排了队就更新。
#
# 为什么在宿主机跑、不在容器里跑：
#   容器要执行 `docker compose up -d --build` 就得挂 docker.sock，
#   那等于把宿主机 root 交给容器里的进程。所以容器只「查版本 + 写请求文件」，
#   真正拉代码重建的事情交给这个脚本。
#
# 用法（在仓库根目录，也就是有 update.sh 的那一层）：
#   ./autoupdate.sh --once          # 只查一次（给 cron 用）
#   ./autoupdate.sh                 # 常驻，每 5 分钟一轮
#   ./autoupdate.sh --install-cron  # 装到 crontab，每 5 分钟一次
#   INTERVAL=600 ./autoupdate.sh    # 改间隔（秒）
set -uo pipefail
cd "$(dirname "$0")"

INTERVAL="${INTERVAL:-300}"
LOG="autoupdate.log"
LOCK=".autoupdate.lock"

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; NC='\033[0m'

log() { echo -e "$(date '+%F %T') $*" | tee -a "$LOG"; }

command -v git >/dev/null 2>&1 || { echo -e "${RED}❌ 没有 git${NC}"; exit 1; }
command -v docker >/dev/null 2>&1 || { echo -e "${RED}❌ 没有 docker${NC}"; exit 1; }

install_cron() {
  local line="*/5 * * * * cd $(pwd) && ./autoupdate.sh --once >> $(pwd)/$LOG 2>&1"
  ( crontab -l 2>/dev/null | grep -v 'autoupdate.sh' ; echo "$line" ) | crontab -
  echo -e "${GREEN}✅ 已写入 crontab，每 5 分钟检查一次${NC}"
  echo "   查看: crontab -l"
  echo "   卸载: crontab -l | grep -v autoupdate.sh | crontab -"
}

one_round() {
  local req="data/update.request"
  local forced=0
  [ -f "$req" ] && forced=1

  if ! git fetch -q origin master 2>/dev/null; then
    log "${RED}git fetch 失败（网络或权限），跳过本轮${NC}"
    return 0
  fi
  local local_sha remote_sha
  local_sha="$(git rev-parse HEAD)"
  remote_sha="$(git rev-parse origin/master)"

  if [ "$local_sha" = "$remote_sha" ] && [ "$forced" = "0" ]; then
    return 0                      # 已是最新，什么都不做（不刷日志）
  fi

  if [ "$local_sha" = "$remote_sha" ] && [ "$forced" = "1" ]; then
    log "${YELLOW}面板请求了更新，但已经是最新（$local_sha），清掉请求${NC}"
    rm -f "$req"
    return 0
  fi

  log "${YELLOW}发现新版本 ${local_sha:0:7} → ${remote_sha:0:7}，开始更新${NC}"
  if ./update.sh >> "$LOG" 2>&1; then
    log "${GREEN}✅ 更新完成，现在跑 $(git rev-parse --short HEAD)${NC}"
  else
    log "${RED}❌ 更新失败，看 $LOG；容器可能还在跑旧版本${NC}"
  fi
  rm -f "$req"
}

case "${1:-}" in
  --install-cron) install_cron; exit 0 ;;
  --once)         one_round; exit 0 ;;
esac

# 常驻模式：同一时间只允许一个实例
if ! mkdir "$LOCK" 2>/dev/null; then
  echo -e "${RED}已经有一个 autoupdate.sh 在跑（锁: $LOCK）${NC}"
  echo "确认没有在跑可以手动删掉：rm -rf $LOCK"
  exit 1
fi
trap 'rmdir "$LOCK" 2>/dev/null' EXIT

log "${GREEN}自动更新守护启动，每 ${INTERVAL}s 检查一次${NC}"
while true; do
  one_round
  sleep "$INTERVAL"
done
