#!/usr/bin/env bash
# 仓库根部署入口：clone 后直接执行 `bash deploy.sh` 即可部署 pybot
set -euo pipefail
cd "$(dirname "$0")/pybot"
bash deploy.sh
