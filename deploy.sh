#!/usr/bin/env bash
# 后端部署脚本(在 VPS /root/intel-engine 运行):拉取最新代码,由 systemd 重启 web 服务。
# 流程:本地 git push  →  VPS 执行 `bash deploy.sh`
# web.py 由 systemd 单元 intel-web 托管(开机自启 + 崩溃自愈),不再 setsid 裸跑。
set -euo pipefail
cd "$(dirname "$0")"

echo "[1/3] 拉取最新代码..."
git pull --ff-only origin main

echo "[2/3] 同步 systemd 单元并重启 web 服务(intel-web)..."
if [ -f intel-web.service ] && ! cmp -s intel-web.service /etc/systemd/system/intel-web.service; then
  cp intel-web.service /etc/systemd/system/intel-web.service
  systemctl daemon-reload
  echo "  单元文件已更新, daemon-reload 完成"
fi
systemctl restart intel-web
sleep 2

if [ -f intel-ingest.service ] && ! cmp -s intel-ingest.service /etc/systemd/system/intel-ingest.service; then
  cp intel-ingest.service /etc/systemd/system/intel-ingest.service
  systemctl daemon-reload; systemctl enable intel-ingest >/dev/null 2>&1
  echo "  intel-ingest 单元已更新"
fi
systemctl restart intel-ingest

if [ -f intel-digest.service ] && ! cmp -s intel-digest.service /etc/systemd/system/intel-digest.service; then
  cp intel-digest.service /etc/systemd/system/intel-digest.service
  systemctl daemon-reload; systemctl enable intel-digest >/dev/null 2>&1
  echo "  intel-digest 单元已更新"
fi
systemctl restart intel-digest

echo "[3/3] 验证..."
if systemctl is-active --quiet intel-web; then
  echo "  ✅ intel-web 运行中 (MainPID=$(systemctl show -p MainPID --value intel-web))"
  echo -n "  本地探活 /api/discover: "; curl -sS -m 8 "http://127.0.0.1:80/api/discover?q=deploytest" | head -c 80; echo
else
  echo "  ⚠️ intel-web 未运行,journal 末尾:"; journalctl -u intel-web -n 12 --no-pager
  exit 1
fi
