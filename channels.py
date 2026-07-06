#!/usr/bin/env python3
"""具体通道实现 —— 全部实现 engine.Channel 统一接口, 可插拔互换。
微信公众号(WeChatMPChannel)只是其中之一, 和 File/Email/Feishu 平起平坐。
"""
import json, os, subprocess, smtplib, urllib.request
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from engine import Channel, InboundCommand


class FileChannel(Channel):
    """测试/本地通道: receive 读 inbox.json, push 写 outbox/<user>.txt。用于无账户跑通全链路。"""
    name = "file"
    def __init__(self, inbox, outbox_dir):
        self.inbox = inbox; self.outbox_dir = outbox_dir
        os.makedirs(outbox_dir, exist_ok=True); self._consumed = False
    def receive(self):
        if self._consumed or not os.path.exists(self.inbox): return []
        self._consumed = True
        return [InboundCommand(self.name, c["user_addr"], c["text"]) for c in json.load(open(self.inbox))]
    def push(self, user_addr, alerts):
        path = os.path.join(self.outbox_dir, f"{user_addr}.txt")
        with open(path, "a") as f: f.write(self.format_alerts(alerts) + "\n" + "="*60 + "\n")
        return True
    def push_message(self, user_addr, subject, text, html=None):
        """预渲染文档(日报/周报/提醒)原样落 outbox/<user>.txt; html 不落文件(纯文本足够留痕)。"""
        path = os.path.join(self.outbox_dir, f"{user_addr}.txt")
        with open(path, "a") as f: f.write(f"# {subject}\n{text}\n" + "="*60 + "\n")
        return True


class EmailChannel(Channel):
    """邮件通道(推送为主, 无对公/无审核即可用)。SMTP 配置走环境变量。"""
    name = "email"
    def receive(self): return []   # v1 不收信(订阅走网页表单/其他通道)
    def capabilities(self): return {"receive": False, "push": True, "realtime": True}
    def configured(self):
        """SMTP 凭证(SMTP_HOST/USER/PASS)是否齐备; 缺则 notify 降级 FileChannel 落 outbox。"""
        return bool(os.getenv("SMTP_HOST") and os.getenv("SMTP_USER") and os.getenv("SMTP_PASS"))
    def _send(self, user_addr, subject, msg):
        user = os.getenv("SMTP_USER")
        msg["Subject"] = subject; msg["From"] = user; msg["To"] = user_addr
        with smtplib.SMTP_SSL(os.getenv("SMTP_HOST"), int(os.getenv("SMTP_PORT", "465"))) as s:
            s.login(user, os.getenv("SMTP_PASS")); s.sendmail(user, [user_addr], msg.as_string())
        return True
    def push(self, user_addr, alerts):
        if not self.configured():
            print(f"[email] 未配置 SMTP(SMTP_HOST/USER/PASS); 将发给 {user_addr} 的 {len(alerts)} 条预览:")
            print(self.format_alerts(alerts)[:300]); return False   # 干跑
        return self._send(user_addr, f"跨境情报雷达 · {len(alerts)} 条新动态",
                          MIMEText(self.format_alerts(alerts), "plain", "utf-8"))
    def push_message(self, user_addr, subject, text, html=None):
        """预渲染文档: 有 html 时发 multipart/alternative(纯文本+HTML 双格式), 否则纯文本。"""
        if not self.configured():
            print(f"[email] 未配置 SMTP -> 干跑; 给 {user_addr}: {subject}"); return False
        if html:
            msg = MIMEMultipart("alternative")
            msg.attach(MIMEText(text, "plain", "utf-8")); msg.attach(MIMEText(html, "html", "utf-8"))
        else:
            msg = MIMEText(text, "plain", "utf-8")
        return self._send(user_addr, subject, msg)


class FeishuChannel(Channel):
    """飞书通道: 用已配置的 lark-cli bot 推送(im:message)。user_addr 为 open_id/chat_id。"""
    name = "feishu"
    def __init__(self, receive_id_type="open_id"): self.rid_type = receive_id_type
    def receive(self): return []   # v1: 不订阅事件长连接(后续可接)
    def push(self, user_addr, alerts):
        content = json.dumps({"text": self.format_alerts(alerts)}, ensure_ascii=False)
        env = dict(os.environ, LARK_CLI_NO_PROXY="1")   # 飞书国内直连, 不走代理
        try:
            r = subprocess.run(["lark-cli", "api", "POST", "/open-apis/im/v1/messages",
                 "--params", json.dumps({"receive_id_type": self.rid_type}),
                 "--data", json.dumps({"receive_id": user_addr, "msg_type": "text", "content": content})],
                 capture_output=True, text=True, env=env, timeout=30)
            return '"code":0' in r.stdout or r.returncode == 0
        except Exception as e:
            print(f"[feishu] push 失败: {e}"); return False


class WeChatMPChannel(Channel):
    """微信公众号通道 —— 只是众多出入口之一。
    receive: 解析公众号消息回调(用户发'地区+关键词') -> InboundCommand
    push:    客服消息接口(48h 互动窗口内可推) / 后续可挂订阅消息
    ⚠️ push 需要 AppID+AppSecret 换 access_token, 且需微信认证(企业/个体户+对公账户)。
       现无凭证 -> push 返回 False(干跑); 拿到凭证后只是填 config, 接口已就位。
    """
    name = "wechat_mp"
    def __init__(self, appid=None, appsecret=None):
        self.appid = appid or os.getenv("WX_APPID")
        self.appsecret = appsecret or os.getenv("WX_APPSECRET")
    def _token(self):
        url = f"https://api.weixin.qq.com/cgi-bin/token?grant_type=client_credential&appid={self.appid}&secret={self.appsecret}"
        with urllib.request.urlopen(url, timeout=15) as r: return json.load(r).get("access_token")
    def parse_callback(self, payload: dict) -> InboundCommand:
        """把公众号文本消息回调(已转 dict)解析成订阅指令。"""
        return InboundCommand(self.name, payload.get("FromUserName", ""), payload.get("Content", "").strip())
    def receive(self):
        return []   # 实时回调由 web 服务接入(见 server.py TODO), 这里不轮询
    def capabilities(self): return {"receive": True, "push": True, "realtime": True, "needs_auth": True}
    def push(self, user_addr, alerts):
        if not (self.appid and self.appsecret):
            print(f"[wechat_mp] 缺 AppID/AppSecret(需认证+对公) -> 干跑, 给 {user_addr} 的 {len(alerts)} 条已就绪")
            return False
        token = self._token()
        body = {"touser": user_addr, "msgtype": "text", "text": {"content": self.format_alerts(alerts)}}
        req = urllib.request.Request(
            f"https://api.weixin.qq.com/cgi-bin/message/custom/send?access_token={token}",
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.load(r).get("errcode") == 0
