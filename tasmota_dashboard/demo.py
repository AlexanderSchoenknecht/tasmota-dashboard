"""Pretend plugs, for trying the dashboard without hardware and for the tests.

Each one is a small web server on this computer that answers the Tasmota commands
the dashboard uses.
"""
from __future__ import annotations

import json
import random
import threading
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from . import config, energy
from . import plugs as sp


class FakePlug:
    def __init__(self, name: str, mac: str, watts: float = 0.0, on: bool = False, password: str = ""):
        self.name, self.mac, self.watts, self.on, self.password = name, mac, watts, on, password
        self.total, self.today, self.power_on_state, self.timers_on = 12.5, 0.0, 3, False
        self.timers = {i: dict(sp._BLANK_TIMER) for i in range(1, sp.MAX_TIMERS + 1)}
        self.lat, self.lon = 48.85836, 2.294442        # Tasmota's factory setting: Paris
        self.commands: list[str] = []
        plug = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                q = parse_qs(urlsplit(self.path).query)
                if plug.password and q.get("password", [""])[0] != plug.password:
                    reply = {"WARNING": "Need user=<username>&password=<password>"}
                else:
                    reply = plug.answer(q.get("cmnd", [""])[0])
                body = json.dumps(reply).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.ip = f"127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()

    def answer(self, command: str) -> dict:
        self.commands.append(command)
        word, _, arg = command.partition(" ")
        word = word.lower()
        if word == "backlog":
            for part in arg.split(";"):
                self.answer(part.strip())
            return {}
        if word == "status":
            watts = round(self.watts * random.uniform(0.97, 1.03)) if self.on else 0
            return {"Status": {"DeviceName": self.name, "Power": str(int(self.on)),
                               "PowerOnState": self.power_on_state},
                    "StatusFWR": {"Version": "14.0.0(demo)"},
                    "StatusNET": {"Mac": self.mac, "IPAddress": self.ip, "Hostname": self.name.replace(" ", "-")},
                    "StatusTIM": {"Sunrise": "07:58", "Sunset": "16:41"},
                    "StatusSNS": {"ENERGY": {"Power": watts, "Voltage": 230, "Current": round(watts / 230, 2),
                                             "Today": self.today, "Total": self.total}},
                    "StatusSTS": {"POWER": "ON" if self.on else "OFF", "Wifi": {"RSSI": 82}}}
        if word == "power":
            if arg:
                self.on = arg.lower() == "on"
            return {"POWER": "ON" if self.on else "OFF"}
        if word == "poweronstate":
            self.power_on_state = int(arg)
            return {"PowerOnState": self.power_on_state}
        if word == "timers":
            if arg:
                self.timers_on = arg == "1"
            return {"Timers": "ON" if self.timers_on else "OFF", **{f"Timer{i}": t for i, t in self.timers.items()}}
        if word.startswith("timer"):
            i = int(word[5:])
            self.timers[i] = json.loads(arg)
            return {f"Timer{i}": self.timers[i]}
        if word == "latitude":
            self.lat = float(arg) if arg else self.lat
            return {"Latitude": self.lat}
        if word == "longitude":
            self.lon = float(arg) if arg else self.lon
            return {"Longitude": self.lon}
        if word == "devicename":
            self.name = arg
            return {"DeviceName": self.name}
        return {"Command": "Unknown"}


DEMO_CONFIG = """currency: EUR
home: {latitude: 52.52, longitude: 13.40}
tariffs:
  - {from: 2026-01-01, price_per_kwh: 0.30}
"""


def setup() -> list[FakePlug]:
    """Four pretend plugs with a month of made-up readings, and a new one for the wizard."""
    config.private_folder()
    config.config_file().write_text(DEMO_CONFIG, encoding="utf-8")
    every_day = {d: True for d in sp.DAYS}
    made = [(FakePlug("Aquarium light", "02:00:00:00:00:01", 95, True), "on from sunrise", True, 12),
            (FakePlug("3D printer", "02:00:00:00:00:02", 140, True), "never let an AI cut its power", False, 7),
            (FakePlug("Desk lamp", "02:00:00:00:00:03", 9, False), "", True, 4),
            (FakePlug("Dehumidifier", "02:00:00:00:00:04", 260, False), "workshop", False, 3)]
    rng, now = random.Random(7), datetime.now()
    for plug, note, ai, hours in made:
        sp.add(sp.probe(plug.ip), plug.name)
        sp.set_fields(plug.mac, note=note, ai_control=ai)
        total = 0.0
        energy.record(plug.mac, total, plug.watts, True, now - timedelta(days=29))
        for day in range(28, -1, -1):
            total += plug.watts * hours / 1000 * rng.uniform(0.7, 1.2)
            energy.record(plug.mac, round(total, 3), plug.watts, True, now - timedelta(days=day))
        plug.total = round(total, 3)
        plug.today = round(energy.daily(plug.mac, 1)[0]["kwh"], 3)
    sp.set_schedule(made[0][0].mac, [
        {"active": True, "action": "on", "when": "sunrise", "time": "-00:30", **every_day},
        {"active": True, "action": "off", "when": "time", "time": "23:30", **every_day}])
    new = FakePlug("Tasmota", "02:00:00:00:00:05")          # waits in "setup mode" for the wizard
    addresses = ", ".join(f'"{p.ip}"' for p in [m[0] for m in made] + [new])
    with config.config_file().open("a", encoding="utf-8") as f:
        f.write(f'setup_address: "{new.ip}"\nscan_addresses: [{addresses}]\n')
    return [m[0] for m in made] + [new]
