#!/usr/bin/env python3
"""TelemetryOS - Agente de telemetría.

Recopila CPU, RAM, disco y red del equipo donde se ejecuta (más procesos, sockets y cgroups)
y lo envía por HTTP POST al backend cada N segundos.

Ejemplos:
    python agent/agent.py --server http://192.168.1.50:8000
    python agent/agent.py --server http://192.168.1.50:8000 --interval 2
    TELEMETRY_SERVER=http://192.168.1.50:8000 python agent/agent.py
    python agent/agent.py --once --print        # una sola medición, sin enviar nada

Configuración (prioridad: argumento > variable de entorno > valor por defecto):
    --server    TELEMETRY_SERVER    URL del backend            (def. http://127.0.0.1:8000)
    --interval  TELEMETRY_INTERVAL  segundos entre envíos      (def. 5)
    --hostname  TELEMETRY_HOSTNAME  nombre del equipo          (def. nombre real del equipo)
    --api-key   TELEMETRY_API_KEY   clave si el backend la exige
    --timeout   TELEMETRY_TIMEOUT   segundos de espera HTTP    (def. 5)
"""
from __future__ import annotations

import argparse
import json
import math
import os
import signal
import sys
import time
from collections import deque

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from collector import Collector  # noqa: E402

DEFAULT_SERVER = "http://127.0.0.1:8000"   # solo valor por defecto: se sustituye con --server / TELEMETRY_SERVER
MAX_BUFFER = 200                           # mediciones guardadas en memoria mientras no hay conexión

_running = True


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def normalize_server(url: str) -> str:
    url = url.strip().rstrip("/")
    if not url.startswith(("http://", "https://")):
        url = "http://" + url
    if url.endswith("/api/metrics"):
        url = url[: -len("/api/metrics")]
    return url


def parse_args(argv=None) -> argparse.Namespace:
    env = os.environ.get
    ap = argparse.ArgumentParser(description="TelemetryOS agente", formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--server", default=env("TELEMETRY_SERVER", DEFAULT_SERVER),
                    help="URL del backend, p. ej. http://192.168.1.50:8000")
    ap.add_argument("--interval", type=float, default=float(env("TELEMETRY_INTERVAL", 5)),
                    help="segundos entre mediciones")
    ap.add_argument("--hostname", default=env("TELEMETRY_HOSTNAME") or None, help="nombre con el que se identifica el equipo")
    ap.add_argument("--api-key", default=env("TELEMETRY_API_KEY") or None)
    ap.add_argument("--timeout", type=float, default=float(env("TELEMETRY_TIMEOUT", 5)))
    ap.add_argument("--no-details", action="store_true", help="no enviar procesos, sockets ni cgroups")
    ap.add_argument("--once", action="store_true", help="enviar una sola medición y salir")
    ap.add_argument("--print", dest="show", action="store_true", help="mostrar el JSON de cada medición")
    args = ap.parse_args(argv)
    if not math.isfinite(args.interval) or args.interval < 0.5:
        ap.error("--interval debe ser >= 0.5 segundos")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        ap.error("--timeout debe ser positivo y finito")
    args.server = normalize_server(args.server)
    return args


class Sender:
    """Envía mediciones por HTTP y guarda las pendientes si el backend no responde."""

    def __init__(self, server: str, timeout: float, api_key: str | None):
        self.url = f"{server}/api/metrics"
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers["Content-Type"] = "application/json"
        if api_key:
            self.session.headers["X-API-Key"] = api_key
        self.pending: deque = deque(maxlen=MAX_BUFFER)
        self.connected: bool | None = None

    def _post(self, payload: dict):
        """Devuelve (ok, descripción). Un 4xx no se reintenta: el dato es inválido."""
        try:
            r = self.session.post(self.url, json=payload, timeout=self.timeout)
        except requests.exceptions.ConnectionError:
            return False, "no se pudo conectar (¿backend apagado, IP/puerto incorrectos o firewall?)"
        except requests.exceptions.Timeout:
            return False, f"tiempo de espera agotado ({self.timeout:g} s)"
        except requests.exceptions.RequestException as exc:
            return False, f"error de red: {exc}"
        if r.status_code in (200, 201):
            return True, r
        if r.status_code in (401, 403, 408, 429):
            return False, f"HTTP {r.status_code}: revise credenciales o disponibilidad"
        if 400 <= r.status_code < 500:
            log(f"El backend rechazó la medición (HTTP {r.status_code}): {r.text[:200]}")
            return True, r          # se descarta, no tiene sentido reintentar
        return False, f"el backend respondió HTTP {r.status_code}"

    def send(self, payload: dict) -> bool:
        if len(self.pending) == MAX_BUFFER:
            log("Cola llena: se descarta la medición más antigua")
        self.pending.append(payload)
        rejected = False
        while self.pending:
            ok, info = self._post(self.pending[0])
            if not ok:
                if self.connected is not False:
                    log(f"✗ Sin conexión con {self.url}: {info}")
                    log("  Las mediciones se guardan y se enviarán al recuperar la conexión.")
                self.connected = False
                return False
            self.pending.popleft()
            if isinstance(info, requests.Response) and info.status_code >= 400:
                rejected = True
            if isinstance(info, requests.Response) and info.status_code in (200, 201):
                try:
                    body = info.json()
                except ValueError:
                    body = {}
                for a in body.get("alerts_created", []):
                    log(f"⚠ ALERTA generada por el backend: {a.get('message')}")
        if self.connected is not True:
            log(f"✓ Conectado con {self.url}")
        self.connected = True
        return not rejected


def _stop(_signum, _frame):
    global _running
    _running = False


def main(argv=None) -> int:
    args = parse_args(argv)
    collector = Collector(args.hostname)
    sender = Sender(args.server, args.timeout, args.api_key)

    log(f"Agente TelemetryOS · equipo '{collector.hostname}' → {sender.url} · cada {args.interval:g} s")
    signal.signal(signal.SIGINT, _stop)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _stop)

    time.sleep(min(1.0, args.interval))        # primera ventana para medir CPU
    while _running:
        started = time.monotonic()
        data = collector.collect(details=not args.no_details)
        data["agent_interval_s"] = args.interval
        if args.show:
            print(json.dumps(data, indent=2, ensure_ascii=False))
        ok = sender.send(data)
        if ok:
            log(f"→ CPU {data['cpu_percent']:5.1f}% · RAM {data['memory_percent']:5.1f}% · "
                f"Disco {data['disk_percent']:5.1f}% · enviado")
        else:
            log(f"… CPU {data['cpu_percent']:5.1f}% · medición en cola ({len(sender.pending)} pendientes)")
        if args.once:
            return 0 if ok else 1
        # espera fraccionada para que Ctrl+C responda al instante
        while _running and time.monotonic() - started < args.interval:
            time.sleep(0.1)
    log("Agente detenido.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
