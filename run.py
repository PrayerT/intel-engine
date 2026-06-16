#!/usr/bin/env python3
"""poller 入口: 装配 真实源 + 存储 + 引擎, 跑一次(once)或常驻(loop)。
用法: python3 run.py once [max_new]   |   python3 run.py loop [interval_sec]
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine import Store, Engine
from poller import Seen, run_once, loop
from channels import FileChannel
from sources import SOURCES

BASE = os.path.dirname(os.path.abspath(__file__))
store = Store(os.path.join(BASE, "radar.db"))
seen = Seen(os.path.join(BASE, "seen.db"))
# 推送通道: 先用 FileChannel(无真实订阅者时不影响采集入库); 后续接公众号/邮件即换通道
engine = Engine(store, [FileChannel(inbox="_none", outbox_dir=os.path.join(BASE, "outbox"))])

mode = sys.argv[1] if len(sys.argv) > 1 else "once"
if mode == "loop":
    interval = int(sys.argv[2]) if len(sys.argv) > 2 else 300
    loop(SOURCES, seen, store, engine, base_interval=interval)
else:
    max_new = int(sys.argv[2]) if len(sys.argv) > 2 else None
    n = run_once(SOURCES, seen, store, engine, max_new=max_new)
    print(f"=== run_once 完成: 本轮新增 {n} 条; 库内合计 {len(store.all_items())} 条 ===")
    for it in store.all_items()[-n:] if n else []:
        print(f"  · [{it.source_name[:18]}] {it.title[:44]}")
