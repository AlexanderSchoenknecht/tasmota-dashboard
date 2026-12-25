from datetime import datetime, timedelta

import pytest

from tasmota_dashboard import energy as pe
from tasmota_dashboard import plugs as sp

M = "02:00:00:00:00:AA"
T0 = datetime(2026, 11, 21, 18, 0)
TARIFFS = """currency: EUR
tariffs:
  - {from: 2027-01-01, price_per_kwh: 0.20}
  - {from: 2026-01-01, price_per_kwh: 0.30}
"""


def kwh(now=T0, mac=M):
    return pe.summary(mac, now=now)["month_kwh"]


def test_first_reading_is_only_a_starting_point():
    assert pe.record(M, 5.0, 100, True, now=T0)["note"] == "baseline"
    assert kwh() == 0


def test_a_gap_is_booked_and_spread():
    pe.record(M, 5.0, 100, True, now=T0)
    later = T0 + timedelta(hours=4)
    assert pe.record(M, 5.4, 100, True, now=later)["booked"] == pytest.approx(0.4)
    assert kwh(later) == pytest.approx(0.4)
    assert all(v == pytest.approx(0.1) for v in pe.spread(0.4, T0, later).values())


@pytest.mark.parametrize("reading,note", [(4.0, "counter went back"), (500.0, "glitch")])
def test_impossible_readings_book_nothing(reading, note):
    pe.record(M, 5.0, 100, True, now=T0)
    later = T0 + timedelta(hours=1)
    assert pe.record(M, reading, 100, True, now=later) == {"booked": 0.0, "note": note}
    assert pe.record(M, reading + 0.1, 100, True, now=later + timedelta(hours=1))["booked"] == pytest.approx(0.1)


def test_each_day_has_its_own_price(write_config):
    write_config(TARIFFS)
    pe.record(M, 1.0, 5, True, now=datetime(2026, 12, 31, 22))
    pe.record(M, 3.0, 5, True, now=datetime(2027, 1, 1, 2))
    days = pe.daily(M, days=2, now=datetime(2027, 1, 1, 3))
    assert [d["cost"] for d in days] == [pytest.approx(0.30), pytest.approx(0.20)]


def test_without_a_tariff_only_kwh_are_known():
    pe.record(M, 1.0, 5, True, now=T0)
    s = pe.summary(M, now=T0)
    assert s["has_tariff"] is False and s["price"] is None and pe.daily(M, 1, now=T0)[0]["cost"] is None


def test_broken_config_is_reported_not_ignored(write_config):
    write_config("- just\n- a list\n")
    with pytest.raises(ValueError):
        pe.tariffs()


def test_projection_and_stale_logger():
    pe.record(M, 1.0, 100, True, now=T0)
    pe.record(M, 1.5, 100, True, now=T0 + timedelta(hours=5))
    assert pe.summary(M, now=T0 + timedelta(hours=5))["projection"] is None
    later = pe.summary(M, now=T0 + timedelta(days=2))
    assert later["projection"]["kwh"] > 0.5 and later["stale"] is True


def test_estimate_from_the_schedule(write_config):
    write_config(TARIFFS)
    every = {d: True for d in sp.DAYS}
    rows = [{"active": True, "action": "on", "when": "time", "time": "14:00", **every},
            {"active": True, "action": "off", "when": "time", "time": "02:00", **every}]
    e = pe.schedule_estimate(rows, 100, True, 0.5, 0.15, now=T0)
    assert e["hours_per_day"] == pytest.approx(12) and e["day_cost"] == pytest.approx(1.2 * 0.30)
    assert e["projection"]["kwh"] == pytest.approx(0.5 + (6 + 9 * 12) * 0.1)
    assert pe.schedule_estimate(rows, None, True, 0, 0, now=T0) is None


def test_logger_pass(plug):
    assert pe.log_all()[0]["note"] == "baseline"
    plug.stop()
    assert pe.log_all()[0]["note"] == "offline"
