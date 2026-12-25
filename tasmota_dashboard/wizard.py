"""The guided setup in the dashboard: from a plug in its box to a named plug in the list."""
from __future__ import annotations

from datetime import date

import streamlit as st

from tasmota_dashboard import config, energy, setup_plug
from tasmota_dashboard import plugs as sp

STEPS = {"start": 1, "join": 1, "wifi": 2, "back": 3, "find": 4, "price": 5, "done": 5}


def is_open() -> bool:
    return "wizard" in st.session_state


def go(step: str) -> None:
    st.session_state["wizard"] = step
    st.rerun()


def close() -> None:
    for key in ("wizard", "wizard_found"):
        st.session_state.pop(key, None)
    st.rerun()


def scan() -> None:
    with st.spinner("Looking for plugs on your network, up to about 20 seconds…"):
        st.session_state["wizard_found"] = sp.discover()


def _on_this_computer() -> bool:
    """False when the page is open on another device: then the WiFi password would
    cross the network unencrypted, and joining the plug's WiFi there would not help."""
    return st.context.ip_address is None


def _start() -> None:
    st.markdown("**Is the plug already on your WiFi?**")
    st.caption("The plug must run Tasmota. You don't need the vendor's app or an account.")
    c1, c2 = st.columns(2)
    if c1.button("No, it's new", type="primary", width="stretch"):
        go("join")
    if c2.button("Yes, find it", width="stretch"):
        scan()
        go("find")


def _join() -> None:
    if not _on_this_computer():
        st.warning("Please do this step on the computer that runs the dashboard. It has to join the plug's WiFi, "
                   "and your WiFi password stays on that computer.")
        return
    st.markdown("**Join the plug's own WiFi**\n\n"
                "1. Plug it in and wait about half a minute.\n"
                "2. Open the WiFi list of this computer.\n"
                "3. Choose the new network. Its name often starts with `tasmota` or `Smartplug`.")
    st.caption("You lose the internet for a moment. This page keeps working. If the plug's WiFi can't be joined, "
               "check that no phone is connected to it: some plugs accept only one device.")
    if st.button("I've joined it, check", type="primary"):
        with st.spinner("Talking to the plug…"):
            plug = sp.probe(setup_plug.address())
        if plug:
            go("wifi")
        st.error("No plug answers yet. Check that this computer is on the plug's WiFi, then try again.")


def _wifi() -> None:
    st.markdown("**Which WiFi should the plug use?**")
    st.caption("🔒 The name and password go straight to the plug. They are not saved or logged on this computer.")
    with st.form("wizard_wifi", clear_on_submit=True):
        ssid = st.text_input("Name of your WiFi (2.4 GHz)", autocomplete="off")
        password = st.text_input("WiFi password", type="password", autocomplete="off")
        with st.expander("Add a second WiFi (optional)"):
            ssid2 = st.text_input("Name of the second WiFi", autocomplete="off")
            password2 = st.text_input("Its password", type="password", autocomplete="off")
        sent = st.form_submit_button("Send to the plug", type="primary")
    if sent:
        second = (ssid2, password2) if ssid2 or password2 else None
        result = setup_plug.send_wifi(ssid, password, second)
        if result["ok"]:
            go("back")
        st.error(result["error"])


def _back() -> None:
    st.markdown("**Go back to your normal WiFi**\n\n"
                "1. Reconnect this computer to your own network.\n"
                "2. Wait about a minute until the plug has restarted.")
    st.caption("If the plug opens its own WiFi again, the name or password was wrong. Go back one step then.")
    c1, c2 = st.columns(2)
    if c1.button("Find the plug", type="primary", width="stretch"):
        scan()
        go("find")
    if c2.button("Enter the WiFi again", width="stretch"):
        go("join")


def _find() -> None:
    found = st.session_state.get("wizard_found") or []
    known = sp.plugs()
    new = [f for f in found if f["mac"] not in known]
    if not new:
        st.markdown("**No new plug found**" if not found else "**All plugs that answered are already in your list**")
        st.caption("A new plug can take a minute to appear, and one with weak WiFi may need a second try.")
    for n, f in enumerate(new, 1):
        with st.form(f"wizard_add_{f['mac']}"):
            st.markdown(f"**New plug{f' {n} of {len(new)}' if len(new) > 1 else ''}** · "
                        f"{'ON' if f['on'] else 'OFF'}"
                        + (f" · {f['watts']} W" if f["has_energy"] else ""))
            name = st.text_input("Name", placeholder="e.g. desk lamp", max_chars=32)
            note = st.text_input("Note (optional)", placeholder="what is plugged in")
            ai = st.toggle("AI may switch this plug", value=False,
                           help="Leave it off if you are not sure. You can change it later in the settings.")
            if st.form_submit_button("Add this plug", type="primary"):
                if not sp.clean_name(name):
                    st.error("Please give it a name.")
                elif sp.find(name) or any(p["name"].lower() == sp.clean_name(name).lower() for p in known.values()):
                    st.error("Another plug already has this name.")
                else:
                    sp.add(f, name)
                    sp.rename(f["mac"], name)
                    sp.set_fields(f["mac"], note=note.strip(), ai_control=bool(ai))
                    if len(new) == 1:
                        go("done" if energy.tariffs() else "price")
                    st.rerun()
    c1, c2 = st.columns(2)
    if c1.button("🔍 Scan again", width="stretch"):
        scan()
        st.rerun()
    if known and c2.button("Finish", width="stretch"):
        if new or energy.tariffs():
            close()
        go("price")


def _price() -> None:
    st.markdown("**What does your electricity cost?** (optional)")
    st.caption("One price for all plugs. Take the full price per kWh from your bill, with grid fees and taxes but "
               "without fixed monthly fees. You can change it later under ⚡ Electricity price.")
    with st.form("wizard_price"):
        c1, c2 = st.columns(2)
        currency = c1.text_input("Currency", value=config.currency(), max_chars=5)
        price = c2.number_input("Price per kWh", min_value=0.0, max_value=1000.0, value=0.30, step=0.01, format="%.4f")
        if st.form_submit_button("Save", type="primary"):
            try:
                config.save_prices(currency.strip().upper(), [(date(date.today().year, 1, 1), float(price))])
            except ValueError as e:
                st.error(str(e))
            else:
                go("done")
    if st.button("Skip"):
        go("done")


def _done() -> None:
    st.success("Your plug is ready.")
    st.markdown("To collect energy and costs, keep the logger running in a second terminal:")
    st.code("tasmota-logger --every 300", language="bash")
    if st.button("Go to my plugs", type="primary"):
        close()


def render() -> None:
    step = st.session_state["wizard"]
    with st.container(border=True):
        c1, c2 = st.columns([5, 1])
        c1.subheader("➕ Add a plug")
        if c2.button("✕ Close", width="stretch"):
            close()
        st.progress(STEPS[step] / 5, text=f"Step {STEPS[step]} of 5")
        {"start": _start, "join": _join, "wifi": _wifi, "back": _back, "find": _find,
         "price": _price, "done": _done}[step]()
