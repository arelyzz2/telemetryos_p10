import sqlite3

from fastapi.testclient import TestClient

from backend import config
from tests.conftest import metric


def post(client, cpu, host="ubuntu-vm", **extra):
    r = client.post("/api/metrics", json=metric(cpu, host, **extra))
    assert r.status_code == 201, r.text
    return r.json()


# ------------------------------------------------------------------ endpoints
def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and body["database"]["ok"] is True
    assert body["agents"] == []


def test_post_and_latest(client):
    post(client, 12.5)
    latest = client.get("/api/metrics/latest").json()
    assert latest["status"] == "ok"
    assert latest["data"]["cpu_percent"] == 12.5 and latest["data"]["hostname"] == "ubuntu-vm"


def test_latest_without_data_is_null_not_error(client):
    r = client.get("/api/metrics/latest")
    assert r.status_code == 200 and r.json()["data"] is None


def test_current_metrics_before_and_after_agent(client):
    assert client.get("/api/metrics").json()["data"] is None
    post(client, 20.0, os="Ubuntu 24.04", processes=[{"pid": 1, "name": "systemd", "ram_mb": 9.5}])
    body = client.get("/api/metrics").json()
    assert body["data"]["os"] == "Ubuntu 24.04"
    assert body["data"]["processes"][0]["name"] == "systemd"
    assert body["agent"]["connected"] is True and body["agent"]["hostname"] == "ubuntu-vm"


def test_history_is_chronological_and_limited(client):
    for cpu in (1, 2, 3, 4, 5):
        post(client, cpu)
    rows = client.get("/api/metrics/history?limit=3").json()["data"]
    assert [r["cpu_percent"] for r in rows] == [3, 4, 5]


def test_history_filter_by_host_and_since(client):
    post(client, 10, host="a")
    post(client, 20, host="b")
    assert len(client.get("/api/metrics/history?hostname=a").json()["data"]) == 1
    assert client.get("/api/metrics/history?since=2999-01-01T00:00:00Z").json()["data"] == []
    assert client.get("/api/metrics/history?since=basura").status_code == 422


def test_validation_errors_are_json_422(client):
    for bad in ({"cpu_percent": 150}, {"cpu_percent": -1}, {"network_rx_bytes": -5}, {"hostname": "   "}):
        body = metric(10)
        body.update(bad)
        r = client.post("/api/metrics", json=body)
        assert r.status_code == 422, bad
        assert r.json()["status"] == "error"
    r = client.post("/api/metrics", json={"cpu_percent": 10})      # faltan campos obligatorios
    assert r.status_code == 422 and r.json()["errors"]
    assert client.get("/api/metrics/history").json()["data"] == []   # nada se guardó


def test_unknown_api_route_is_json_404(client):
    r = client.get("/api/nada")
    assert r.status_code == 404 and r.json()["status"] == "error"


def test_naive_timestamp_is_assumed_utc(client):
    post(client, 10, timestamp="2026-01-01T10:00:00")
    ts = client.get("/api/metrics/latest").json()["data"]["timestamp"]
    assert ts.startswith("2026-01-01T10:00:00") and ts.endswith("+00:00")


def test_api_key_when_configured(client, monkeypatch):
    monkeypatch.setattr(config, "API_KEY", "secreto")
    assert client.post("/api/metrics", json=metric(10)).status_code == 401
    assert client.post("/api/metrics", json=metric(10), headers={"X-API-Key": "mala"}).status_code == 401
    assert client.post("/api/metrics", json=metric(10), headers={"X-API-Key": "secreto"}).status_code == 201
    assert client.get("/api/health").status_code == 200       # la lectura sigue abierta


# ------------------------------------------------------------------ alertas
def test_alert_after_three_consecutive_and_counter_reset(client):
    """Ejemplo exacto del enunciado: 90, 88, 91 -> alerta; 70 reinicia."""
    assert post(client, 90)["alerts_created"] == []
    assert post(client, 88)["alerts_created"] == []
    third = post(client, 91)
    assert len(third["alerts_created"]) == 1 and third["alerts_created"][0]["type"] == "CPU_HIGH"
    assert third["cpu_consecutive_count"] == 3
    post(client, 70)
    assert client.post("/api/metrics", json=metric(10)).json()["cpu_consecutive_count"] == 0

    alerts = client.get("/api/alerts").json()["data"]
    assert len(alerts) == 1
    assert alerts[0]["severity"] == "critical" and alerts[0]["resolved"] is True   # se resolvió al bajar


def test_no_alert_with_two_then_reset_then_two(client):
    for cpu in (90, 95, 50, 90, 95):
        assert post(client, cpu)["alerts_created"] == []
    assert client.get("/api/alerts").json()["data"] == []


def test_exactly_85_does_not_count(client):
    for _ in range(5):
        assert post(client, 85.0)["alerts_created"] == []


def test_no_duplicate_alerts_while_condition_persists(client):
    created = sum(len(post(client, 99)["alerts_created"]) for _ in range(10))
    assert created == 1
    alerts = client.get("/api/alerts").json()["data"]
    assert len(alerts) == 1 and alerts[0]["resolved"] is False


def test_new_alert_after_recovery(client):
    for cpu in (90, 90, 90, 10, 90, 90, 90):
        post(client, cpu)
    alerts = client.get("/api/alerts").json()["data"]
    assert len(alerts) == 2
    assert [a["resolved"] for a in alerts] == [False, True]      # más reciente primero


def test_alerts_are_per_host(client):
    for _ in range(2):
        post(client, 95, host="a")
        post(client, 95, host="b")
    assert client.get("/api/alerts").json()["data"] == []        # 2 + 2 no son 3 seguidas de nadie
    assert len(post(client, 95, host="a")["alerts_created"]) == 1
    assert client.get("/api/alerts?hostname=b").json()["data"] == []


def test_alert_filters_and_manual_resolve(client):
    for _ in range(3):
        post(client, 99)
    alert_id = client.get("/api/alerts?resolved=false").json()["data"][0]["id"]
    assert client.post(f"/api/alerts/{alert_id}/resolve").json()["data"]["resolved"] is True
    assert client.get("/api/alerts?resolved=false").json()["data"] == []
    assert client.post("/api/alerts/9999/resolve").status_code == 404


def test_memory_and_disk_rules_are_on_by_default_and_configurable(client, db_path):
    for _ in range(5):
        post(client, 10, **{"memory_percent": 99.0, "disk_percent": 99.0})
    assert {a["type"] for a in client.get("/api/alerts").json()["data"]} == {"MEMORY_HIGH", "DISK_HIGH"}

    from backend.alerts import AlertEngine
    rules = [dict(r, threshold=90.0) for r in config.ALERT_RULES if r["type"] == "MEMORY_HIGH"]
    eng = AlertEngine(rules)
    m = dict(metric(10, host="otro-equipo"), memory_percent=95.0, timestamp="2026-01-01T00:00:00+00:00")
    assert eng.evaluate(m) == [] and eng.evaluate(m) == []
    assert eng.evaluate(m)[0]["type"] == "MEMORY_HIGH"


# ------------------------------------------------------------------ persistencia
def test_data_survives_backend_restart(db_path):
    from backend.main import app
    with TestClient(app) as c1:
        for cpu in (90, 91, 92):
            c1.post("/api/metrics", json=metric(cpu, os="Ubuntu"))
    with TestClient(app) as c2:                       # "reinicio": nuevo arranque, misma base
        assert len(c2.get("/api/metrics/history").json()["data"]) == 3
        assert len(c2.get("/api/alerts").json()["data"]) == 1
        assert c2.get("/api/metrics").json()["data"]["os"] == "Ubuntu"
        # y no se duplica la alerta si la racha continúa tras el reinicio
        assert c2.post("/api/metrics", json=metric(95)).json()["alerts_created"] == []
    assert sqlite3.connect(db_path).execute("SELECT COUNT(*) FROM metrics").fetchone()[0] == 4


def test_streak_is_recovered_after_restart(db_path):
    from backend.main import app
    with TestClient(app) as c1:
        for cpu in (90, 91):
            c1.post("/api/metrics", json=metric(cpu))
    with TestClient(app) as c2:                       # reinicio a mitad de racha (2 de 3)
        assert len(c2.post("/api/metrics", json=metric(92)).json()["alerts_created"]) == 1


def test_sqlite_schema_matches_spec(client, db_path):
    conn = sqlite3.connect(db_path)
    cols = lambda t: [r[1] for r in conn.execute(f"PRAGMA table_info({t})")]
    for c in ("id", "timestamp", "hostname", "cpu_percent", "memory_percent", "disk_percent",
              "network_rx_bytes", "network_tx_bytes"):
        assert c in cols("metrics")
    for c in ("id", "timestamp", "type", "message", "severity", "resolved"):
        assert c in cols("alerts")
