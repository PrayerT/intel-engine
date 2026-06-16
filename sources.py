#!/usr/bin/env python3
"""真实源配置。

产品原则(重要): 平台【全量】处理所配置信源的所有条目, 不由我方关键词预过滤、不省略任何报道。
相关性完全交给【用户订阅的 地区+关键词】在匹配阶段决定 —— 任何用户的窄品类词都能从全量库里被检索到,
不会因为我没预设某个关键词而被漏掉。
(注: "监控哪些媒体/官方站"属于信源选择, 不是内容过滤; 这不违背"不自定义关键词"。)

成本说明: 全量摘要 = 每条都过一次 DeepSeek。当前规模约 ¥15/月, 可接受。
未来信源很多时改用"懒摘要"(全量入库+向量化, 仅对命中用户关键词的条目才摘要)以恒定成本。
"""
from poller import RSSSource, IndexSource

SOURCES = [
    # ---- 官方一手 ----
    IndexSource("DOF 官方公报", "https://www.dof.gob.mx/",
                r'(nota_detalle\.php\?codigo=\d+[^"\'\s>]*)',
                base="https://www.dof.gob.mx/", interval=300, region="墨西哥"),
    IndexSource("ANAM 海关总署", "https://www.anam.gob.mx/",
                r'(https://www\.anam\.gob\.mx/comunicado-prensa-\d+[^"\'\s>]*)',
                interval=900, region="墨西哥"),
    # ---- 媒体 ----
    RSSSource("El Financiero", "https://www.elfinanciero.com.mx/arc/outboundfeeds/rss/?outputType=xml",
              interval=600, region="墨西哥"),
    RSSSource("El Economista", "https://www.eleconomista.com.mx/rss/ultimas-noticias",
              interval=600, region="墨西哥"),
    RSSSource("Expansión", "https://expansion.mx/rss", interval=600, region="墨西哥"),
    RSSSource("TheLogisticsWorld", "https://thelogisticsworld.com/feed/", interval=900, region="墨西哥"),
]
