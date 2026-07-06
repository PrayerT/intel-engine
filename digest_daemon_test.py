import datetime
import digest, digest_daemon

MON9 = datetime.datetime(2026, 7, 6, 9, 0)    # 周一 09:00
TUE9 = datetime.datetime(2026, 7, 7, 9, 0)    # 周二 09:00
SAT9 = datetime.datetime(2026, 7, 11, 9, 0)   # 周六 09:00
MON7 = datetime.datetime(2026, 7, 6, 7, 0)    # 周一 07:00(未到点)


def _fix(monkeypatch):
    monkeypatch.setattr(digest_daemon, "DIGEST_HOUR", 8)
    monkeypatch.setattr(digest_daemon, "WEEKLY_DOW", 0)


def test_daily_due(monkeypatch):
    _fix(monkeypatch)
    assert digest_daemon._daily_due(None, MON9) is True          # 工作日到点未发
    assert digest_daemon._daily_due("2026-07-06", MON9) is False  # 当天已发
    assert digest_daemon._daily_due(None, MON7) is False          # 未到点
    assert digest_daemon._daily_due(None, SAT9) is False          # 周末不发


def test_weekly_due(monkeypatch):
    _fix(monkeypatch)
    assert digest_daemon._weekly_due(None, MON9) is True          # 周一(DOW0)到点
    assert digest_daemon._weekly_due("2026-07-06", MON9) is False # 当周已发
    assert digest_daemon._weekly_due(None, TUE9) is False         # 非指定星期


def test_tick_fires_and_idempotent(monkeypatch, tmp_path):
    _fix(monkeypatch)
    subs_db = str(tmp_path / "subs.db")
    fired = {"daily": 0, "weekly": 0}
    monkeypatch.setattr(digest, "run_daily", lambda **k: fired.__setitem__("daily", fired["daily"] + 1))
    monkeypatch.setattr(digest, "run_weekly", lambda **k: fired.__setitem__("weekly", fired["weekly"] + 1))
    f1 = digest_daemon.tick(MON9, subs_path=subs_db)             # 周一既发日报又发周报
    assert set(f1) == {"daily", "weekly"} and fired == {"daily": 1, "weekly": 1}
    f2 = digest_daemon.tick(MON9, subs_path=subs_db)             # 同日再 tick -> 幂等不重发
    assert f2 == [] and fired == {"daily": 1, "weekly": 1}
