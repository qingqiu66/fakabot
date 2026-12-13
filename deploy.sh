#!/usr/bin/env bash
# 兼容入口：老文档里的 `./deploy.sh` 现在转发到 install.sh
#
#   ./deploy.sh          等同 ./install.sh
#   ./deploy.sh --yes    等同 ./install.sh --yes
set -euo pipefail
cd "$(dirname "$0")"
exec ./install.sh "$@"
