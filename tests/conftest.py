import pytest

from tasmota_dashboard import plugs as sp
from tasmota_dashboard.demo import FakePlug


@pytest.fixture(autouse=True)
def own_data_folder(tmp_path, monkeypatch):
    """No test ever touches your real plug list."""
    monkeypatch.setenv("TASMOTA_DASHBOARD_HOME", str(tmp_path / "data"))
    return tmp_path / "data"


@pytest.fixture
def plug():
    p = FakePlug("desk lamp", "02:00:00:00:00:AA", watts=10)
    sp.add(sp.probe(p.ip), "Desk lamp")
    yield p
    p.stop()


@pytest.fixture
def write_config(own_data_folder):
    def write(text):
        own_data_folder.mkdir(parents=True, exist_ok=True)
        (own_data_folder / "config.yaml").write_text(text, encoding="utf-8")
    return write
