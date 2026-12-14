"""Configuración del backend (todo se puede cambiar con variables de entorno).

    TELEMETRY_HOST         interfaz donde escucha el servidor   (def. 127.0.0.1)
    TELEMETRY_PORT         puerto TCP                            (def. 8000)
    TELEMETRY_DB           ruta del archivo SQLite               (def. backend/data/telemetry.db)
    TELEMETRY_API_KEY      si se define, POST /api/metrics exige la cabecera X-API-Key
    AGENT_TIMEOUT_S        segundos sin datos para dar al agente por desconectado (def. 20)
    ALERT_CPU_THRESHOLD    umbral de CPU en %                    (def. 85)
    ALERT_CPU_CONSECUTIVE  mediciones consecutivas necesarias    (def. 3)
    ALERT_MEM_THRESHOLD    umbral de RAM en %   (0 = regla desactivada)
    ALERT_DISK_THRESHOLD   umbral de disco en % (0 = regla desactivada)
    ALERT_MEM_CONSECUTIVE / ALERT_DISK_CONSECUTIVE   mediciones consecutivas (def. 3)
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BASE_DIR.parent
FRONTEND_DIR = PROJECT_DIR / "frontend"


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


HOST = os.environ.get("TELEMETRY_HOST", "127.0.0.1")
PORT = _int("TELEMETRY_PORT", 8000)
DB_PATH = Path(os.environ.get("TELEMETRY_DB", BASE_DIR / "data" / "telemetry.db"))
API_KEY = os.environ.get("TELEMETRY_API_KEY") or None
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
AGENT_TIMEOUT_S = _float("AGENT_TIMEOUT_S", 20.0)
REQ_WINDOW_S = 5.0          # ventana para calcular peticiones/segundo

# Reglas de alerta: (tipo, campo de la medición, umbral %, mediciones consecutivas, etiqueta)
# La regla de CPU es la condición principal del proyecto (> 85 % durante 3 mediciones).
# Las de memoria y disco ya están soportadas por el motor, pero vienen activadas.
ALERT_RULES = [
    {"type": "CPU_HIGH", "field": "cpu_percent", "label": "CPU",
     "threshold": _float("ALERT_CPU_THRESHOLD", 85.0),
     "consecutive": _int("ALERT_CPU_CONSECUTIVE", 3), "severity": "critical"},
    {"type": "MEMORY_HIGH", "field": "memory_percent", "label": "Memoria RAM",
     "threshold": _float("ALERT_MEM_THRESHOLD", 85.0),
     "consecutive": _int("ALERT_MEM_CONSECUTIVE", 3), "severity": "warning"},
    {"type": "DISK_HIGH", "field": "disk_percent", "label": "Disco",
     "threshold": _float("ALERT_DISK_THRESHOLD", 90.0),
     "consecutive": _int("ALERT_DISK_CONSECUTIVE", 3), "severity": "warning"},
]
