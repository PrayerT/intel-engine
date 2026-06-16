#!/usr/bin/env python3
"""端到端演示: 76 条墨西哥情报 + 多通道订阅 -> 匹配 -> 推送 -> 去重。
证明: 同一引擎, 公众号/邮件/文件通道平起平坐(微信公众号只是一个出入口)。"""
import json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
from engine import Engine, Store, IntelItem, InboundCommand, embed
from channels import FileChannel, EmailChannel, WeChatMPChannel

BASE = os.path.dirname(__file__)
GATHERED = "/Users/prayer/cy/ops/mexico-intel/artifacts/gathered_raw.json"
DB = os.path.join(BASE, "demo.db")
EMB_CACHE = os.path.join(BASE, "emb_cache.json")
OUTBOX = os.path.join(BASE, "outbox")

def load_items():
    g = json.load(open(GATHERED)); items = []
    for stream in g:
        for i, it in enumerate(stream.get("items", [])):
            iid = f"{stream['stream'][:10]}-{i}"
            items.append(IntelItem(
                item_id=iid, title=it.get("titleZh", ""), summary=it.get("summaryZh", ""),
                so_what=it.get("soWhatForSeller", ""), region="墨西哥",
                tags=it.get("tags", []) if isinstance(it.get("tags"), list) else [],
                source_name=it.get("sourceName", ""), source_url=it.get("sourceUrl", ""),
                recency=it.get("recency", "")))
    return items

def main():
    for p in (DB,):
        if os.path.exists(p): os.remove(p)
    store = Store(DB)
    items = load_items()
    cache = json.load(open(EMB_CACHE)) if os.path.exists(EMB_CACHE) else {}
    print(f"载入 {len(items)} 条情报, 向量化(bge-m3, 带缓存)...")
    for it in items:
        if it.item_id in cache: it.embedding = cache[it.item_id]
        else: it.embedding = embed(f"{it.title} {it.summary} {' '.join(it.tags)} {it.so_what}"); cache[it.item_id] = it.embedding
        store.add_item(it)
    json.dump(cache, open(EMB_CACHE, "w"))

    # 多通道: 文件(可真推) + 邮件(干跑预览) + 微信公众号(无凭证干跑)
    channels = [FileChannel(inbox=os.path.join(BASE, "_no_inbox"), outbox_dir=OUTBOX),
                EmailChannel(), WeChatMPChannel()]
    eng = Engine(store, channels)

    # 经"任意通道"订阅(地区+关键词) —— 同一套 handle_inbound, 不分通道
    seeds = [
        InboundCommand("file", "卖家A_鞋类", "墨西哥 鞋类 关税 海外仓"),
        InboundCommand("file", "卖家B_TikTok", "墨西哥 TikTok Shop 入驻 跨境店"),
        InboundCommand("email", "sellerC@example.com", "墨西哥 支付 OXXO 分期"),
        InboundCommand("wechat_mp", "openid_demo_001", "墨西哥 关税 政策"),
    ]
    print("\n=== 录入订阅(跨 3 个通道, 同一接口) ===")
    for cmd in seeds:
        sid, regs, kws = eng.handle_inbound(cmd)
        print(f"  [{cmd.channel}] {cmd.user_addr}: 地区={regs} 关键词={kws}")

    print("\n=== 第 1 轮: 匹配 + 推送 ===")
    report = eng.run_cycle()
    for sub, n in report:
        print(f"  ✅ 推给 [{sub['channel']}] {sub['user_addr']}: {n} 条")

    # 展示文件通道真实推送内容(节选)
    print("\n=== 文件通道实际推送内容(卖家A 节选) ===")
    fa = os.path.join(OUTBOX, "卖家A_鞋类.txt")
    if os.path.exists(fa):
        print("\n".join(open(fa).read().splitlines()[:14]))

    print("\n=== 第 2 轮: 再跑(验证去重, 应为 0 条新推送) ===")
    print("\n=== 连续多轮(验证: 同一情报不重复推 + 多于8条按轮节流 + backlog 排空收敛) ===")
    for r in range(2, 9):
        rep = eng.run_cycle()
        detail = [(s["user_addr"], n) for s, n in rep]   # 仅看真推成功的(file通道)
        print(f"  第{r}轮 file通道新推送: {sum(n for _,n in rep)} 条 {detail}")
        if not rep:
            print("  -> 全部 backlog 排空, 收敛到 0, 无重复打扰 ✅"); break

if __name__ == "__main__":
    main()
