import json

from backend import config
from backend import telegram_notifications as telegram
from tests.conftest import metric


def test_send_message_posts_to_telegram_api(monkeypatch):
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setattr(config, "TELEGRAM_CHAT_ID", "test-chat")
    observed = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return b'{"ok":true,"result":{}}'

    def fake_urlopen(request, timeout):
        observed["url"] = request.full_url
        observed["body"] = json.loads(request.data.decode("utf-8"))
        observed["timeout"] = timeout
        return Response()

    monkeypatch.setattr(telegram, "urlopen", fake_urlopen)
    assert telegram.send_telegram_message("mensaje de prueba") is True
    assert observed == {
        "url": "https://api.telegram.org/bottest-token/sendMessage",
        "body": {"chat_id": "test-chat", "text": "mensaje de prueba"},
        "timeout": 5,
    }


def test_missing_credentials_skips_network(monkeypatch):
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setattr(config, "TELEGRAM_CHAT_ID", "")
    monkeypatch.setattr(telegram, "urlopen", lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError()))
    assert telegram.send_telegram_message("mensaje") is False


def test_telegram_failure_does_not_break_metrics_or_duplicate_notifications(client, monkeypatch):
    calls = []

    def fail(alert):
        calls.append(alert)
        raise RuntimeError("simulated Telegram outage")

    monkeypatch.setattr("backend.main.notify_critical_alert", fail)
    for cpu in (90, 91, 92, 95, 99):
        response = client.post("/api/metrics", json=metric(cpu))
        assert response.status_code == 201
    assert len(calls) == 1
    assert len(client.get("/api/alerts").json()["data"]) == 1


def test_non_critical_alerts_are_not_sent(client, monkeypatch):
    calls = []
    monkeypatch.setattr("backend.main.notify_critical_alert", lambda alert: calls.append(alert))
    for _ in range(3):
        client.post("/api/metrics", json=metric(10, memory_percent=99))
    assert calls == []
