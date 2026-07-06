#!/usr/bin/env python3
"""通知事件抽象: 把【什么时候通知】(digest/alert 触发逻辑)与【怎么通知】(Channel)解耦。

事件类型(与订阅 tier 一起决定走哪些通道):
    DIGEST_DAILY   付费日报(工作日每日一次)
    DIGEST_WEEKLY  免费周报(每周一次)
    ALERT          关键事件即时提醒(Tier2 卖点)
路由表 _ROUTES: (tier, event) -> [通道名]; 缺省 email。后期转 APP/小程序只需在此加名 + channels.py 加实现。
降级: 目标通道缺凭证(Channel.configured()=False) -> 换 FileChannel 落 outbox 并记日志(保持现有行为向后兼容, 内容不丢)。
"""
import os
BASE = os.path.dirname(os.path.abspath(__file__))
OUTBOX = os.path.join(BASE, "outbox")

# ---- 事件类型常量 ----
DIGEST_DAILY = "digest_daily"
DIGEST_WEEKLY = "digest_weekly"
ALERT = "alert"

# ---- 路由表: (tier, event) -> [通道名]。未命中回落 _DEFAULT。改这里即改"怎么通知"。 ----
_ROUTES = {
    ("paid", DIGEST_DAILY): ["email"],
    ("paid", ALERT):        ["email"],
    ("free", DIGEST_WEEKLY): ["email"],
}
_DEFAULT = ["email"]


def channel_names(tier, event):
    """该 (tier, event) 配置的通道名列表(未命中回落默认 email)。"""
    return _ROUTES.get((tier, event), _DEFAULT)


def _build(name):
    """通道名 -> Channel 实例(未配 SMTP/AppID 等凭证的实例本身可建, configured() 判断可用性)。未知名返回 None。"""
    from channels import EmailChannel, FeishuChannel, WeChatMPChannel
    if name == "email":
        return EmailChannel()
    if name == "feishu":
        return FeishuChannel()
    if name == "wechat_mp":
        return WeChatMPChannel()
    return None


def _file_channel():
    from channels import FileChannel
    return FileChannel(inbox="_none", outbox_dir=OUTBOX)


def channels_for(tier, event):
    """解析 (tier, event) -> [Channel]。缺凭证的通道降级 FileChannel(落 outbox)并记日志。
    始终至少返回一个可写通道(全降级也保证 FileChannel), 杜绝内容静默丢失。"""
    out = []
    for name in channel_names(tier, event):
        ch = _build(name)
        if ch is None:
            print(f"[notify] 未知通道 {name} -> 跳过")
            continue
        if not ch.configured():
            print(f"[notify] 通道 {name} 缺凭证 -> 降级 FileChannel(outbox), 内容不丢")
            ch = _file_channel()
        out.append(ch)
    return out or [_file_channel()]


def deliver(tier, event, user_addr, subject, text, html=None, channels=None):
    """把一条【预渲染文档】(日报/周报/提醒)经该 (tier, event) 的通道推出。
    channels: 可注入 [Channel] 覆盖路由(测试用); 缺省按 channels_for 解析。
    返回是否【至少一个通道】推送成功(供上层决定是否记已投递/已提醒)。"""
    chs = channels if channels is not None else channels_for(tier, event)
    ok = False
    for ch in chs:
        try:
            if ch.push_message(user_addr, subject, text, html):
                ok = True
        except Exception as e:
            print(f"[notify] push_message 失败({getattr(ch, 'name', '?')}): {e}")
    return ok
