#!/usr/bin/env bash
# 校顺达（CampusRelay）启动脚本：定位仓库根后以模块方式启动 HTTP 服务。
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/.."

if command -v python >/dev/null 2>&1; then
    exec python -m app.server "$@"
fi
if command -v python3 >/dev/null 2>&1; then
    exec python3 -m app.server "$@"
fi

echo "[CampusRelay] Python was not found. Please install Python 3.12+." >&2
exit 1
