"""Tasmota plugs: find them, read them, switch them, edit their schedules.

- Plugs are remembered by MAC address, so a changed IP never breaks one.
- An unreachable plug is a status, not an exception.
- Schedules live ON the plug (Tasmota's 16 timers) and run without this program.
- AI switching is opt-in per plug: `ai_switch()` refuses every plug whose
  `ai_control` flag is off. `switch()` is the human path (the dashboard button).
"""
from __future__ import annotations

import json
import re
import socket
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import requests

from . import config
from .store import read_json, update_json

TIMEOUT_S = 3.0
MAX_TIMERS = 16
DAYS = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]          # Monday first; Tasmota is Sunday first
MODES = ["time", "sunrise", "sunset"]                      # Tasmota timer Mode 0 / 1 / 2
POWER_ON_STATES = {                                        # Tasmota PowerOnState
    0: "stay OFF",
    1: "switch ON",
    3: "return to the state before the cut",
}


def registry_file() -> Path:
    return config.home() / "plugs.json"


def log_file() -> Path:
    return config.home() / "events.jsonl"


# ── talking to one plug ──────────────────────────────────────────────────────

def cmd(ip: str, command: str, timeout: float = TIMEOUT_S) -> dict | None:
    """Run one Tasmota command. Returns the JSON reply, or None when nothing
    answers, or what answers is not Tasmota."""
    params = {"cmnd": command}
    settings = config.load()
    if settings.get("plug_password"):
        params |= {"user": str(settings.get("plug_user") or "admin"), "password": str(settings["plug_password"])}
    try:
        data = requests.get(f"http://{ip}/cm", params=params, timeout=timeout).json()
    except (requests.RequestException, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _is_on(data: dict) -> bool:
    """The relay state. Newer firmware reports Status.Power as text ("0"), which
    is why this never relies on a plain bool()."""
    sts = data.get("StatusSTS") or {}
    state = sts.get("POWER", sts.get("POWER1"))
    if state is not None:
        return str(state).upper() == "ON"
    return str((data.get("Status") or {}).get("Power", 0)).strip("0") != ""


def parse_status(data: dict | None) -> dict | None:
    """A `Status 0` reply as one flat dict, or None if it is not one."""
    if not data or "StatusNET" not in data:
        return None
    st, net = data.get("Status") or {}, data["StatusNET"]
    energy = (data.get("StatusSNS") or {}).get("ENERGY") or {}
    sts, tim = data.get("StatusSTS") or {}, data.get("StatusTIM") or {}
    return {
        "mac": str(net.get("Mac", "")).upper(),
        "ip": net.get("IPAddress", ""),
        "hostname": net.get("Hostname", ""),
        "device_name": st.get("DeviceName", ""),
        "on": _is_on(data),
        "power_on_state": st.get("PowerOnState"),
        "version": (data.get("StatusFWR") or {}).get("Version", ""),
        "has_energy": bool(energy),
        "watts": energy.get("Power"),
        "volts": energy.get("Voltage"),
        "amps": energy.get("Current"),
        "kwh_today": energy.get("Today"),
        "kwh_total": energy.get("Total"),
        "wifi_percent": (sts.get("Wifi") or {}).get("RSSI"),
        "sunrise": tim.get("Sunrise", ""),
        "sunset": tim.get("Sunset", ""),
    }


def probe(ip: str, timeout: float = TIMEOUT_S) -> dict | None:
    """Status of whatever answers at `ip`, or None if it is not a Tasmota device."""
    return parse_status(cmd(ip, "Status 0", timeout))


def local_subnet() -> str:
    """First three parts of this machine's address, e.g. '192.168.1'."""
    if config.load().get("subnet"):
        return str(config.load()["subnet"])
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("192.0.2.1", 9))            # documentation address; UDP connect sends nothing
        return s.getsockname()[0].rsplit(".", 1)[0]


def discover(subnet: str | None = None, timeout: float = 4.0, addresses: list[str] | None = None) -> list[dict]:
    """Ask every address of the /24 network and return the Tasmota devices. The wait is
    long on purpose: a plug with weak WiFi was missed with 1.5 seconds.
    Also updates the stored address of plugs we already know."""
    addresses = addresses or config.load().get("scan_addresses")       # the demo looks only at its own plugs
    if addresses is None:
        subnet = subnet or local_subnet()
        addresses = [f"{subnet}.{i}" for i in range(1, 255)]
    with ThreadPoolExecutor(max_workers=64) as pool:
        found = [s for s in pool.map(lambda ip: probe(ip, timeout), addresses) if s and s["mac"]]
    by_mac = {s["mac"]: s["ip"] for s in found}
    if any(mac in by_mac and by_mac[mac] != p.get("ip") for mac, p in plugs().items()):
        with update_json(registry_file(), _empty) as reg:
            for mac, p in reg["plugs"].items():
                p["ip"] = by_mac.get(mac, p.get("ip"))
    return sorted(found, key=lambda s: s["ip"])


# ── the list of known plugs ──────────────────────────────────────────────────

def _empty() -> dict:
    return {"plugs": {}}


def plugs() -> dict[str, dict]:
    """{mac: {name, ip, ai_control, note, added}}"""
    return read_json(registry_file(), _empty)["plugs"]


def log(mac: str, event: str, **extra: Any) -> None:
    """One line per action, including refused AI requests."""
    config.private_folder()
    with log_file().open("a", encoding="utf-8") as f:
        f.write(json.dumps({"time": datetime.now().isoformat(timespec="seconds"), "mac": mac,
                            "event": event, **extra}, ensure_ascii=False) + "\n")


def clean_name(name: str) -> str:
    """A name that is safe to send. Tasmota splits commands at ';', so a name such as
    'lamp; Power Off' would otherwise switch the plug."""
    return re.sub(r"\s+", " ", re.sub(r"[;\x00-\x1f\x7f]", " ", str(name))).strip()[:32]


def add(status: dict, name: str = "") -> None:
    """Remember a discovered plug. AI control starts OFF."""
    mac = status["mac"]
    with update_json(registry_file(), _empty) as reg:
        entry = reg["plugs"].setdefault(mac, {
            "name": clean_name(name) or clean_name(status.get("device_name") or "") or "New plug",
            "ip": status["ip"], "ai_control": False, "note": "",
            "added": datetime.now().isoformat(timespec="seconds"),
        })
        entry["ip"] = status["ip"]
    log(mac, "added")


def remove(mac: str) -> None:
    """Forget a plug here. The plug itself and its schedule are untouched."""
    with update_json(registry_file(), _empty) as reg:
        reg["plugs"].pop(mac, None)
    log(mac, "removed")


def set_fields(mac: str, **fields: Any) -> None:
    unknown = set(fields) - {"name", "ai_control", "note"}
    if unknown:
        raise ValueError(f"not a plug setting: {', '.join(sorted(unknown))}")
    with update_json(registry_file(), _empty) as reg:
        if mac in reg["plugs"]:
            reg["plugs"][mac].update(fields)
    if "ai_control" in fields:
        log(mac, "ai_control", allowed=bool(fields["ai_control"]))


def find(name_or_mac: str) -> tuple[str, dict] | None:
    """A plug by MAC or by name (any case). None when nothing matches, or when two
    plugs share the name: guessing could switch the wrong one."""
    key, known = name_or_mac.strip(), plugs()
    if key.upper() in known:
        return key.upper(), known[key.upper()]
    hits = [(mac, p) for mac, p in known.items() if p.get("name", "").strip().lower() == key.lower()]
    return hits[0] if len(hits) == 1 else None


# ── reading and switching a known plug ───────────────────────────────────────

def status(mac: str) -> dict:
    """Live status, always with `online`. A device that answers at the stored address
    with a different MAC counts as offline: the address has moved."""
    p = plugs().get(mac)
    if not p:
        return {"online": False, "reason": "not in the list"}
    s = probe(p.get("ip", ""))
    if not s:
        return {"online": False, "reason": "no answer"}
    if s["mac"] != mac:
        return {"online": False, "reason": "another device has its address now; scan the network to find it again"}
    return {"online": True, **s, "ip": p["ip"]}


def status_all() -> dict[str, dict]:
    macs = list(plugs())
    if not macs:
        return {}
    with ThreadPoolExecutor(max_workers=min(16, len(macs))) as pool:
        return dict(zip(macs, pool.map(status, macs)))


def _ip_checked(mac: str) -> str | None:
    s = status(mac)
    return s["ip"] if s.get("online") else None


def switch(mac: str, on: bool, by: str = "user", reason: str = "") -> dict:
    """Switch a plug and read the state back. {ok, on, error}"""
    ip = _ip_checked(mac)
    if not ip:
        log(mac, "switch", on=on, ok=False, by=by, reason=reason, error="not reachable")
        return {"ok": False, "error": "plug not reachable"}
    cmd(ip, f"Power {'On' if on else 'Off'}")
    back = cmd(ip, "Power") or {}
    state = back.get("POWER", back.get("POWER1"))
    now_on = None if state is None else str(state).upper() == "ON"
    ok = now_on == on
    log(mac, "switch", on=on, ok=ok, by=by, reason=reason)
    return {"ok": ok, "on": now_on, "error": "" if ok else "the plug did not confirm the new state"}


def ai_switch(name_or_mac: str, on: bool, reason: str) -> dict:
    """The only switching path for AI tools. Refuses plugs without the tick
    'AI may switch this plug', and logs the refusal."""
    hit = find(name_or_mac)
    if not hit:
        return {"ok": False, "error": f"no single plug is called {name_or_mac!r}"}
    mac, p = hit
    if p.get("ai_control") is not True:
        log(mac, "ai_refused", on=on, reason=reason)
        return {"ok": False, "error": f"'{p.get('name')}' is not released for AI control. "
                                      "Only a person can release it, in the dashboard."}
    return switch(mac, on, by="ai", reason=reason)


def rename(mac: str, name: str) -> bool:
    """New name in the list and on the plug's own web page."""
    name = clean_name(name)
    if not name:
        return False
    set_fields(mac, name=name)
    ip = _ip_checked(mac)
    if ip:
        cmd(ip, f"Backlog DeviceName {name}; FriendlyName1 {name}")
    log(mac, "renamed", name=name)
    return True


def set_power_on_state(mac: str, state: int) -> bool:
    ip = _ip_checked(mac)
    if not ip or state not in POWER_ON_STATES:
        return False
    ok = (cmd(ip, f"PowerOnState {state}") or {}).get("PowerOnState") == state
    log(mac, "power_on_state", state=state, ok=ok)
    return ok


def location(mac: str) -> tuple[float, float] | None:
    ip = _ip_checked(mac)
    if not ip:
        return None
    lat, lon = cmd(ip, "Latitude") or {}, cmd(ip, "Longitude") or {}
    try:
        return float(lat["Latitude"]), float(lon["Longitude"])
    except (KeyError, TypeError, ValueError):
        return None


def set_location(mac: str, lat: float, lon: float) -> bool:
    """The plug works out sunrise and sunset from this position."""
    ip = _ip_checked(mac)
    if not ip:
        return False
    cmd(ip, f"Latitude {lat:.6f}")
    cmd(ip, f"Longitude {lon:.6f}")
    back = location(mac)
    ok = back is not None and abs(back[0] - lat) < 0.001 and abs(back[1] - lon) < 0.001
    log(mac, "location", ok=ok)
    return ok


# ── schedules (Tasmota timers) ───────────────────────────────────────────────
# Row: {"active": bool, "action": "on"|"off", "when": "time"|"sunrise"|"sunset",
#           "time": "HH:MM" (clock) or "+HH:MM"/"-HH:MM" (offset to the sun event),
#           "Mo".."Su": bool}
# Tasmota: Days string is SUNDAY first ("SMTWTFS"); Mode 0 clock / 1 sunrise / 2 sunset;
#          Action 0 off / 1 on; Repeat 1 = every week.

_TIME_RE = re.compile(r"^([+-]?)(\d{1,2}):(\d{2})$")


def normalise_time(text: str, when: str) -> str | None:
    """'6:5' is rejected, '6:05' → '06:05'. Sun modes keep a sign ('-00:30');
    clock mode must be 00:00–23:59, a sun offset at most ±11:59."""
    m = _TIME_RE.match(str(text or "").strip())
    if not m:
        return None
    sign, hh, mm = m.group(1), int(m.group(2)), int(m.group(3))
    if mm > 59:
        return None
    if when == "time":
        return None if (sign or hh > 23) else f"{hh:02d}:{mm:02d}"
    if hh > 11:
        return None
    return f"{'-' if sign == '-' else '+'}{hh:02d}:{mm:02d}"


def timer_to_row(t: dict) -> dict:
    days = str(t.get("Days", "0000000")).ljust(7, "0")
    sun_first = [c not in "0-" for c in days[:7]]              # S M T W T F S
    mon_first = sun_first[1:] + sun_first[:1]
    mode = int(t.get("Mode", 0))
    when = MODES[mode] if 0 <= mode < len(MODES) else "time"
    time_s = str(t.get("Time", "00:00"))
    if when != "time" and time_s[:1] not in "+-":
        time_s = "+" + time_s
    return {"active": bool(t.get("Enable", 0)),
            "action": "on" if int(t.get("Action", 0)) == 1 else "off",
            "when": when, "time": time_s,
            **dict(zip(DAYS, mon_first))}


def row_to_timer(row: dict) -> dict:
    """Raises ValueError with a readable message on a bad row."""
    when = row.get("when") or "time"
    if when not in MODES:
        raise ValueError(f"unknown 'when': {when!r}")
    t = normalise_time(row.get("time", ""), when)
    if t is None:
        raise ValueError(
            f"bad time {row.get('time')!r} — use HH:MM" + ("" if when == "time" else " with + or − for the offset"))
    mon_first = [bool(row.get(d)) for d in DAYS]
    if not any(mon_first):
        raise ValueError("no weekday ticked")
    sun_first = mon_first[-1:] + mon_first[:-1]
    return {"Enable": 1 if row.get("active", True) else 0, "Mode": MODES.index(when), "Time": t,
            "Window": 0, "Days": "".join("1" if d else "0" for d in sun_first),
            "Repeat": 1, "Output": 1, "Action": 1 if row.get("action") == "on" else 0}


_BLANK_TIMER = {"Enable": 0, "Mode": 0, "Time": "00:00", "Window": 0, "Days": "0000000",
                "Repeat": 0, "Output": 1, "Action": 0}


def _is_blank(t: dict) -> bool:
    return not t.get("Enable") and str(t.get("Days", "0000000")).strip("0-") == "" \
        and str(t.get("Time", "00:00")) in ("00:00", "+00:00")


def get_schedule(mac: str) -> dict | None:
    """{"enabled": bool, "rows": [rows]} read from the plug, None if offline."""
    ip = _ip_checked(mac)
    data = cmd(ip, "Timers") if ip else None
    if not data:
        return None
    rows = []
    for i in range(1, MAX_TIMERS + 1):
        t = data.get(f"Timer{i}")
        if isinstance(t, dict) and not _is_blank(t):
            rows.append(timer_to_row(t))
    return {"enabled": str(data.get("Timers", "OFF")).upper() == "ON", "rows": rows}


def set_schedule(mac: str, rows: list[dict]) -> dict:
    """Write the rows into Timer1..16 (unused slots are cleared), switch the
    plug's timer function on when at least one row is active, then read back.
    {ok, error, written}"""
    if len(rows) > MAX_TIMERS:
        return {"ok": False, "error": f"a plug holds at most {MAX_TIMERS} timers"}
    try:
        timers = [row_to_timer(r) for r in rows]
    except ValueError as e:
        return {"ok": False, "error": str(e)}
    ip = _ip_checked(mac)
    if not ip:
        return {"ok": False, "error": "plug not reachable"}
    for i in range(1, MAX_TIMERS + 1):
        t = timers[i - 1] if i <= len(timers) else _BLANK_TIMER
        if cmd(ip, f"Timer{i} {json.dumps(t, separators=(',', ':'))}") is None:
            return {"ok": False, "error": f"plug stopped answering at timer {i}"}
    any_active = any(t["Enable"] for t in timers)
    cmd(ip, f"Timers {1 if any_active else 0}")
    back = get_schedule(mac)
    ok = back is not None and [row_to_timer(r) for r in back["rows"]] == timers \
        and back["enabled"] == any_active
    log(mac, "schedule", rows=len(timers), ok=ok)
    return {"ok": ok, "written": len(timers),
            "error": "" if ok else "the plug's timers differ from what was sent — reload and check"}


# ── what a schedule means in hours (for cost estimates) ──────────────────────

def _event_time(row: dict, day: date, sunrise: str, sunset: str) -> datetime | None:
    """When `row` fires on `day`, or None (weekday not ticked / time unreadable)."""
    if not row.get("active") or not row.get(DAYS[day.weekday()]):
        return None
    when = row.get("when", "time")
    t = normalise_time(row.get("time", ""), when)
    if t is None:
        return None
    base = datetime.combine(day, datetime.min.time())
    if when == "time":
        return base + timedelta(hours=int(t[:2]), minutes=int(t[3:]))
    sun = normalise_time(sunrise if when == "sunrise" else sunset, "time")
    if sun is None:
        return None
    off = timedelta(hours=int(t[1:3]), minutes=int(t[4:]))
    return base + timedelta(hours=int(sun[:2]), minutes=int(sun[3:])) + (-off if t[0] == "-" else off)


def scheduled_on_hours(rows: list[dict], start: datetime, end: datetime, on_at_start: bool,
                       sunrise: str = "", sunset: str = "") -> dict[date, float] | None:
    """Hours the plug will be ON per calendar day between start and end, if only
    its schedule switches it. None when the schedule can't answer that: no active
    row, or only 'on' rows / only 'off' rows (then it never cycles).
    Sun-based rows use today's sunrise/sunset for every day — close enough for a month."""
    active = [r for r in rows if r.get("active")]
    if not ({"on", "off"} <= {r.get("action") for r in active}):
        return None
    events = []
    day = start.date() - timedelta(days=1)
    while day <= end.date():
        for r in active:
            t = _event_time(r, day, sunrise, sunset)
            if t is not None and start < t < end:
                events.append((t, r["action"] == "on"))
        day += timedelta(days=1)
    events.sort()
    out: dict[date, float] = {}
    state, cur = on_at_start, start
    for t, new_state in events + [(end, state)]:
        if state:                                        # book [cur, t) per calendar day
            a = cur
            while a < t:
                b = min(t, datetime.combine(a.date() + timedelta(days=1), datetime.min.time()))
                out[a.date()] = out.get(a.date(), 0.0) + (b - a).total_seconds() / 3600.0
                a = b
        state, cur = new_state, t
    return out
