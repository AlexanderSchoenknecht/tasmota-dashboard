"""Where the data lives, and the optional settings in config.yaml.

Everything is kept in one folder: $TASMOTA_DASHBOARD_HOME, or ~/.tasmota-dashboard.
The config file is read on every use, so an edit takes effect without a restart.
"""
from __future__ import annotations

import os
import re
from datetime import date
from pathlib import Path

import yaml
from filelock import FileLock


def home() -> Path:
    return Path(os.environ.get("TASMOTA_DASHBOARD_HOME") or Path.home() / ".tasmota-dashboard").expanduser()


def config_file() -> Path:
    return home() / "config.yaml"


def load() -> dict:
    """The settings, or {} when there is no file. A broken file raises: silently
    ignoring it would show wrong costs."""
    path = config_file()
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain settings like 'currency: EUR'")
    return data


def private_folder() -> Path:
    """The data folder, readable only by you: it may hold a plug password and addresses."""
    folder = home()
    if not folder.exists():
        folder.mkdir(parents=True, mode=0o700)
    return folder


def save_prices(currency_code: str, prices: list[tuple[date, float]]) -> None:
    """Write the currency and the price list into config.yaml. Every other setting and
    comment in the file stays as it is."""
    if not re.fullmatch(r"[A-Z]{1,5}", currency_code):
        raise ValueError("Please enter a currency such as EUR, CHF or USD.")
    if len({d for d, _ in prices}) != len(prices):
        raise ValueError("Two prices start on the same day.")
    if any(not 0 <= p < 100000 for _, p in prices):
        raise ValueError("A price can't be negative.")
    private_folder()
    with FileLock(str(config_file()) + ".lock", timeout=10):
        before = load()
        text = config_file().read_text(encoding="utf-8") if config_file().exists() else ""
        text = re.sub(r"(?m)^currency:.*\n?", "", text)
        text = re.sub(r"(?m)^tariffs:.*\n?(?:^(?:[ \t]+\S.*|-.*|[ \t]*)(?:\n|\Z))*", "", text)
        rows = "".join(f"  - {{from: {d.isoformat()}, price_per_kwh: {p!r}}}\n" for d, p in sorted(prices))
        text = f"currency: {currency_code}\n" + (f"tariffs:\n{rows}" if rows else "") + ("\n" + text.lstrip("\n") if text.strip() else "")
        after = yaml.safe_load(text)

        def others(settings: dict) -> dict:
            return {k: v for k, v in settings.items() if k not in ("currency", "tariffs")}
        if others(after) != others(before):
            raise ValueError(f"The layout of {config_file()} can't be changed safely. Please edit it by hand.")
        tmp = config_file().with_suffix(".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, config_file())


def currency() -> str:
    return str(load().get("currency") or "EUR")


def home_position() -> tuple[float, float] | None:
    pos = load().get("home") or {}
    try:
        return float(pos["latitude"]), float(pos["longitude"])
    except (KeyError, TypeError, ValueError):
        return None
