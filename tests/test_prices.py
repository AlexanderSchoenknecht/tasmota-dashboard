from datetime import date

import pytest

from tasmota_dashboard import config, energy

A, B = date(2026, 1, 1), date(2027, 1, 1)


def test_prices_are_saved_sorted_and_used():
    config.save_prices("CHF", [(B, 0.2237), (A, 0.248)])
    assert energy.tariffs() == [(A, 0.248), (B, 0.2237)] and config.currency() == "CHF"
    config.save_prices("CHF", [])
    assert energy.tariffs() == []


@pytest.mark.parametrize("old", [
    "# my file\ncurrency: EUR\nhome: {latitude: 1.5, longitude: 2.5}  # here\ntariffs:\n  - {from: 2025-01-01, price_per_kwh: 0.1}\n\n"
    "  # note\n  - from: 2026-01-01\n    price_per_kwh: 0.2\n# secret below\nplug_password: abc\n",
    "tariffs:\n- from: 2025-01-01\n  price_per_kwh: 0.1\nplug_password: abc\nhome:\n  latitude: 1.5\n  longitude: 2.5\n",
    "plug_password: abc\nhome: {latitude: 1.5, longitude: 2.5}\ntariffs: [{from: 2025-01-01, price_per_kwh: 0.1}]"])
def test_other_settings_survive(write_config, old):
    write_config(old)
    config.save_prices("USD", [(A, 0.3)])
    now = config.load()
    assert now["plug_password"] == "abc" and config.home_position() == (1.5, 2.5)
    assert energy.tariffs() == [(A, 0.3)] and now["currency"] == "USD"
    assert ("# secret below" in config.config_file().read_text()) == ("# secret below" in old)


@pytest.mark.parametrize("currency,prices", [("E R", []), ("", []), ("EUR", [(A, -1.0)]), ("EUR", [(A, 0.1), (A, 0.2)])])
def test_bad_input_leaves_the_file_alone(write_config, currency, prices):
    write_config("currency: EUR\n")
    with pytest.raises(ValueError):
        config.save_prices(currency, prices)
    assert config.config_file().read_text() == "currency: EUR\n"
