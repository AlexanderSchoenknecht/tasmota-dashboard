"""Energy and cost per plug.

The logger reads every plug every few minutes and books what it used into hourly buckets:

- **Booked from the plug's own kWh counter**, not watts x time. The plug keeps counting
  while the logger is down, so the next reading books the whole gap, spread evenly.
- A counter that went BACKWARDS (reset, or counts lost in a power cut) books nothing and
  becomes the new starting point. So does a jump larger than the plug can carry.
- **Cost is worked out when you look**, from the tariffs in config.yaml and the date of
  use. A new tariff never rewrites history.
"""
from __future__ import annotations

import calendar
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

from . import config
from . import plugs as sp

SAMPLE_DAYS = 30
MAX_KW = 3.7                 # 16 A x 230 V: more than this between two samples is a glitch
STALE_MIN = 20               # the logger counts as stopped after this many minutes without a sample
HOUR_FMT = "%Y-%m-%dT%H"


def db_file() -> Path:
    return config.home() / "energy.sqlite"


# ── tariffs ──────────────────────────────────────────────────────────────────

def tariffs() -> list[tuple[date, float]]:
    """[(valid from, price per kWh)] sorted by date. Empty when none are set."""
    out = []
    for r in config.load().get("tariffs") or []:
        d = r["from"] if isinstance(r["from"], date) else date.fromisoformat(str(r["from"]))
        out.append((d, float(r["price_per_kwh"])))
    return sorted(out)


def price_at(day: date, table: list[tuple[date, float]] | None = None) -> float | None:
    """Price per kWh on `day`. Before the first row, the first row counts."""
    table = tariffs() if table is None else table
    if not table:
        return None
    price = table[0][1]
    for start, value in table:
        if start <= day:
            price = value
    return price


def cost(kwh: float, day: date, table: list[tuple[date, float]] | None = None) -> float | None:
    price = price_at(day, table)
    return None if price is None else kwh * price


# ── storage ──────────────────────────────────────────────────────────────────

@contextmanager
def _db():
    config.private_folder()
    con = sqlite3.connect(db_file(), timeout=10)
    try:
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript("""
            CREATE TABLE IF NOT EXISTS counter(mac TEXT PRIMARY KEY, total_kwh REAL, ts TEXT);
            CREATE TABLE IF NOT EXISTS hourly(mac TEXT, hour TEXT, kwh REAL, PRIMARY KEY(mac, hour));
            CREATE TABLE IF NOT EXISTS samples(mac TEXT, ts TEXT, watts REAL, is_on INTEGER);
            CREATE INDEX IF NOT EXISTS samples_mac_ts ON samples(mac, ts);
        """)
        yield con
        con.commit()
    finally:
        con.close()


def spread(kwh: float, start: datetime, end: datetime) -> dict[str, float]:
    """Split `kwh` evenly over [start, end) into hour buckets {hour_key: kwh}."""
    total_s = (end - start).total_seconds()
    if total_s <= 0:
        return {end.strftime(HOUR_FMT): kwh}
    out: dict[str, float] = {}
    cur = start
    while cur < end:
        nxt = min(end, cur.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1))
        key = cur.strftime(HOUR_FMT)
        out[key] = out.get(key, 0.0) + kwh * (nxt - cur).total_seconds() / total_s
        cur = nxt
    return out


def record(mac: str, total_kwh: float | None, watts: float | None, is_on: bool,
           now: datetime | None = None) -> dict:
    """Book one sample. Returns {"booked": kwh, "note": ""|"baseline"|"counter went back"|"glitch"}."""
    now = now or datetime.now()
    ts = now.isoformat(timespec="seconds")
    note, booked = "", 0.0
    with _db() as con:
        con.execute("INSERT INTO samples VALUES (?,?,?,?)", (mac, ts, watts, int(bool(is_on))))
        con.execute("DELETE FROM samples WHERE ts < ?",
                    ((now - timedelta(days=SAMPLE_DAYS)).isoformat(timespec="seconds"),))
        if total_kwh is None:
            return {"booked": 0.0, "note": "no counter"}
        row = con.execute("SELECT total_kwh, ts FROM counter WHERE mac=?", (mac,)).fetchone()
        if row is None:
            note = "baseline"
        else:
            last_total, last_ts = row[0], datetime.fromisoformat(row[1])
            delta = total_kwh - last_total
            hours = max((now - last_ts).total_seconds() / 3600.0, 1e-9)
            if delta < -1e-9:
                note = "counter went back"
            elif delta / hours > MAX_KW:
                note = "glitch"
            elif delta > 0:
                booked = delta
                for hour, part in spread(delta, last_ts, now).items():
                    con.execute("INSERT INTO hourly VALUES (?,?,?) ON CONFLICT(mac, hour) "
                                "DO UPDATE SET kwh = kwh + excluded.kwh", (mac, hour, part))
        con.execute("INSERT INTO counter VALUES (?,?,?) ON CONFLICT(mac) DO UPDATE SET "
                    "total_kwh=excluded.total_kwh, ts=excluded.ts", (mac, total_kwh, ts))
    return {"booked": booked, "note": note}


def log_all() -> list[dict]:
    """One logger pass over every registered plug ."""
    out = []
    for mac, s in sp.status_all().items():
        name = sp.plugs().get(mac, {}).get("name", mac)
        if not s.get("online"):
            out.append({"mac": mac, "name": name, "note": "offline"})
            continue
        if not s.get("has_energy"):
            out.append({"mac": mac, "name": name, "note": "no energy meter"})
            continue
        r = record(mac, s.get("kwh_total"), s.get("watts"), s.get("on", False))
        out.append({"mac": mac, "name": name, "watts": s.get("watts"), **r})
    return out


# ── read side ────────────────────────────────────────────────────────────────

def _hours(mac: str | None, since: datetime) -> list[tuple[str, str, float]]:
    if not db_file().exists():
        return []
    q = "SELECT mac, hour, kwh FROM hourly WHERE hour >= ?"
    args: list = [since.strftime(HOUR_FMT)]
    if mac:
        q += " AND mac = ?"
        args.append(mac)
    with _db() as con:
        return con.execute(q, args).fetchall()


def daily(mac: str | None, days: int = 30, now: datetime | None = None) -> list[dict]:
    """[{day, kwh, cost}] for the last `days` days incl. today, zero-filled. mac=None → all plugs."""
    now = now or datetime.now()
    first = (now - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    table = tariffs()
    per: dict[date, float] = {(first + timedelta(days=i)).date(): 0.0 for i in range(days)}
    for _, hour, kwh in _hours(mac, first):
        d = datetime.strptime(hour, HOUR_FMT).date()
        if d in per:
            per[d] += kwh
    return [{"day": d, "kwh": k, "cost": cost(k, d, table)} for d, k in sorted(per.items())]


def summary(mac: str | None, now: datetime | None = None) -> dict:
    """Today / this month / projection for one plug (or all with mac=None)."""
    now = now or datetime.now()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    table = tariffs()
    today_kwh = month_kwh = today_cost = month_cost = 0.0
    first_hour = None
    for _, hour, kwh in _hours(mac, month_start):
        h = datetime.strptime(hour, HOUR_FMT)
        paid = cost(kwh, h.date(), table) or 0.0
        month_kwh, month_cost = month_kwh + kwh, month_cost + paid
        if h.date() == now.date():
            today_kwh, today_cost = today_kwh + kwh, today_cost + paid
        first_hour = h if first_hour is None or h < first_hour else first_hour

    # projection: this month's average rate since the first booked hour, carried to month end.
    projection = None
    if first_hour is not None:
        covered_h = (now - first_hour).total_seconds() / 3600.0
        if covered_h >= 24:
            month_end = month_start.replace(day=calendar.monthrange(now.year, now.month)[1]) + timedelta(days=1)
            left_h = (month_end - now).total_seconds() / 3600.0
            projection = {"kwh": month_kwh + month_kwh / covered_h * left_h,
                          "cost": month_cost + month_cost / covered_h * left_h}

    last_ts, avg_on_w, on_share, last_on_w = None, None, None, None
    if db_file().exists():
        with _db() as con:
            where, args = ("WHERE mac = ?", [mac]) if mac else ("", [])
            row = con.execute(f"SELECT MAX(ts) FROM samples {where}", args).fetchone()
            last_ts = datetime.fromisoformat(row[0]) if row and row[0] else None
            if mac:
                since = (now - timedelta(days=7)).isoformat(timespec="seconds")
                row = con.execute("SELECT AVG(CASE WHEN is_on AND watts > 0 THEN watts END), AVG(is_on) "
                                  "FROM samples WHERE mac = ? AND ts >= ?", (mac, since)).fetchone()
                avg_on_w, on_share = row if row else (None, None)
                row = con.execute("SELECT watts FROM samples WHERE mac = ? AND is_on AND watts > 0 "
                                  "ORDER BY ts DESC LIMIT 1", (mac,)).fetchone()
                last_on_w = row[0] if row else None
    return {"today_kwh": today_kwh, "today_cost": today_cost, "month_kwh": month_kwh, "month_cost": month_cost,
            "projection": projection, "price": price_at(now.date(), table), "has_tariff": bool(table),
            "last_sample": last_ts, "avg_on_watts": avg_on_w, "last_on_watts": last_on_w, "on_share_7d": on_share,
            "stale": last_ts is None or (now - last_ts) > timedelta(minutes=STALE_MIN)}


def schedule_estimate(rows: list[dict], watts: float | None, on_now: bool, month_kwh: float, month_cost: float,
                      sunrise: str = "", sunset: str = "", now: datetime | None = None) -> dict | None:
    """Cost estimate straight from the plug's schedule and its draw while on — no
    waiting for a day of data. Returns None when there is no cycling schedule or no
    known draw; the caller then falls back to the measured-rate projection.

    {"hours_per_day", "day_kwh", "day_cost", "month30_cost",        # a typical day / 30-day month
     "projection": {"kwh", "cost"}}                                # booked so far + the rest of THIS month
    """
    if not watts or watts <= 0:
        return None
    now = now or datetime.now()
    table = tariffs()
    week = sp.scheduled_on_hours(rows, now, now + timedelta(days=7), on_now, sunrise, sunset)
    if week is None:
        return None
    hours_per_day = sum(week.values()) / 7.0
    day_kwh = hours_per_day * watts / 1000.0
    day_cost = cost(day_kwh, now.date(), table)

    month_end = datetime(now.year, now.month, calendar.monthrange(now.year, now.month)[1]) + timedelta(days=1)
    rest = sp.scheduled_on_hours(rows, now, month_end, on_now, sunrise, sunset) or {}
    rest_kwh = sum(h * watts / 1000.0 for h in rest.values())
    rest_cost = sum((cost(h * watts / 1000.0, d, table) or 0.0) for d, h in rest.items())
    return {"hours_per_day": hours_per_day, "day_kwh": day_kwh, "day_cost": day_cost,
            "month30_cost": None if day_cost is None else day_cost * 30,
            "projection": {"kwh": month_kwh + rest_kwh, "cost": month_cost + rest_cost}}
