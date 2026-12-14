import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from backend import config  # noqa: E402


@pytest.fixture()
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "test.db"
    monkeypatch.setattr(config, "DB_PATH", path)
    return path


@pytest.fixture()
def client(db_path):
    from backend.main import app
    with TestClient(app) as c:      # ejecuta el arranque (init_db + motor de alertas)
        yield c


def metric(cpu=10.0, host="ubuntu-vm", **extra):
    body = {"hostname": host, "cpu_percent": cpu, "memory_percent": 40.0, "disk_percent": 50.0,
            "network_rx_bytes": 1000, "network_tx_bytes": 500}
    body.update(extra)
    return body
