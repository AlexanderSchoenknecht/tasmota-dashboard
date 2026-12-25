"""Runs the real page without a browser."""
from pathlib import Path

from streamlit.testing.v1 import AppTest

import tasmota_dashboard
from tasmota_dashboard import demo
from tasmota_dashboard import plugs as sp

APP = str(Path(tasmota_dashboard.__file__).with_name("app.py"))


def button(app, label):
    return [b for b in app.button if b.label == label]


def test_empty_start():
    app = AppTest.from_file(APP, default_timeout=30).run()
    assert not app.exception and button(app, "No, it's new")


def test_demo_page_and_switching():
    fakes = demo.setup()
    try:
        app = AppTest.from_file(APP, default_timeout=30).run()
        assert not app.exception and not app.error
        assert len(button(app, "Turn OFF")) == 2 and len(button(app, "Turn ON")) == 2
        lamp = fakes[2]
        app.button(key=f"sh_sw_{lamp.mac}").click().run()
        assert not app.exception and lamp.on
    finally:
        for f in fakes:
            f.stop()


def test_page_without_tariff_and_with_an_offline_plug(plug):
    from tasmota_dashboard import energy
    energy.log_all()
    app = AppTest.from_file(APP, default_timeout=30).run()
    assert not app.exception
    plug.stop()
    app.run()
    assert not app.exception and any("offline" in m.value for m in app.markdown)
    assert sp.plugs()
