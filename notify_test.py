import os
import notify


def _clear_smtp(monkeypatch):
    for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASS"):
        monkeypatch.delenv(k, raising=False)


def test_channel_names_by_tier_event():
    assert notify.channel_names("paid", notify.DIGEST_DAILY) == ["email"]
    assert notify.channel_names("paid", notify.ALERT) == ["email"]
    assert notify.channel_names("free", notify.DIGEST_WEEKLY) == ["email"]
    assert notify.channel_names("free", "unknown_event") == ["email"]   # 未命中回落默认


def test_channels_for_degrades_when_no_creds(monkeypatch, tmp_path):
    # EmailChannel 缺 SMTP 凭证 -> 降级 FileChannel(落 outbox)
    _clear_smtp(monkeypatch)
    monkeypatch.setattr(notify, "OUTBOX", str(tmp_path / "outbox"))
    chs = notify.channels_for("paid", notify.DIGEST_DAILY)
    assert len(chs) == 1 and chs[0].name == "file"


def test_channels_for_uses_email_when_configured(monkeypatch, tmp_path):
    monkeypatch.setenv("SMTP_HOST", "smtp.x"); monkeypatch.setenv("SMTP_USER", "u@x"); monkeypatch.setenv("SMTP_PASS", "p")
    chs = notify.channels_for("paid", notify.DIGEST_DAILY)
    assert len(chs) == 1 and chs[0].name == "email"


def test_deliver_degrade_writes_outbox(monkeypatch, tmp_path):
    # 端到端降级: 无 SMTP -> deliver 经 FileChannel 把日报落 outbox/<user>.txt
    _clear_smtp(monkeypatch)
    out = tmp_path / "outbox"; monkeypatch.setattr(notify, "OUTBOX", str(out))
    ok = notify.deliver("paid", notify.DIGEST_DAILY, "u@x", "主题T", "正文BODY", html="<b>h</b>")
    assert ok is True
    txt = (out / "u@x.txt").read_text()
    assert "主题T" in txt and "正文BODY" in txt        # 纯文本落盘, 内容不丢


def test_deliver_uses_injected_channels():
    calls = []
    class Cap:
        name = "cap"
        def push_message(self, addr, subject, text, html=None):
            calls.append((addr, subject, text, html)); return True
    ok = notify.deliver("paid", notify.ALERT, "u@x", "S", "T", html=None, channels=[Cap()])
    assert ok is True and calls == [("u@x", "S", "T", None)]


def test_deliver_returns_false_when_all_fail():
    class Dead:
        name = "dead"
        def push_message(self, addr, subject, text, html=None): return False
    assert notify.deliver("paid", notify.ALERT, "u@x", "S", "T", channels=[Dead()]) is False
