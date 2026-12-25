"""Addresses and WiFi details stay on this computer, and out of this repository."""
import json
import os
import re
import stat
import subprocess
from pathlib import Path

import pytest
from test_mcp import talk, text

from tasmota_dashboard import config
from tasmota_dashboard import plugs as sp

ROOT = Path(__file__).resolve().parent.parent
MAC = re.compile(r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b")


def test_ai_never_sees_mac_or_ip_address(plug):
    port = plug.ip.split(":")[1]
    calls = [("list_plugs", {}), ("get_schedule", {"plug": "Desk lamp"}), ("energy_report", {"plug": "Desk lamp"}),
             ("switch_plug", {"plug": "Desk lamp", "on": True, "reason": "x"}), ("get_schedule", {"plug": "nope"})]
    online = talk(*calls)[1]
    plug.stop()
    for answer in online + talk(*calls)[1]:
        assert not MAC.search(text(answer)) and "127.0.0.1" not in text(answer) and port not in text(answer)


def test_a_plug_without_a_name_does_not_show_its_mac(plug):
    sp.remove(plug.mac)
    sp.add({"mac": plug.mac, "ip": plug.ip, "device_name": "", "hostname": "Smartplug-0000AA-1"})
    assert sp.plugs()[plug.mac]["name"] == "New plug"


def test_event_log_holds_no_ip_address(plug):
    assert plug.ip not in sp.log_file().read_text() and json.loads(sp.log_file().read_text().splitlines()[0])


@pytest.mark.skipif(os.name == "nt", reason="Windows uses other permissions")
def test_data_folder_is_readable_only_by_its_owner(plug):
    assert stat.S_IMODE(config.home().stat().st_mode) == 0o700


def test_repository_contains_only_made_up_mac_addresses():
    listed = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True)
    if listed.returncode:
        pytest.skip("not a git checkout")
    for name in listed.stdout.splitlines():
        if not name.endswith(".png"):
            for mac in MAC.findall((ROOT / name).read_text(encoding="utf-8")):
                assert mac.startswith("02:00:00:00:00:"), f"{name} contains {mac}"
