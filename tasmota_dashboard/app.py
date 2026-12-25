"""The dashboard page. Start it with `tasmota-dashboard`."""
from datetime import date

import pandas as pd
import streamlit as st

from tasmota_dashboard import config, wizard
from tasmota_dashboard import energy as pe
from tasmota_dashboard import plugs as sp

_COLS = ["active", "action", "when", "time"] + sp.DAYS
_NEW_ROW = {"active": True, "action": "on", "when": "time", "time": "06:00",
            **{d: True for d in sp.DAYS}}


def _sched_key(mac: str) -> str:
    return f"sh_sched_{mac}"


def _load_schedule(mac: str, force: bool = False) -> dict | None:
    """Schedule + location, read from the plug once and kept in session state."""
    key = _sched_key(mac)
    if force or key not in st.session_state:
        sched = sp.get_schedule(mac)
        if sched is None:
            st.session_state.pop(key, None)
            return None
        sched["location"] = sp.location(mac)
        st.session_state[key] = sched
        st.session_state[f"sh_ver_{mac}"] = st.session_state.get(f"sh_ver_{mac}", 0) + 1
    return st.session_state[key]


def _render_price():
    st.caption("One price for all plugs. Use the full price per kWh from your bill, with grid fees and taxes but without "
               "fixed monthly fees. **When your price changes, add a row** with the day it starts: earlier days keep "
               "their old price.")
    table = pd.DataFrame(pe.tariffs() or [(date(date.today().year, 1, 1), None)], columns=["from", "price"])
    currency = st.text_input("Currency", value=config.currency(), max_chars=5, key="price_currency")
    edited = st.data_editor(table, num_rows="dynamic", hide_index=True, width="stretch", key="price_table", column_config={
        "from": st.column_config.DateColumn("Valid from", required=True, format="YYYY-MM-DD"),
        "price": st.column_config.NumberColumn("Price per kWh", required=True, min_value=0.0, format="%.4f",
                                               help="In the currency above: 0.30 means 30 cents.")})
    if st.button("Save prices", type="primary"):
        rows = [(pd.Timestamp(r["from"]).date(), float(r["price"])) for r in edited.to_dict("records")
                if not pd.isna(r["from"]) and not pd.isna(r["price"])]
        try:
            config.save_prices(currency.strip().upper(), rows)
        except ValueError as e:
            st.error(str(e))
        else:
            st.session_state.pop("price_table", None)
            st.rerun()


def _render_top():
    c1, c2, c3, c4, _ = st.columns([2, 2, 2, 1.5, 1.5])
    if c1.button("➕ Add a plug", type="primary", width="stretch"):
        wizard.go("start")
    if c2.button("🔍 Scan network", width="stretch",
                 help="Finds new plugs, and known plugs whose address changed (up to about 20 seconds)."):
        wizard.scan()
        wizard.go("find")
    with c3.popover("⚡ Electricity price", width="stretch"):
        _render_price()
    if c4.button("🔄 Refresh", width="stretch"):
        st.rerun()


def _render_schedule(mac: str, online: bool):
    if not online:
        st.caption("Plug offline — its schedule can't be read. The schedule stored on the plug keeps running.")
        return
    sched = _load_schedule(mac)
    if sched is None:
        st.warning("The plug did not return its timers.")
        return

    st.caption("**when** = `time`: clock time `HH:MM`. `sunrise` / `sunset`: offset to the sun event, "
               "e.g. `-00:30` = half an hour before, `+00:00` = exactly. Up to 16 rows. "
               "Add a row at the bottom of the table; tick a row and press Delete to remove it.")
    df = pd.DataFrame(sched["rows"], columns=_COLS) if sched["rows"] else pd.DataFrame(columns=_COLS)
    for col in ["active"] + sp.DAYS:
        df[col] = df[col].astype(bool)
    cfg = {
        "active": st.column_config.CheckboxColumn("Active", default=True),
        "action": st.column_config.SelectboxColumn("Switch", options=["on", "off"], default="on", required=True),
        "when": st.column_config.SelectboxColumn("When", options=sp.MODES, default="time", required=True),
        "time": st.column_config.TextColumn("Time / offset", default="06:00", required=True),
        **{d: st.column_config.CheckboxColumn(d, default=True) for d in sp.DAYS},
    }
    edited = st.data_editor(df, column_config=cfg, num_rows="dynamic", hide_index=True,
                            width="stretch",
                            key=f"sh_editor_{mac}_{st.session_state.get(f'sh_ver_{mac}', 0)}")

    c1, c2, c3 = st.columns([1, 1, 4])
    if c1.button("💾 Save to plug", key=f"sh_save_{mac}", type="primary"):
        rows = [{**_NEW_ROW, **{k: v for k, v in r.items() if not pd.isna(v)}}
                for r in edited.to_dict("records")]
        res = sp.set_schedule(mac, rows)
        if res["ok"]:
            _load_schedule(mac, force=True)
            st.success(f"Schedule saved on the plug ({res['written']} row(s)) and read back.")
        else:
            st.error(f"Not saved: {res['error']}")
    if c2.button("↩ Reload from plug", key=f"sh_reload_{mac}"):
        _load_schedule(mac, force=True)
        st.rerun()
    if sched["rows"] and not sched["enabled"]:
        st.warning("The plug's timer function is switched OFF — no row will fire. Save to switch it on.")

    home = config.home_position()
    loc = sched.get("location")
    uses_sun = any(r["when"] != "time" for r in sched["rows"])
    if loc:
        at_home = home is not None and abs(loc[0] - home[0]) < 0.05 and abs(loc[1] - home[1]) < 0.05
        l1, l2 = st.columns([4, 2])
        l1.caption(f"Position the plug uses for sunrise and sunset: {loc[0]:.2f}, {loc[1]:.2f}"
                   + ("" if at_home or home is None else "  ⚠️ not your home position"
                      + (", so the sun-based rows are off by some minutes" if uses_sun else ""))
                   + (" (add your home position to config.yaml to check it)" if home is None and uses_sun else ""))
        if home is not None and not at_home:
            if l2.button(f"📍 Set to home ({home[0]:.2f}, {home[1]:.2f})", key=f"sh_loc_{mac}"):
                if sp.set_location(mac, *home):
                    _load_schedule(mac, force=True)
                    st.rerun()
                st.error("The plug did not accept the position.")


def _money(v) -> str:
    return "–" if v is None else f"{config.currency()} {v:.2f}"


def _render_energy(mac: str, s: dict):
    sm = pe.summary(mac)
    if sm["last_sample"] is None:
        st.caption("No energy readings yet. Start the logger in a second terminal: `tasmota-logger --every 300`")
        return
    if not sm["has_tariff"]:
        st.info(f"No electricity price set, so only kWh are shown. Enter it at the top of the page, under ⚡ Electricity price.")
    c1, c2, c3, c4 = st.columns(4)
    priced = sm["has_tariff"]
    c1.metric("Today", _money(sm["today_cost"] if priced else None), f"{sm['today_kwh']:.2f} kWh", delta_color="off", delta_arrow="off")
    c2.metric("This month", _money(sm["month_cost"] if priced else None), f"{sm['month_kwh']:.1f} kWh", delta_color="off", delta_arrow="off")
    # A plug on a schedule can be estimated at once: scheduled hours × its draw while on.
    est = None
    if s.get("online"):
        sched = _load_schedule(mac)
        # the draw it has NOW (a dimmer change shows at once); while off, the last draw seen while on
        watts = s.get("watts") if (s.get("on") and s.get("watts")) else sm["last_on_watts"]
        if sched and sched["enabled"]:
            est = pe.schedule_estimate(sched["rows"], watts, bool(s.get("on")), sm["month_kwh"], sm["month_cost"],
                                       s.get("sunrise", ""), s.get("sunset", ""))
    proj = est["projection"] if est else sm["projection"]
    c3.metric("Month projection", _money(proj["cost"]) if proj and priced else "–",
              (f"{proj['kwh']:.1f} kWh · " + ("from the schedule" if est else "from the measured rate")) if proj
              else "no schedule — after 24 h of data", delta_color="off", delta_arrow="off")
    c4.metric("Average while on (7 d)", f"{sm['avg_on_watts']:.0f} W" if sm["avg_on_watts"] else "–",
              f"on {sm['on_share_7d'] * 100:.0f} % of the logged time (7 days)" if sm["on_share_7d"] is not None else None,
              delta_color="off", delta_arrow="off")

    if est:
        st.caption(f"**By its schedule:** on {est['hours_per_day']:.1f} h per day × {watts:.0f} W = "
                   f"{est['day_kwh']:.2f} kWh = {_money(est['day_cost'])} per day · "
                   f"{_money(est['month30_cost'])} per 30 days. The month projection is what is booked so far "
                   "plus the scheduled rest of this month.")
    days = pe.daily(mac, days=30)
    if any(d["kwh"] for d in days):
        unit = st.radio("Chart", ([config.currency()] if priced else []) + ["kWh"], horizontal=True, key=f"sh_unit_{mac}", label_visibility="collapsed")
        df = pd.DataFrame({"day": [d["day"] for d in days],
                           unit: [(d["cost"] or 0.0) if unit != "kWh" else d["kwh"] for d in days]}).set_index("day")
        st.bar_chart(df, height=220)
    age = sm["last_sample"].strftime("%Y-%m-%d %H:%M")
    price = f"{config.currency()} {sm['price']:.4f} per kWh" if sm["price"] is not None else "not set"
    st.caption(f"Booked from the plug's own kWh counter · price today: {price}, without fixed fees · last reading {age}")
    if sm["stale"]:
        st.warning(f"No reading for more than {pe.STALE_MIN} minutes: the logger is not running, or the plug "
                   "is offline. Nothing is lost while the plug has power: the next reading books the gap.")


def _render_settings(mac: str, p: dict, s: dict):
    online = s.get("online", False)
    with st.form(f"sh_set_{mac}"):
        c1, c2 = st.columns(2)
        name = c1.text_input("Name", value=p.get("name", ""))
        note = c2.text_input("Note", value=p.get("note", ""), placeholder="what is plugged in")
        states = list(sp.POWER_ON_STATES)
        cur = s.get("power_on_state")
        pos = c1.selectbox("After a power cut", states, index=states.index(cur) if cur in states else len(states) - 1,
                           format_func=lambda k: sp.POWER_ON_STATES[k], disabled=not online)
        ai = c2.toggle("AI may switch this plug", value=bool(p.get("ai_control")),
                       help="Off: only you (this page) and the plug's own schedule switch it. "
                            "On: AI assistants connected through the MCP server may switch it too.")
        if st.form_submit_button("Save settings"):
            if name.strip() and name.strip() != p.get("name"):
                sp.rename(mac, name)
            sp.set_fields(mac, note=note.strip(), ai_control=bool(ai))
            if online and pos != cur and not sp.set_power_on_state(mac, pos):
                st.error("The plug did not accept the power-cut setting.")
            else:
                st.rerun()

    c1, c2 = st.columns([4, 1])
    with c1.popover("Technical details", help="Private to your network. Keep them out of screenshots you share."):
        st.caption(f"MAC `{mac}` · address `{p.get('ip')}`"
               + (f" · Tasmota {s.get('version')} · WiFi {s.get('wifi_percent')} %" if online else "")
               + (f" · [plug's own page](http://{p.get('ip')})" if p.get("ip") else ""))
    if c2.button("Forget plug", key=f"sh_del_{mac}",
                 help="Removes it from this page only. The plug and its schedule stay as they are."):
        sp.remove(mac)
        st.session_state.pop(_sched_key(mac), None)
        st.rerun()


LIVE_REFRESH_S = 15


@st.fragment(run_every=LIVE_REFRESH_S)
def _render_live(mac: str):
    """Header + energy of one plug. Re-reads the plug every LIVE_REFRESH_S seconds by
    itself, so watts, state and the estimate follow without a page refresh."""
    p = sp.plugs().get(mac)
    if not p:
        return
    s = sp.status(mac)
    online = s.get("online", False)
    c1, c2, c3, c4 = st.columns([3, 2, 2, 2])
    badge = "🔴 offline" if not online else ("🟢 ON" if s["on"] else "⚪ OFF")
    c1.markdown(f"### {p.get('name', mac)}\n{badge}"
                + ("  ·  🤖 AI may switch" if p.get("ai_control") else "")
                + (f"  \n:gray[{p['note']}]" if p.get("note") else ""))
    if online and s.get("has_energy"):
        c2.metric("Power", f"{s.get('watts') or 0} W")
        c3.metric("Today", f"{s.get('kwh_today') or 0:.2f} kWh")
    elif not online:
        c2.caption(s.get("reason", ""))
    if online:
        label = "Turn OFF" if s["on"] else "Turn ON"
        if c4.button(label, key=f"sh_sw_{mac}", type="secondary" if s["on"] else "primary",
                     width="stretch"):
            res = sp.switch(mac, not s["on"])
            if not res["ok"]:
                st.error(f"Switching failed: {res['error']}")
            else:
                st.rerun()
    with st.expander("💰 Energy & cost"):
        _render_energy(mac, s)


def _render_plug(mac: str, p: dict, s: dict):
    online = s.get("online", False)
    with st.container(border=True):
        _render_live(mac)
        with st.expander("🗓 Schedule"):
            _render_schedule(mac, online)
        with st.expander("⚙️ Settings"):
            _render_settings(mac, p, s)


def render():
    st.set_page_config(page_title="Tasmota plugs", page_icon="🔌", layout="wide")
    st.title("🔌 Tasmota plugs")
    st.caption("Schedules are stored **on the plug** and run without this program. AI assistants can only switch "
               f"plugs marked 🤖. Readings refresh every {LIVE_REFRESH_S} s.")
    registry = sp.plugs()
    if not registry and not wizard.is_open():
        st.session_state["wizard"] = "start"
    if wizard.is_open():
        wizard.render()
        return
    _render_top()
    statuses = sp.status_all()
    if len(registry) > 1:
        tot = pe.summary(None)
        if tot["last_sample"] is not None:
            def both(period):
                paid = f"{_money(tot[period + '_cost'])} " if tot["has_tariff"] else ""
                return f"{paid}({tot[period + '_kwh']:.2f} kWh)"
            st.caption(f"**All plugs:** today {both('today')} · this month {both('month')}")
    for mac, p in sorted(registry.items(), key=lambda kv: kv[1].get("name", "").lower()):
        _render_plug(mac, p, statuses.get(mac, {"online": False, "reason": "no status"}))


render()
