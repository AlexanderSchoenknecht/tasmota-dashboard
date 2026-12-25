from pathlib import Path

from streamlit.testing.v1 import AppTest

import tasmota_dashboard
from tasmota_dashboard import config, demo, wizard
from tasmota_dashboard import plugs as sp

APP = str(Path(tasmota_dashboard.__file__).with_name("app.py"))


def press(app, label):
    next(b for b in app.button if b.label == label).click().run()
    assert not app.exception, app.exception
    return app


def test_from_a_new_plug_to_a_named_one(monkeypatch):
    monkeypatch.setattr(wizard, "_on_this_computer", lambda: True)
    fakes = demo.setup()
    new = fakes[-1]
    try:
        app = press(AppTest.from_file(APP, default_timeout=40).run(), "➕ Add a plug")
        press(press(app, "No, it's new"), "I've joined it, check")
        app.text_input[0].input("Home Net")
        app.text_input[1].input("short")
        press(app, "Send to the plug")
        assert "8 to 63" in app.error[0].value
        app.text_input[0].input("Home Net")
        app.text_input[1].input("correct horse")
        press(app, "Send to the plug")
        assert any("Password1 correct horse" in c for c in new.commands)
        assert "correct horse" not in "".join(str(getattr(w, "value", "")) for w in app.text_input)
        assert not any(b"correct horse" in p.read_bytes() for p in config.home().iterdir())
        press(app, "Find the plug")
        press(app, "Add this plug")
        assert "name" in app.error[0].value
        app.text_input[0].input("desk LAMP")
        press(app, "Add this plug")
        assert "already" in app.error[0].value
        app.text_input[0].input("Reading lamp")
        press(app, "Add this plug")
        added = sp.plugs()[new.mac]
        assert added["name"] == "Reading lamp" == new.name and added["ai_control"] is False
        press(app, "Go to my plugs")
        assert any("Reading lamp" in m.value for m in app.markdown)
    finally:
        for f in fakes:
            f.stop()


def test_first_start_opens_the_wizard_and_can_set_a_price():
    app = AppTest.from_file(APP, default_timeout=40).run()
    assert not app.exception and any("already on your WiFi" in m.value for m in app.markdown)
    app.session_state["wizard"] = "price"
    app.run()
    app.text_input[0].input("chf")
    press(app, "Save")
    assert config.currency() == "CHF" and config.load()["tariffs"][0]["price_per_kwh"] == 0.3


def test_no_wifi_password_from_another_device(monkeypatch):
    monkeypatch.setattr(wizard, "_on_this_computer", lambda: False)
    app = press(AppTest.from_file(APP, default_timeout=40).run(), "No, it's new")
    assert "on the computer that runs the dashboard" in app.warning[0].value
    assert not any("check" in b.label for b in app.button)
