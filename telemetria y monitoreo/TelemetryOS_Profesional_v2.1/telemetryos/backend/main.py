"""TelemetryOS - Backend FastAPI.

Recibe las mediciones que envía el agente (POST /api/metrics), las valida, las guarda en
SQLite, evalúa las alertas y sirve el dashboard web.

Formas de iniciarlo (todas equivalentes), desde la carpeta principal del proyecto:
    python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
    python -m backend.main
    python backend/main.py

Host y puerto se pueden cambiar con variables de entorno (TELEMETRY_HOST / TELEMETRY_PORT)
o con --host / --port. Ver backend/config.py.
"""
import sys
import hmac
import logging
import threading
import time
from collections import deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

# Permite ejecutar "python backend/main.py" además de "uvicorn backend.main:app"
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend import config, database
from backend.alerts import AlertEngine
from backend.models import MetricIn
from backend.telegram_notifications import notify_critical_alert

engine: AlertEngine = None  # se crea en el arranque (después de init_db)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global engine
    database.init_db()
    engine = AlertEngine()
    yield


app = FastAPI(title="TelemetryOS API", version="2.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"], allow_methods=["*"], allow_headers=["*"])


# --------------------------------------------------------------------------
# Peticiones por segundo que recibe el backend (medidas de verdad)
# --------------------------------------------------------------------------
_request_times: deque = deque()


@app.middleware("http")
async def count_api_requests(request: Request, call_next):
    if request.url.path.startswith("/api/"):
        now = time.monotonic()
        while _request_times and now - _request_times[0] > config.REQ_WINDOW_S:
            _request_times.popleft()
        _request_times.append(now)
    return await call_next(request)


def requests_per_second() -> float:
    now = time.monotonic()
    while _request_times and now - _request_times[0] > config.REQ_WINDOW_S:
        _request_times.popleft()
    return round(len(_request_times) / config.REQ_WINDOW_S, 2)


# --------------------------------------------------------------------------
# Errores con formato JSON uniforme: {"status": "error", "detail": ...}
# --------------------------------------------------------------------------
@app.exception_handler(StarletteHTTPException)
async def http_error(_req: Request, exc: StarletteHTTPException):
    return JSONResponse({"status": "error", "detail": exc.detail}, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_error(_req: Request, exc: RequestValidationError):
    errors = [{"campo": ".".join(str(p) for p in e["loc"] if p != "body"), "error": e["msg"]}
              for e in exc.errors()]
    return JSONResponse({"status": "error", "detail": "Datos inválidos", "errors": errors},
                        status_code=422)


@app.exception_handler(Exception)
async def unexpected_error(_req: Request, exc: Exception):
    logging.getLogger(__name__).error("Error interno", exc_info=exc)
    return JSONResponse({"status": "error", "detail": "Error interno"},
                        status_code=500)


def require_api_key(x_api_key: Optional[str] = Header(None)) -> None:
    if config.API_KEY and not hmac.compare_digest((x_api_key or "").encode(), config.API_KEY.encode()):
        raise HTTPException(status_code=401, detail="API key inválida o ausente (cabecera X-API-Key)")


# --------------------------------------------------------------------------
# Utilidades
# --------------------------------------------------------------------------
def _age_s(iso: str) -> float:
    last = datetime.fromisoformat(iso)
    return max(0.0, (datetime.now(timezone.utc) - last).total_seconds())


def agent_info(state: Dict[str, Any]) -> Dict[str, Any]:
    age = _age_s(state["last_seen"])
    return {"hostname": state["hostname"], "last_seen": state["last_seen"],
            "age_s": round(age, 1), "connected": age <= config.AGENT_TIMEOUT_S}


def ok(data: Any = None, **extra: Any) -> Dict[str, Any]:
    body = {"status": "ok", "data": data}
    body.update(extra)
    return body


# --------------------------------------------------------------------------
# Endpoints
# --------------------------------------------------------------------------
@app.get("/health", include_in_schema=False)
@app.get("/api/health")
def health():
    """Estado del backend, de la base de datos y de los agentes conocidos."""
    try:
        total = database.count_metrics()
        db_ok = True
    except Exception:
        total, db_ok = None, False
    agents = [agent_info(s) for s in database.get_agent_states()] if db_ok else []
    return {
        "status": "ok" if db_ok else "degraded",
        "time": datetime.now(timezone.utc).isoformat(),
        "database": {"ok": db_ok, "metrics_stored": total},
        "agent_timeout_s": config.AGENT_TIMEOUT_S,
        "agents": agents,
    }


_ingest_lock = threading.Lock()


@app.post("/api/metrics", status_code=201, dependencies=[Depends(require_api_key)])
def receive_metrics(payload: MetricIn):
    """Recibe una medición del agente, la guarda y evalúa las alertas."""
    received_at = database.utcnow_iso()
    data = payload.model_dump(mode="json", exclude_none=True)
    data["timestamp"] = (payload.timestamp or datetime.now(timezone.utc)).isoformat()

    with _ingest_lock:
        metric_id = database.save_metric(data)
        database.save_agent_state(data["hostname"], received_at, data)
        new_alerts = engine.evaluate(data)
        count = engine.counter(data["hostname"], "CPU_HIGH")
        # AlertEngine only returns alerts at the creation edge, so an active alert
        # cannot generate repeated Telegram messages on subsequent measurements.
        for alert in new_alerts:
            if alert["severity"] == "critical":
                try:
                    notify_critical_alert(alert)
                except Exception:
                    # Notification integrations must never break telemetry ingestion.
                    logging.getLogger(__name__).exception("Falló el servicio de notificaciones Telegram")
    return {
        "status": "ok",
        "message": "Medición recibida y almacenada",
        "id": metric_id,
        "hostname": data["hostname"],
        "cpu_consecutive_count": count,
        "alerts_created": new_alerts,
    }


@app.get("/api/metrics")
def current_metrics(hostname: Optional[str] = None):
    """Métricas actuales: la última instantánea completa enviada por el agente."""
    states = database.get_agent_states()
    if hostname:
        states = [s for s in states if s["hostname"] == hostname]
    if not states:
        return ok(None, server={"req_per_sec": requests_per_second()}, agent=None,
                  message="Aún no ha llegado ninguna medición de un agente.")
    state = states[0]
    data = dict(state["payload"])
    data["received_at"] = state["last_seen"]
    return ok(data, agent=agent_info(state), server={"req_per_sec": requests_per_second()})


@app.get("/api/metrics/latest")
def latest_metrics(hostname: Optional[str] = None):
    """Última medición almacenada en SQLite (sin los detalles opcionales)."""
    return ok(database.latest_metric(hostname))


@app.get("/api/metrics/history")
def metrics_history(hostname: Optional[str] = None,
                    limit: int = Query(100, ge=1, le=5000),
                    since: Optional[str] = Query(None, description="ISO 8601; solo mediciones desde esa fecha")):
    """Historial persistente, en orden cronológico (de la más antigua a la más reciente)."""
    if since:
        try:
            since = datetime.fromisoformat(since.replace("Z", "+00:00"))
            if since.tzinfo is None:
                since = since.replace(tzinfo=timezone.utc)
            since = since.astimezone(timezone.utc).isoformat()
        except ValueError:
            raise HTTPException(status_code=422, detail="'since' debe ser una fecha ISO 8601")
    rows = database.metrics_history(hostname, limit, since)
    return ok(rows, count=len(rows))


@app.get("/api/alerts")
def alerts(limit: int = Query(50, ge=1, le=1000), resolved: Optional[bool] = None,
           hostname: Optional[str] = None):
    rows = database.list_alerts(limit, resolved, hostname)
    return ok(rows, count=len(rows))


@app.post("/api/alerts/{alert_id}/resolve", dependencies=[Depends(require_api_key)])
def resolve_alert(alert_id: int):
    row = database.resolve_alert(alert_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"No existe la alerta {alert_id}")
    row["resolved"] = bool(row["resolved"])
    return ok(row)


# Un /api/xxx inexistente debe dar 404 JSON, no caer en el servidor de archivos estáticos
@app.api_route("/api/{_path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"], include_in_schema=False)
def api_not_found(_path: str):
    raise HTTPException(status_code=404, detail=f"Endpoint /api/{_path} no existe")


# Frontend servido por el mismo backend: http://<host>:8000/
if config.FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=config.FRONTEND_DIR, html=True), name="frontend")


def main() -> None:
    import argparse
    import uvicorn
    ap = argparse.ArgumentParser(description="TelemetryOS backend")
    ap.add_argument("--host", default=config.HOST, help="interfaz (0.0.0.0 = toda la red, 127.0.0.1 = solo local)")
    ap.add_argument("--port", type=int, default=config.PORT)
    args = ap.parse_args()
    shown = "127.0.0.1" if args.host == "0.0.0.0" else args.host
    print(f"TelemetryOS escuchando en {args.host}:{args.port}  ->  dashboard: http://{shown}:{args.port}/")
    print(f"Base de datos: {config.DB_PATH}")
    uvicorn.run("backend.main:app", host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
