"""Motor de alertas.

Regla principal del proyecto: CPU > 85 % durante 3 mediciones CONSECUTIVAS.

Comportamiento por (equipo, regla):
  * medición por encima del umbral  -> el contador sube en 1
  * medición <= umbral              -> el contador vuelve a 0 y la alerta abierta se marca resuelta
  * contador == N (3)               -> se crea UNA alerta en SQLite y se marca "activa"
  * mientras siga activa            -> NO se crean más alertas (sin duplicados)
  * tras resolverse y volver a ocurrir -> una alerta nueva

El estado se reconstruye desde SQLite al arrancar, así que reiniciar el backend
a mitad de una racha no pierde el contador ni duplica alertas.
"""
import threading
from typing import Any, Dict, List, Tuple

from backend import config, database


class AlertEngine:
    def __init__(self, rules: List[Dict[str, Any]] = None):
        all_rules = rules if rules is not None else config.ALERT_RULES
        self.rules = [r for r in all_rules if r["threshold"] > 0]   # umbral 0 = desactivada
        self._counters: Dict[Tuple[str, str], int] = {}
        self._active: Dict[Tuple[str, str], bool] = {}
        self._lock = threading.Lock()
        self.rebuild_state()

    def rebuild_state(self) -> None:
        """Recupera contadores y alertas activas desde la base de datos."""
        with self._lock:
            self._counters.clear()
            self._active.clear()
            for host in database.known_hosts():
                for rule in self.rules:
                    key = (host, rule["type"])
                    values = database.recent_values(host, rule["field"], rule["consecutive"])
                    streak = 0
                    for v in values:                     # más reciente primero
                        if v > rule["threshold"]:
                            streak += 1
                        else:
                            break
                    self._counters[key] = streak
                    self._active[key] = database.open_alert_exists(host, rule["type"])

    def counter(self, hostname: str, rule_type: str = "CPU_HIGH") -> int:
        return self._counters.get((hostname, rule_type), 0)

    def evaluate(self, metric: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Procesa UNA medición nueva y devuelve las alertas creadas (normalmente 0)."""
        created = []
        host = metric["hostname"]
        with self._lock:
            for rule in self.rules:
                key = (host, rule["type"])
                value = metric[rule["field"]]
                if value > rule["threshold"]:
                    self._counters[key] = self._counters.get(key, 0) + 1
                else:
                    self._counters[key] = 0
                    if self._active.get(key):
                        database.resolve_open_alerts(host, rule["type"])
                    self._active[key] = False
                    continue

                if self._counters[key] >= rule["consecutive"] and not self._active.get(key):
                    msg = (f"{rule['label']} superó el {rule['threshold']:g}% en "
                           f"{rule['consecutive']} mediciones consecutivas "
                           f"(última: {value:.1f}%) en {host}")
                    alert_id = database.save_alert(metric["timestamp"], rule["type"], msg,
                                                   rule["severity"], host, value)
                    self._active[key] = True
                    created.append({"id": alert_id, "type": rule["type"], "message": msg,
                                    "severity": rule["severity"], "hostname": host})
        return created
