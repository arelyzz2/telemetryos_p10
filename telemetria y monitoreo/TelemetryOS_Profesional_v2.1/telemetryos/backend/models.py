"""Esquemas Pydantic: validan lo que envía el agente y definen las respuestas."""
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ProcessInfo(BaseModel):
    pid: int
    name: str = "?"
    status: str = "SLEEP"
    fds: Optional[int] = None
    ram_mb: float = 0.0


class SocketInfo(BaseModel):
    port: int
    address: str = ""
    proto: str = "TCP"
    pid: Optional[int] = None
    process: Optional[str] = None


class SocketsInfo(BaseModel):
    listening: List[SocketInfo] = Field(default_factory=list)
    counts: Dict[str, int] = Field(default_factory=dict)


class MetricIn(BaseModel):
    """Medición enviada por el agente (POST /api/metrics).

    Los 5 primeros campos de métricas son obligatorios. El resto son detalles
    opcionales (procesos, sockets, cgroups...) que alimentan las otras vistas.
    """
    model_config = ConfigDict(extra="ignore")

    timestamp: Optional[datetime] = None
    hostname: str = Field("desconocido", min_length=1, max_length=255)
    cpu_percent: float = Field(..., ge=0.0, le=100.0)
    memory_percent: float = Field(..., ge=0.0, le=100.0)
    disk_percent: float = Field(..., ge=0.0, le=100.0)
    network_rx_bytes: int = Field(..., ge=0)
    network_tx_bytes: int = Field(..., ge=0)

    # --- detalles opcionales ---
    os: Optional[str] = Field(None, max_length=200)
    uptime_s: Optional[int] = Field(None, ge=0)
    cpu_count: Optional[int] = Field(None, ge=1)
    memory_used_gb: Optional[float] = Field(None, ge=0)
    memory_total_gb: Optional[float] = Field(None, ge=0)
    process_count: Optional[int] = Field(None, ge=0)
    fd_kind: Optional[str] = None
    processes: Optional[List[ProcessInfo]] = Field(None, max_length=200)
    sockets: Optional[SocketsInfo] = None
    cgroup: Optional[Dict[str, Any]] = None
    agent_interval_s: Optional[float] = Field(None, gt=0)

    @field_validator("hostname")
    @classmethod
    def _strip_host(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("hostname no puede estar vacío")
        return v

    @field_validator("timestamp")
    @classmethod
    def _to_utc(cls, v: Optional[datetime]) -> Optional[datetime]:
        if v is None:
            return None
        if v.tzinfo is None:            # sin zona horaria: se asume UTC
            v = v.replace(tzinfo=timezone.utc)
        return v.astimezone(timezone.utc)
