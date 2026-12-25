import json
from datetime import date, datetime, timedelta

import pytest

from tasmota_dashboard import plugs as sp
from tasmota_dashboard.demo import FakePlug

ALL = {d: True for d in sp.DAYS}


def events():
    return [json.loads(line) for line in sp.log_file().read_text().splitlines()]


@pytest.mark.parametrize("text,when,expected", [
    ("6:05", "time", "06:05"), ("24:00", "time", None), ("-06:00", "time", None), ("6am", "time", None),
    ("06:60", "time", None), ("-0:30", "sunset", "-00:30"), ("00:00", "sunrise", "+00:00"), ("+12:00", "sunset", None)])
def test_times(text, when, expected):
    assert sp.normalise_time(text, when) == expected


def test_weekdays_are_translated_to_sunday_first():
    row = {"active": True, "action": "on", "when": "time", "time": "06:00", **{d: d in ("Mo", "Su") for d in sp.DAYS}}
    timer = sp.row_to_timer(row)
    assert timer["Days"] == "1100000" and timer["Action"] == 1 and timer["Repeat"] == 1
    assert sp.timer_to_row(timer) == row
    assert sp.timer_to_row({**timer, "Days": "SM-----"})["Mo"] is True


def test_row_without_weekday_is_refused():
    with pytest.raises(ValueError, match="no weekday"):
        sp.row_to_timer({"action": "on", "when": "time", "time": "06:00"})


@pytest.mark.parametrize("data,on", [
    ({"Status": {"Power": 1}}, True), ({"Status": {"Power": 0}}, False),
    ({"Status": {"Power": "0"}}, False), ({"Status": {"Power": "1"}}, True),
    ({"Status": {"Power": "1"}, "StatusSTS": {"POWER": "OFF"}}, False)])
def test_on_state_of_old_and_new_firmware(data, on):
    assert sp.parse_status({**data, "StatusNET": {"Mac": "aa"}})["on"] is on


def test_dead_address_is_a_status_not_an_error(plug):
    assert sp.probe("127.0.0.1:1", timeout=0.3) is None
    plug.stop()
    assert sp.status(plug.mac)["online"] is False


def test_switch_reads_the_state_back(plug):
    assert sp.switch(plug.mac, True)["ok"] and plug.on
    plug.answer = lambda c, real=plug.answer: real("Power") if c.startswith("Power") else real(c)     # ignores orders
    r = sp.switch(plug.mac, False)
    assert not r["ok"] and r["on"] is True


def test_ai_is_refused_until_a_person_releases_the_plug(plug):
    assert sp.plugs()[plug.mac]["ai_control"] is False
    r = sp.ai_switch("DESK LAMP", True, "test")
    assert not r["ok"] and "not released" in r["error"] and not plug.on
    assert not any(c.startswith("Power") for c in plug.commands)
    assert events()[-1]["event"] == "ai_refused"
    sp.set_fields(plug.mac, ai_control=True)
    assert sp.ai_switch("desk lamp", True, "test")["ok"] and plug.on
    assert events()[-1]["by"] == "ai"


def test_two_plugs_with_one_name_are_never_guessed(plug):
    twin = FakePlug("x", "02:00:00:00:00:BB")
    sp.add(sp.probe(twin.ip), "desk lamp")
    for mac in (plug.mac, twin.mac):
        sp.set_fields(mac, ai_control=True)
    assert not sp.ai_switch("desk lamp", True, "test")["ok"] and not plug.on and not twin.on
    assert sp.find(twin.mac)[0] == twin.mac
    twin.stop()


def test_another_device_at_the_old_address_is_not_switched(plug):
    plug.mac, known = "02:00:00:00:00:CC", plug.mac
    assert sp.status(known)["online"] is False
    assert not sp.switch(known, True)["ok"] and not plug.on


def test_scan_finds_plugs_and_updates_a_moved_address(plug):
    with sp.update_json(sp.registry_file(), sp._empty) as reg:
        reg["plugs"][plug.mac]["ip"] = "127.0.0.1:1"
    found = sp.discover(addresses=[plug.ip, "127.0.0.1:1"], timeout=0.5)
    assert [f["mac"] for f in found] == [plug.mac] and sp.plugs()[plug.mac]["ip"] == plug.ip


def test_a_name_cannot_smuggle_in_a_command(plug):
    sp.rename(plug.mac, "lamp; Power On")
    assert not plug.on and plug.name == "lamp Power On"
    assert sp.rename(plug.mac, " ; ") is False


def test_schedule_round_trip_and_clearing(plug):
    rows = [{"active": True, "action": "on", "when": "sunset", "time": "-00:30", **ALL},
            {"active": True, "action": "off", "when": "time", "time": "23:00", **ALL}]
    assert sp.set_schedule(plug.mac, rows)["ok"]
    assert sp.get_schedule(plug.mac) == {"enabled": True, "rows": rows}
    assert sp.set_schedule(plug.mac, [])["ok"]
    assert sp.get_schedule(plug.mac) == {"enabled": False, "rows": []}
    assert not sp.set_schedule(plug.mac, rows * 9)["ok"]


def test_a_bad_row_changes_nothing_on_the_plug(plug):
    before = json.dumps(plug.timers)
    assert not sp.set_schedule(plug.mac, [{"action": "on", "when": "time", "time": "25:00", **ALL}])["ok"]
    assert json.dumps(plug.timers) == before


def test_power_cut_setting_and_position(plug):
    assert sp.set_power_on_state(plug.mac, 0) and plug.power_on_state == 0
    assert not sp.set_power_on_state(plug.mac, 2)
    assert sp.set_location(plug.mac, 52.52, 13.4) and sp.location(plug.mac) == (52.52, 13.4)


def test_plug_with_a_password(plug, write_config):
    plug.password = "secret"
    assert sp.status(plug.mac)["online"] is False
    write_config("plug_password: secret\n")
    assert sp.status(plug.mac)["online"] is True


def test_damaged_list_is_not_overwritten(plug):
    sp.registry_file().write_text("{broken")
    with pytest.raises(ValueError):
        sp.set_fields(plug.mac, note="x")
    assert sp.registry_file().read_text() == "{broken"


def test_only_known_settings_can_be_set(plug):
    with pytest.raises(ValueError):
        sp.set_fields(plug.mac, ip="10.0.0.1")


def test_scheduled_hours():
    on = {"active": True, "action": "on", "when": "time", "time": "14:00", **ALL}
    off = {"active": True, "action": "off", "when": "time", "time": "02:00", **ALL}
    start = datetime(2026, 11, 21, 18, 0)
    hours = sp.scheduled_on_hours([on, off], start, start + timedelta(days=7), True)
    assert sum(hours.values()) / 7 == pytest.approx(12) and hours[date(2026, 11, 21)] == pytest.approx(6)
    assert sp.scheduled_on_hours([on], start, start + timedelta(days=7), True) is None
    sun = [{**on, "when": "sunset", "time": "-00:30"}, {**off, "time": "23:00"}]
    day = datetime(2026, 11, 22)
    assert sp.scheduled_on_hours(sun, day, day + timedelta(days=1), False, "08:08", "17:03")[day.date()] == pytest.approx(6.45)
