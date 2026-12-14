"""Telegram Bot API notifications for newly created critical alerts."""
import json
import logging
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from backend import config

logger = logging.getLogger(__name__)


def send_telegram_message(text: str) -> bool:
    """Send a message using configured credentials; return False when unavailable."""
    token = config.TELEGRAM_BOT_TOKEN
    chat_id = config.TELEGRAM_CHAT_ID
    if not token or not chat_id:
        return False

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    body = json.dumps({"chat_id": chat_id, "text": text}).encode("utf-8")
    request = Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urlopen(request, timeout=5) as response:
            result = json.loads(response.read().decode("utf-8"))
        if not result.get("ok"):
            logger.warning("Telegram rechazó el mensaje: %s", result.get("description", "sin detalle"))
            return False
        return True
    except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
        # Do not include exception details: HTTP errors can contain the tokenized URL.
        logger.warning("No se pudo enviar la notificación de Telegram (%s)", type(exc).__name__)
        return False


def notify_critical_alert(alert: dict) -> bool:
    """Format and send a newly-created critical alert."""
    message = (
        "🚨 TelemetryOS: alerta crítica\n"
        f"Equipo: {alert['hostname']}\n"
        f"Tipo: {alert['type']}\n"
        f"Detalle: {alert['message']}"
    )
    return send_telegram_message(message)
