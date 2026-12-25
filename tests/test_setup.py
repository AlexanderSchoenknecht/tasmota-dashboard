import pytest

from tasmota_dashboard import setup_plug
from tasmota_dashboard.demo import FakePlug


def test_wifi_details_go_to_the_plug_and_nowhere_else(plug, own_data_folder, capsys):
    r = setup_plug.send_wifi("Home Net", "correct horse", ("Shed", "battery staple"), at=plug.ip)
    assert r["ok"]
    assert plug.commands[-5] == "Backlog SSId1 Home Net; Password1 correct horse; SSId2 Shed; Password2 battery staple"
    stored = "".join(p.read_text(errors="ignore") for p in own_data_folder.iterdir())
    assert "correct horse" not in stored + capsys.readouterr().out


@pytest.mark.parametrize("ssid,password", [
    ("", "long enough"), ("x" * 33, "long enough"), ("Home", "short"), ("Home", "with;semicolon"),
    ("Ho;me", "long enough"), ("Home", " space first"), ("Home", "")])
def test_details_that_would_be_misread_are_not_sent(plug, ssid, password):
    before = len(plug.commands)
    assert not setup_plug.send_wifi(ssid, password, at=plug.ip)["ok"]
    assert len(plug.commands) == before


def test_no_plug_at_the_address():
    p = FakePlug("x", "02:00:00:00:00:DD")
    p.stop()
    assert "own WiFi" in setup_plug.send_wifi("Home", "long enough", at=p.ip)["error"]
