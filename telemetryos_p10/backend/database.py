"""Persistencia SQLite (sin ORM, solo la librería estándar).

Tablas:
  metrics      historial de mediciones (id, timestamp, hostname, cpu, ram, disco, red)
  alerts       alertas generadas (id, timestamp, type, message, severity, resolved, ...)
  agent_state  última instantánea completa de cada agente (procesos, sockets, cgroups)
               -> permite que el dashboard siga mostrando datos tras reiniciar el backend.
"""
import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from backend import config

_init_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS metrics (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp        TEXT    NOT NULL,
    hostname         TEXT    NOT NULL,
    cpu_percent      REAL    NOT NULL,
    memory_percent   REAL    NOT NULL,
    disk_percent     REAL    NOT NULL,
    network_rx_bytes INTEGER NOT NULL,
    network_tx_bytes INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_metrics_host_id ON metrics(hostname, id);
CREATE INDEX IF NOT EXISTS idx_metrics_ts ON metrics(timestamp);

CREATE TABLE IF NOT EXISTS alerts (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT    NOT NULL,
    type      TEXT    NOT NULL,
    message   TEXT    NOT NULL,
    severity  TEXT    NOT NULL,
    resolved  INTEGER NOT NULL DEFAULT 0,
    hostname  TEXT    NOT NULL DEFAULT '',
    value     REAL,
    resolved_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_alerts_open ON alerts(hostname, type, resolved);

CREATE TABLE IF NOT EXISTS agent_state (
    hostname  TEXT PRIMARY KEY,
    last_seen TEXT NOT NULL,
    payload   TEXT NOT NULL
);
"""


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


@contextmanager
def connect():
    """Abre una conexión corta (segura entre hilos) y confirma o revierte al salir."""
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(config.DB_PATH), timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with _init_lock, connect() as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)


def _rows(cur) -> List[Dict[str, Any]]:
    return [dict(r) for r in cur.fetchall()]


# ---------------------------------------------------------------- métricas
def save_metric(m: Dict[str, Any]) -> int:
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO metrics (timestamp, hostname, cpu_percent, memory_percent,"
            " disk_percent, network_rx_bytes, network_tx_bytes) VALUES (?,?,?,?,?,?,?)",
            (m["timestamp"], m["hostname"], m["cpu_percent"], m["memory_percent"],
             m["disk_percent"], m["network_rx_bytes"], m["network_tx_bytes"]))
        return cur.lastrowid


def latest_metric(hostname: Optional[str] = None) -> Optional[Dict[str, Any]]:
    sql, args = "SELECT * FROM metrics", []
    if hostname:
        sql += " WHERE hostname = ?"
        args.append(hostname)
    with connect() as conn:
        row = conn.execute(sql + " ORDER BY id DESC LIMIT 1", args).fetchone()
    return dict(row) if row else None


def recent_values(hostname: str, field: str, limit: int) -> List[float]:
    """Últimos `limit` valores de un campo para un equipo (más reciente primero)."""
    if field not in ("cpu_percent", "memory_percent", "disk_percent"):
        raise ValueError(field)
    with connect() as conn:
        cur = conn.execute(
            f"SELECT {field} FROM metrics WHERE hostname = ? ORDER BY id DESC LIMIT ?",
            (hostname, limit))
        return [r[0] for r in cur.fetchall()]


def metrics_history(hostname: Optional[str] = None, limit: int = 100,
                    since: Optional[str] = None) -> List[Dict[str, Any]]:
    """Las últimas `limit` mediciones, devueltas en orden cronológico (antigua → reciente)."""
    where, args = [], []
    if hostname:
        where.append("hostname = ?")
        args.append(hostname)
    if since:
        where.append("timestamp >= ?")
        args.append(since)
    sql = "SELECT * FROM metrics"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(limit)
    with connect() as conn:
        rows = _rows(conn.execute(sql, args))
    rows.reverse()
    return rows


def count_metrics() -> int:
    with connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM metrics").fetchone()[0]


# ---------------------------------------------------------------- alertas
def save_alert(timestamp: str, type_: str, message: str, severity: str,
               hostname: str, value: Optional[float]) -> int:
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO alerts (timestamp, type, message, severity, resolved, hostname, value)"
            " VALUES (?,?,?,?,0,?,?)", (timestamp, type_, message, severity, hostname, value))
        return cur.lastrowid


def open_alert_exists(hostname: str, type_: str) -> bool:
    with connect() as conn:
        row = conn.execute(
            "SELECT 1 FROM alerts WHERE hostname=? AND type=? AND resolved=0 LIMIT 1",
            (hostname, type_)).fetchone()
    return row is not None


def resolve_open_alerts(hostname: str, type_: str) -> int:
    with connect() as conn:
        cur = conn.execute(
            "UPDATE alerts SET resolved=1, resolved_at=? WHERE hostname=? AND type=? AND resolved=0",
            (utcnow_iso(), hostname, type_))
        return cur.rowcount


def resolve_alert(alert_id: int) -> Optional[Dict[str, Any]]:
    with connect() as conn:
        conn.execute("UPDATE alerts SET resolved=1, resolved_at=COALESCE(resolved_at, ?) WHERE id=?",
                     (utcnow_iso(), alert_id))
        row = conn.execute("SELECT * FROM alerts WHERE id=?", (alert_id,)).fetchone()
    return dict(row) if row else None


def list_alerts(limit: int = 50, resolved: Optional[bool] = None,
                hostname: Optional[str] = None) -> List[Dict[str, Any]]:
    where, args = [], []
    if resolved is not None:
        where.append("resolved = ?")
        args.append(1 if resolved else 0)
    if hostname:
        where.append("hostname = ?")
        args.append(hostname)
    sql = "SELECT * FROM alerts"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(limit)
    with connect() as conn:
        rows = _rows(conn.execute(sql, args))
    for r in rows:
        r["resolved"] = bool(r["resolved"])
    return rows


def known_hosts() -> List[str]:
    with connect() as conn:
        return [r[0] for r in conn.execute("SELECT DISTINCT hostname FROM metrics")]


# ---------------------------------------------------------------- estado del agente
def save_agent_state(hostname: str, last_seen: str, payload: Dict[str, Any]) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO agent_state (hostname, last_seen, payload) VALUES (?,?,?)"
            " ON CONFLICT(hostname) DO UPDATE SET last_seen=excluded.last_seen, payload=excluded.payload",
            (hostname, last_seen, json.dumps(payload)))


def get_agent_states() -> List[Dict[str, Any]]:
    """Todos los agentes conocidos, el que reportó más recientemente primero."""
    with connect() as conn:
        rows = conn.execute("SELECT * FROM agent_state ORDER BY last_seen DESC").fetchall()
    return [{"hostname": r["hostname"], "last_seen": r["last_seen"],
             "payload": json.loads(r["payload"])} for r in rows]
