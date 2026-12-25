"""MCP server: an AI assistant may read every plug, and switch only released ones.

Speaks MCP over stdin/stdout, so it opens no network port. There is deliberately no
tool to release a plug, rename it or change its schedule: those stay with a person,
in the dashboard.
"""
from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from . import config, energy
from . import plugs as sp

READ = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
SWITCH = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=False)

server = FastMCP("tasmota-dashboard", instructions=(
    "Smart plugs on the local network. Read any plug freely. switch_plug works only on plugs whose "
    "owner ticked 'AI may switch this plug'. If it refuses, tell the user; do not look for another way. "
    "Switching affects real appliances: do it only when the user asked for it."))


def _plug(name: str) -> tuple[str, dict]:
    hit = sp.find(name)
    if not hit:
        known = ", ".join(sorted(p["name"] for p in sp.plugs().values())) or "none yet"
        raise ValueError(f"No single plug is called {name!r}. Known plugs: {known}")
    return hit


def _public(p: dict, s: dict) -> dict[str, Any]:
    out: dict[str, Any] = {"name": p["name"], "note": p.get("note", ""), "online": s["online"],
                           "ai_may_switch": p.get("ai_control") is True}
    if not s["online"]:
        return out | {"reason": s.get("reason", "")}
    out["on"] = s["on"]
    if s["has_energy"]:
        out |= {"watts": s["watts"], "kwh_today": s["kwh_today"], "kwh_total": s["kwh_total"]}
    return out


@server.tool(annotations=READ)
def list_plugs() -> list[dict[str, Any]]:
    """All known plugs: name, on or off, power in watts, energy today, and whether AI may switch them."""
    known, states = sp.plugs(), sp.status_all()
    return [_public(p, states.get(mac, {"online": False})) for mac, p in known.items()]


@server.tool(annotations=READ)
def get_schedule(plug: str) -> dict[str, Any]:
    """The on/off schedule stored on one plug. `plug` is its name."""
    mac, p = _plug(plug)
    schedule = sp.get_schedule(mac)
    if schedule is None:
        raise ValueError(f"{p['name']} did not answer, so its schedule can't be read")
    return {"name": p["name"], **schedule}


@server.tool(annotations=READ)
def energy_report(plug: str = "", days: int = 7) -> dict[str, Any]:
    """Energy use and cost: today, this month, and per day. Leave `plug` empty for all plugs together.
    `days` is 1 to 90. Costs are null when no tariff is set."""
    if not 1 <= days <= 90:
        raise ValueError("days must be between 1 and 90")
    mac, name = (None, "all plugs") if not plug.strip() else (lambda h: (h[0], h[1]["name"]))(_plug(plug))
    s = energy.summary(mac)
    priced = s["has_tariff"]

    def money(v: float | None) -> float | None:
        return round(v, 2) if priced and v is not None else None
    return {"plug": name, "currency": config.currency(),
            "today": {"kwh": round(s["today_kwh"], 3), "cost": money(s["today_cost"])},
            "this_month": {"kwh": round(s["month_kwh"], 3), "cost": money(s["month_cost"])},
            "per_day": [{"day": d["day"].isoformat(), "kwh": round(d["kwh"], 3), "cost": money(d["cost"])}
                        for d in energy.daily(mac, days)],
            "last_reading": s["last_sample"].isoformat() if s["last_sample"] else None,
            "logger_running": not s["stale"]}


@server.tool(annotations=SWITCH)
def switch_plug(plug: str, on: bool, reason: str) -> dict[str, Any]:
    """Switch one plug on or off and confirm its new state. Works only when its owner released it for AI.
    `reason` is written to the event log, so say in a few words why."""
    if not reason.strip():
        raise ValueError("give a reason; it goes into the event log")
    result = sp.ai_switch(plug, on, reason.strip()[:200])
    if not result["ok"]:
        raise ValueError(result["error"])
    return {"plug": plug, "on": result["on"], "confirmed": True}


def main() -> None:
    server.run()


if __name__ == "__main__":
    main()
