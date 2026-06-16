#!/usr/bin/env bash
# 后端部署脚本(在 VPS /root/intel-engine 运行):拉取最新代码并重启 web.py。
# 流程:本地 git push  →  VPS 执行 `bash deploy.sh`
# 注意:用精确 PID 重启,绝不用 `pkill -f 'web.py 80'`(会误杀含同名命令行的 ssh 会话)。
set -euo pipefail
cd "$(dirname "$0")"

echo "[1/3] 拉取最新代码..."
git pull --ff-only origin main

echo "[2/3] 重启 web.py(:80)..."
PID=$(ss -tlnp 2>/dev/null | grep ":80 " | grep -oP 'pid=\K[0-9]+' || true)
if [ -n "${PID:-}" ]; then kill "$PID" && echo "  已停止旧进程 PID=$PID"; sleep 1; fi
setsid python3 web.py 80 >> web.log 2>&1 < /dev/null &
sleep 1

echo "[3/3] 验证..."
NEWPID=$(ss -tlnp 2>/dev/null | grep ":80 " | grep -oP 'pid=\K[0-9]+' || true)
if [ -n "${NEWPID:-}" ]; then
  echo "  ✅ web.py 已启动 PID=$NEWPID"
  echo -n "  本地探活 /api/discover: "; curl -sS -m 8 "http://127.0.0.1:80/api/discover?q=deploytest" | head -c 80; echo
else
  echo "  ⚠️ web.py 未监听 :80,请查看 web.log 末尾:"; tail -n 5 web.log
  exit 1
fi
