"""Recolección de métricas REALES del equipo con psutil y /sys/fs/cgroup.

Sin prints ni red: solo devuelve diccionarios, para poder reutilizarlo y probarlo.
Funciona en Linux (Ubuntu), Windows y macOS; los cgroups solo existen en Linux.
"""
from __future__ import annotations

import os
import platform
import socket
import time
from datetime import datetime, timezone
from pathlib import Path

import psutil

TOP_PROCESSES = 12
MAX_LISTENING = 20


def _read(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return None


def _read_limit(path):
    txt = _read(path)
    if txt is None or txt == "max":
        return None
    try:
        value = int(txt)
    except ValueError:
        return None
    return None if value >= 1 << 60 else value   # cgroups v1 usa un número enorme = sin límite


def os_description() -> str:
    """Ej.: 'Ubuntu 24.04.1 LTS · kernel 6.8.0' o 'Windows 11'."""
    system = platform.system()
    if system == "Linux":
        try:
            pretty = platform.freedesktop_os_release().get("PRETTY_NAME")
            if pretty:
                return f"{pretty} · kernel {platform.release()}"
        except (OSError, AttributeError):
            pass
    return f"{system} {platform.release()}"


class Collector:
    def __init__(self, hostname: str | None = None):
        self.hostname = hostname or socket.gethostname()
        self._root = os.path.abspath(os.sep)       # "/" en Linux, "C:\\" en Windows
        self._cg_last = {"t": None, "usage": None}
        psutil.cpu_percent(None)                   # la primera lectura siempre da 0: se "calienta"

    # ---------------------------------------------------------------- núcleo
    def basic(self) -> dict:
        vm = psutil.virtual_memory()
        net = psutil.net_io_counters()
        return {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "hostname": self.hostname,
            "cpu_percent": psutil.cpu_percent(None),   # media desde la medición anterior
            "memory_percent": vm.percent,
            "disk_percent": psutil.disk_usage(self._root).percent,
            "network_rx_bytes": net.bytes_recv,
            "network_tx_bytes": net.bytes_sent,
        }

    def system(self) -> dict:
        vm = psutil.virtual_memory()
        return {
            "os": os_description(),
            "uptime_s": int(time.time() - psutil.boot_time()),
            "cpu_count": psutil.cpu_count(logical=True),
            "memory_used_gb": round((vm.total - vm.available) / 1024 ** 3, 2),
            "memory_total_gb": round(vm.total / 1024 ** 3, 2),
        }

    # ---------------------------------------------------------------- sockets
    @staticmethod
    def _process_name(pid):
        try:
            return psutil.Process(pid).name() if pid else None
        except (psutil.Error, OSError):
            return None

    def sockets(self) -> dict:
        listening, counts, seen = [], {}, set()
        try:
            conns = psutil.net_connections(kind="inet")
        except (psutil.AccessDenied, PermissionError, OSError):
            return {"listening": [], "counts": {}}
        for c in conns:
            counts[c.status] = counts.get(c.status, 0) + 1
            if c.status == psutil.CONN_LISTEN and c.type == socket.SOCK_STREAM and c.laddr:
                key = (c.laddr.port, c.pid)
                if key in seen:
                    continue
                seen.add(key)
                listening.append({"port": c.laddr.port, "address": c.laddr.ip, "proto": "TCP",
                                  "pid": c.pid, "process": self._process_name(c.pid)})
        listening.sort(key=lambda s: s["port"])
        return {"listening": listening[:MAX_LISTENING], "counts": counts}

    # ---------------------------------------------------------------- procesos
    def processes(self, listening_pids: set) -> tuple[list, int]:
        items = []
        for p in psutil.process_iter(["pid", "name", "status", "memory_info"]):
            mi = p.info.get("memory_info")
            if mi:
                items.append((mi.rss, p))
        items.sort(key=lambda x: x[0], reverse=True)

        top = []
        for rss, p in items[:TOP_PROCESSES]:
            try:
                fds = p.num_fds() if hasattr(p, "num_fds") else p.num_handles()
            except (psutil.Error, OSError, AttributeError):
                fds = None
            pid = p.info["pid"]
            if pid in listening_pids:
                status = "LISTEN"
            elif p.info.get("status") == psutil.STATUS_RUNNING:
                status = "RUNNING"
            else:
                status = "SLEEP"
            top.append({"pid": pid, "name": p.info.get("name") or "?", "status": status,
                        "fds": fds, "ram_mb": round(rss / 1024 / 1024, 1)})
        return top, len(items)

    # ---------------------------------------------------------------- cgroups
    @staticmethod
    def _cgroup_v2_base():
        base = Path("/sys/fs/cgroup")
        line = next((l for l in (_read("/proc/self/cgroup") or "").splitlines()
                     if l.startswith("0::")), None)
        if line:
            candidate = base / line.split("::", 1)[1].lstrip("/")
            if (candidate / "memory.current").exists():
                return candidate
        return base if (base / "memory.current").exists() else None

    def cgroup(self) -> dict:
        if platform.system() != "Linux":
            return {"available": False,
                    "reason": f"Los cgroups son una función del kernel Linux (este equipo usa {platform.system()})."}
        try:
            base = self._cgroup_v2_base()
            if base:
                version = 2
                current = _read_limit(base / "memory.current")
                limit = _read_limit(base / "memory.max")
                cpu_max = (_read(base / "cpu.max") or "max 100000").split()
                quota = None if cpu_max[0] == "max" else int(cpu_max[0])
                period = int(cpu_max[1]) if len(cpu_max) > 1 else 100000
                usage_usec = None
                for line in (_read(base / "cpu.stat") or "").splitlines():
                    if line.startswith("usage_usec"):
                        usage_usec = int(line.split()[1])
            elif Path("/sys/fs/cgroup/memory/memory.usage_in_bytes").exists():
                version = 1
                current = _read_limit("/sys/fs/cgroup/memory/memory.usage_in_bytes")
                limit = _read_limit("/sys/fs/cgroup/memory/memory.limit_in_bytes")
                q = _read("/sys/fs/cgroup/cpu/cpu.cfs_quota_us")
                quota = int(q) if q and int(q) > 0 else None
                period = int(_read("/sys/fs/cgroup/cpu/cpu.cfs_period_us") or 100000)
                ns = _read("/sys/fs/cgroup/cpuacct/cpuacct.usage")
                usage_usec = int(ns) // 1000 if ns else None
            else:
                return {"available": False, "reason": "No se encontró una jerarquía de cgroups accesible."}
        except (ValueError, OSError) as exc:
            return {"available": False, "reason": f"No se pudieron leer los cgroups: {exc}"}

        cpu_now, now = None, time.monotonic()
        if usage_usec is not None and self._cg_last["t"] is not None and self._cg_last["usage"] is not None:
            dt = now - self._cg_last["t"]
            if dt > 0:
                cpu_now = round(max(0.0, (usage_usec - self._cg_last["usage"]) / (dt * 1e6) * 100), 1)
        self._cg_last.update(t=now, usage=usage_usec)

        return {
            "available": True, "version": version,
            "ram_limit_mb": round(limit / 1024 / 1024, 1) if limit else None,
            "ram_current_mb": round(current / 1024 / 1024, 1) if current is not None else None,
            "cpu_limit_percent": round(quota / period * 100, 1) if quota else None,
            "cpu_current_percent": cpu_now,
        }

    # ---------------------------------------------------------------- todo junto
    def collect(self, details: bool = True) -> dict:
        data = self.basic()
        data.update(self.system())
        if details:
            socks = self.sockets()
            pids = {s["pid"] for s in socks["listening"] if s["pid"]}
            procs, total = self.processes(pids)
            data.update(processes=procs, process_count=total, sockets=socks, cgroup=self.cgroup(),
                        fd_kind="handles" if platform.system() == "Windows" else "fds")
        return data
