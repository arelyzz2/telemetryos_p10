import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import agent.agent as agent_mod
from agent.collector import Collector


def test_collector_returns_real_complete_metrics():
    data = Collector("equipo-test").collect()
    for key in ("timestamp", "hostname", "cpu_percent", "memory_percent", "disk_percent",
                "network_rx_bytes", "network_tx_bytes", "os", "uptime_s", "processes", "sockets", "cgroup"):
        assert key in data
    assert data["hostname"] == "equipo-test"
    assert 0 <= data["cpu_percent"] <= 100 and 0 < data["memory_percent"] <= 100
    assert data["network_rx_bytes"] >= 0 and isinstance(data["processes"], list)


def test_server_url_is_configurable(monkeypatch):
    monkeypatch.setenv("TELEMETRY_SERVER", "10.0.0.7:9000")
    assert agent_mod.parse_args([]).server == "http://10.0.0.7:9000"
    assert agent_mod.parse_args(["--server", "http://192.168.1.5:8000/api/metrics/"]).server == "http://192.168.1.5:8000"
    assert agent_mod.parse_args(["--interval", "2"]).interval == 2


class _Handler(BaseHTTPRequestHandler):
    received = []

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        _Handler.received.append(json.loads(body))
        self.send_response(201)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"status":"ok","alerts_created":[]}')

    def log_message(self, *a):
        pass


def test_sender_buffers_when_offline_and_flushes_on_reconnect():
    srv = HTTPServer(("127.0.0.1", 0), _Handler)
    port = srv.server_address[1]
    srv.server_close()                                   # puerto cerrado = backend apagado
    sender = agent_mod.Sender(f"http://127.0.0.1:{port}", 1, None)
    assert sender.send({"n": 1}) is False and sender.send({"n": 2}) is False
    assert len(sender.pending) == 2 and sender.connected is False

    _Handler.received.clear()
    srv = HTTPServer(("127.0.0.1", port), _Handler)       # el backend "vuelve"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        assert sender.send({"n": 3}) is True
    finally:
        srv.shutdown()
    assert [m["n"] for m in _Handler.received] == [1, 2, 3]   # en orden y sin perder ninguna
    assert not sender.pending and sender.connected is True
