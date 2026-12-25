"""`tasmota-setup`: put a new plug on your WiFi without a phone app or an account.

A new Tasmota plug opens its own WiFi. Join it with this computer, run this command,
and the WiFi details go straight to the plug. They are not stored or logged here.
"""
from __future__ import annotations

import argparse
import getpass
import sys

from . import config
from . import plugs as sp

PLUG_ADDRESS = "192.168.4.1"        # every Tasmota device in setup mode


def address() -> str:
    return str(config.load().get("setup_address") or PLUG_ADDRESS)       # the demo has its own


def problem(ssid: str, password: str) -> str:
    """Why these details can't be sent, or '' when they are fine."""
    if not ssid or len(ssid.encode()) > 32:
        return "The WiFi name must have 1 to 32 characters."
    if password and not 8 <= len(password.encode()) <= 63:
        return "A WiFi password has 8 to 63 characters."
    if any(c in ";\r\n" for c in ssid + password) or ssid != ssid.strip() or password != password.strip() \
            or ssid in ("0", "1", '"') or not password:
        return ("Tasmota can't take this name or password as a command (a semicolon, a space at the start or end, "
                f"or no password). Use the plug's own page instead: http://{PLUG_ADDRESS}")
    return ""


def send_wifi(ssid: str, password: str, second: tuple[str, str] | None = None, at: str | None = None) -> dict:
    """Send one or two WiFi networks to a plug in setup mode. {ok, error, name}"""
    where = at or address()
    for name, secret in [(ssid, password)] + ([second] if second else []):
        if why := problem(name, secret):
            return {"ok": False, "error": why}
    plug = sp.probe(where)
    if not plug:
        return {"ok": False, "error": f"No Tasmota plug answers at {where}. Is this computer on the plug's own WiFi?"}
    command = f"Backlog SSId1 {ssid}; Password1 {password}"
    if second:
        command += f"; SSId2 {second[0]}; Password2 {second[1]}"
    if sp.cmd(where, command, timeout=8) is None:
        return {"ok": False, "error": "The plug did not confirm. If its WiFi disappears, it probably took the details."}
    return {"ok": True, "error": "", "name": plug["device_name"]}


def main() -> None:
    ap = argparse.ArgumentParser(description="Put a new Tasmota plug on your WiFi, without an app.")
    ap.add_argument("--second", action="store_true", help="also enter a second WiFi the plug may use")
    args = ap.parse_args()
    print("First join the plug's own WiFi with this computer. Its name often starts with 'tasmota' or 'Smartplug'.")
    print("Then enter the WiFi the plug should use (2.4 GHz). The password stays hidden and goes only to the plug.\n")
    try:
        ssid, password = input("WiFi name: "), getpass.getpass("WiFi password: ")
        second = (input("Second WiFi name: "), getpass.getpass("Second WiFi password: ")) if args.second else None
    except (EOFError, KeyboardInterrupt):
        sys.exit("\nStopped, nothing was sent.")
    result = send_wifi(ssid, password, second)
    if not result["ok"]:
        sys.exit(result["error"])
    print(f"\nSent to {result['name'] or 'the plug'}. It restarts now.")
    print("Go back to your normal WiFi, wait a minute, then press 'Scan network' in the dashboard.")
    print("If the plug opens its own WiFi again, the name or password was wrong.")


if __name__ == "__main__":
    main()
