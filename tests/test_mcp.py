"""Talks to the server the way an AI client does: as its own process, over stdin and stdout."""
import asyncio
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from tasmota_dashboard import plugs as sp


def talk(*calls):
    async def run():
        params = StdioServerParameters(command=sys.executable, args=["-m", "tasmota_dashboard.mcp_server"], env=dict(os.environ))
        async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            return tools, [await session.call_tool(name, args) for name, args in calls]
    return asyncio.run(asyncio.wait_for(run(), 40))


def text(result):
    return " ".join(c.text for c in result.content)


def test_ai_reads_everything_but_switches_only_released_plugs(plug):
    switch = ("switch_plug", {"plug": "Desk lamp", "on": True, "reason": "user asked"})
    tools, (listed, schedule, report, refused, unknown) = talk(
        ("list_plugs", {}), ("get_schedule", {"plug": "desk lamp"}), ("energy_report", {}), switch,
        ("switch_plug", {"plug": "toaster", "on": True, "reason": "x"}))
    assert {t.name for t in tools} == {"list_plugs", "get_schedule", "energy_report", "switch_plug"}
    assert [t.name for t in tools if not t.annotations.readOnlyHint] == ["switch_plug"]
    assert not listed.isError and '"ai_may_switch": false' in text(listed)
    assert not schedule.isError and not report.isError
    assert refused.isError and "not released" in text(refused) and not plug.on
    assert unknown.isError

    sp.set_fields(plug.mac, ai_control=True)
    _, (done, no_reason) = talk(switch, ("switch_plug", {"plug": "Desk lamp", "on": False, "reason": " "}))
    assert not done.isError and plug.on
    assert no_reason.isError and plug.on
