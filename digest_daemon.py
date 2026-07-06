#!/usr/bin/env python3
"""日报/周报调度守护。独立于 ingest_daemon(理由见下), 每分钟 tick 一次, 到点触发 digest.run_daily/run_weekly。

为何独立 daemon(而非并进 ingest_daemon 循环):
  - 摄取节奏(分钟级新鲜度)与报送节奏(每日/每周固定时刻)是两种时间语义, 合进一个循环会互相牵制;
  - 报送是"按当地时钟到点发一次", 天然要按【日期】去重(防重启重发), 与摄取的"按间隔跑"模型不同;
  - 报送崩溃不应影响摄取(反之亦然)。故用独立 systemd unit(intel-digest.service)。
去重: 每类(daily/weekly)记录 last_date; 同一天已发不再发(重启/多次 tick 幂等)。
日报: 工作日(周一~周五) hour>=DIGEST_HOUR 触发一次。周报: 每周 DIGEST_WEEKLY_DOW(默认周一) hour>=DIGEST_HOUR 触发一次。
"""
import os, sys, time, datetime, sqlite3
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine import _harden
import digest

BASE = os.path.dirname(os.path.abspath(__file__))
SUBS = os.path.join(BASE, "subs.db")

DIGEST_HOUR = int(os.getenv("DIGEST_HOUR", "8"))            # 当地时钟到点(时)发报
WEEKLY_DOW = int(os.getenv("DIGEST_WEEKLY_DOW", "0"))       # 周报星期(0=周一 .. 6=周日)
RUNS_SCHEMA = "CREATE TABLE IF NOT EXISTS digest_runs(kind TEXT PRIMARY KEY, last_date TEXT)"


def _conn(subs_path=None):
    c = _harden(sqlite3.connect(subs_path or SUBS, timeout=30))
    c.execute(RUNS_SCHEMA); c.commit()
    return c

def _last_run(kind, subs_path=None):
    c = _conn(subs_path)
    try:
        row = c.execute("SELECT last_date FROM digest_runs WHERE kind=?", (kind,)).fetchone()
    finally:
        c.close()
    return row[0] if row else None

def _set_run(kind, date_str, subs_path=None):
    c = _conn(subs_path)
    try:
        c.execute("INSERT OR REPLACE INTO digest_runs(kind,last_date) VALUES(?,?)", (kind, date_str))
        c.commit()
    finally:
        c.close()


def _daily_due(last_date, now):
    """工作日、到点(hour>=DIGEST_HOUR)、且当天未发过 -> True。now=datetime。"""
    if now.weekday() >= 5:                 # 周六/日不发日报
        return False
    return now.hour >= DIGEST_HOUR and now.date().isoformat() != last_date

def _weekly_due(last_date, now):
    """到 WEEKLY_DOW 这天、到点、且当天未发过 -> True。"""
    if now.weekday() != WEEKLY_DOW:
        return False
    return now.hour >= DIGEST_HOUR and now.date().isoformat() != last_date


def tick(now, subs_path=None):
    """单次调度(时间外部注入便于测试)。返回本轮触发了哪些报。"""
    fired = []
    today = now.date().isoformat()
    if _daily_due(_last_run("daily", subs_path), now):
        digest.run_daily(now=now, subs_path=subs_path)
        _set_run("daily", today, subs_path); fired.append("daily")
    if _weekly_due(_last_run("weekly", subs_path), now):
        digest.run_weekly(now=now, subs_path=subs_path)
        _set_run("weekly", today, subs_path); fired.append("weekly")
    return fired


def main(sleep=60):
    print(f"[digest_daemon] 启动: 日报 工作日{DIGEST_HOUR}时 / 周报 周{WEEKLY_DOW+1}{DIGEST_HOUR}时")
    while True:
        try:
            f = tick(datetime.datetime.now())
            if f:
                print(f"[digest_daemon] 已触发: {f}")
        except Exception as e:
            print(f"[digest_daemon] tick err: {e}")
        time.sleep(sleep)


if __name__ == "__main__":
    main()
