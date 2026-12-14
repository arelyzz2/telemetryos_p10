# TelemetryOS 2.1 — edición profesional

Consulta [GUIA_UBUNTU.md](GUIA_UBUNTU.md) para instalación segura y [PENDIENTES.md](PENDIENTES.md) para alcance y limitaciones. Los ejemplos de red abierta de la guía original son solo para redes de laboratorio controladas.

# TelemetryOS — Proyecto 10: Telemetría y Monitoreo (EPIIS - UNAMBA)

Sistema de telemetría del sistema operativo: un **agente** recopila métricas reales del equipo,
las envía por **HTTP POST** a un **backend FastAPI** que las valida, las guarda en **SQLite**, detecta
situaciones críticas y las muestra en un **dashboard web** con seis vistas.

```
 ┌──────────────┐  POST /api/metrics (JSON)  ┌─────────────────────────┐   GET /api/*   ┌────────────┐
 │  AGENTE      │ ─────────────────────────▶ │  BACKEND FastAPI        │ ◀───────────── │ DASHBOARD  │
 │  psutil+/sys │    cada N segundos         │  validación · alertas   │   cada 2 s     │ navegador  │
 │ (Ubuntu/Win) │                            │  SQLite (persistente)   │                │            │
 └──────────────┘                            └─────────────────────────┘                └────────────┘
```

Nada es inventado: si el agente no envía datos, el dashboard lo indica en vez de mostrar números falsos.

## Estructura

```
telemetryos/
├── agent/
│   ├── agent.py            Agente: envía mediciones por HTTP (URL, intervalo y nombre configurables)
│   ├── collector.py        Recolección con psutil: CPU, RAM, disco, red, procesos, sockets, cgroups
│   └── requirements.txt    psutil, requests
├── backend/
│   ├── main.py             API FastAPI + arranque (uvicorn) + sirve el frontend
│   ├── config.py           Host, puerto, base de datos y umbrales (variables de entorno)
│   ├── models.py           Esquemas Pydantic (validación de lo que envía el agente)
│   ├── database.py         SQLite: tablas metrics, alerts, agent_state
│   ├── alerts.py           Algoritmo de alertas (CPU > 85 % durante 3 mediciones consecutivas)
│   ├── data/               Aquí se crea telemetry.db
│   └── requirements.txt    fastapi, uvicorn, pydantic
├── frontend/               Dashboard (index.html + css + js) — 6 vistas
├── tools/stress_cpu.py     Genera carga real de CPU para demostrar la alerta
├── scripts/                run_backend / run_agent (.sh y .bat)
├── tests/                  Pruebas automáticas (pytest)
├── requirements.txt        Backend + agente juntos
└── PRUEBAS.md              Qué se probó, cómo y con qué resultado (y qué NO se pudo probar)
```

## Requisitos

* Python 3.9 o superior (probado en 3.12). Si tu Python es muy nuevo (3.13/3.14) actualiza pip primero: `python -m pip install -U pip`.
* Internet en el navegador que abre el dashboard (Tailwind CSS y las tipografías se cargan desde CDN; Chart.js ya va incluido en `frontend/js/vendor`).

---

## Inicio rápido — todo en una misma máquina (Escenario A)

Abre **dos terminales** en la carpeta principal `telemetryos/`.

### Ubuntu / Linux

```bash
sudo apt update && sudo apt install -y python3 python3-venv python3-pip
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Terminal 1 — backend
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000

# Terminal 2 — agente (activa el entorno con: source .venv/bin/activate)
python agent/agent.py --server http://127.0.0.1:8000
```

### Windows (PowerShell)

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1          # si da error de permisos: Set-ExecutionPolicy -Scope Process Bypass
pip install -r requirements.txt

# Terminal 1 — backend
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000

# Terminal 2 — agente (activa el entorno igual)
python agent\agent.py --server http://127.0.0.1:8000
```

Abre **http://localhost:8000** en el navegador. Después de ~5 s aparecerá el nombre del equipo en la insignia «Agente».

> También funcionan `python -m backend.main` y `python backend/main.py`, y los atajos
> `scripts/run_backend.sh|.bat` y `scripts/run_agent.sh|.bat <URL>`.

---

## Escenario B — Backend en Windows y agente en Ubuntu (VirtualBox)

```
 Ubuntu (VM VirtualBox)                          Windows (equipo físico)
 agent.py  ───── HTTP POST ─────▶  http://<IP>:8000  backend + SQLite + dashboard (http://localhost:8000)
```

### 1. Backend en Windows
Inícialo escuchando en **todas** las interfaces (`0.0.0.0`), no solo en local:

```powershell
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

### 2. ¿Qué IP pongo en el agente? Depende del modo de red de la VM

> **`127.0.0.1` dentro de Ubuntu es Ubuntu, no Windows.** Nunca uses 127.0.0.1 en el agente cuando el backend está en el otro equipo.

| Modo de red de la VM (VirtualBox → Configuración → Red) | URL para el agente (en Ubuntu) | Notas |
|---|---|---|
| **NAT** (por defecto) | `http://10.0.2.2:8000` | `10.0.2.2` es la dirección con la que VirtualBox expone el equipo anfitrión a la VM. No requiere configurar nada más. |
| **Adaptador puente (Bridged)** | `http://<IP de Windows en tu red>:8000` | Obtén la IP en Windows con `ipconfig` (campo *Dirección IPv4* del adaptador Wi-Fi/Ethernet). Windows y la VM quedan en la misma red. |
| **Adaptador solo-anfitrión (Host-only)** | `http://<IP del adaptador VirtualBox Host-Only de Windows>:8000` | En `ipconfig` busca «Ethernet adapter VirtualBox Host-Only Network» (suele ser `192.168.56.1`). |

Ejemplo en Ubuntu (NAT):

```bash
python agent/agent.py --server http://10.0.2.2:8000
```

### 3. Firewall de Windows (si el agente no logra conectar)
Con puente o host-only, Windows suele bloquear conexiones entrantes. En PowerShell **como administrador**:

```powershell
netsh advfirewall firewall add rule name="TelemetryOS 8000" dir=in action=allow protocol=TCP localport=8000
```

(Para quitarla después: `netsh advfirewall firewall delete rule name="TelemetryOS 8000"`.)

### 4. Comprobar la conectividad desde Ubuntu antes de lanzar el agente
```bash
curl http://10.0.2.2:8000/api/health        # (o la IP que corresponda)
```
Debe devolver un JSON con `"status":"ok"`. Si no responde: revisa el modo de red, la IP, el firewall y que el backend use `--host 0.0.0.0`.

### 5. Ver el dashboard
En Windows abre **http://localhost:8000** (el navegador y el backend están en el mismo equipo).

## Escenario A en VirtualBox — backend y agente dentro de Ubuntu, navegador en Windows

Dentro de Ubuntu ejecuta backend y agente como en el «Inicio rápido» (el agente con `--server http://127.0.0.1:8000`, correcto aquí porque ambos están en Ubuntu). Para abrir el dashboard desde Windows:

* **Con NAT:** VirtualBox → VM → Configuración → Red → Adaptador 1 → Avanzadas → **Reenvío de puertos** → añade una regla: Protocolo TCP, IP anfitrión `127.0.0.1`, Puerto anfitrión `8000`, IP invitado *(vacío)*, Puerto invitado `8000`. Luego en Windows: **http://localhost:8000**.
* **Con puente / host-only:** obtén la IP de Ubuntu con `hostname -I` (o `ip -4 addr`) y abre `http://<IP-de-Ubuntu>:8000` en Windows.
  Si Ubuntu tiene `ufw` activo: `sudo ufw allow 8000/tcp`.

---

## Configuración

### Agente (`agent/agent.py`) — argumento > variable de entorno > valor por defecto

| Argumento | Variable | Por defecto | Descripción |
|---|---|---|---|
| `--server` | `TELEMETRY_SERVER` | `http://127.0.0.1:8000` | URL del backend |
| `--interval` | `TELEMETRY_INTERVAL` | `5` | Segundos entre mediciones |
| `--hostname` | `TELEMETRY_HOSTNAME` | nombre real del equipo | Nombre con el que aparece |
| `--api-key` | `TELEMETRY_API_KEY` | — | Clave, si el backend la exige |
| `--timeout` | `TELEMETRY_TIMEOUT` | `5` | Espera máxima HTTP |
| `--no-details` | — | — | No enviar procesos/sockets/cgroups |
| `--once --print` | — | — | Una medición, mostrando el JSON |

Si el backend no responde, el agente lo informa, **guarda hasta 200 mediciones en memoria** y las envía en orden al recuperar la conexión.

### Backend (variables de entorno; ver `backend/config.py`)

| Variable | Por defecto | Descripción |
|---|---|---|
| `TELEMETRY_HOST` / `TELEMETRY_PORT` | `127.0.0.1` / `8000` | Dirección y puerto (también `--host/--port` con `python -m backend.main`) |
| `TELEMETRY_DB` | `backend/data/telemetry.db` | Ruta del archivo SQLite |
| `TELEMETRY_API_KEY` | — | Si se define, `POST /api/metrics` exige la cabecera `X-API-Key` |
| `AGENT_TIMEOUT_S` | `20` | Segundos sin datos para dar el agente por desconectado |
| `ALERT_CPU_THRESHOLD` / `ALERT_CPU_CONSECUTIVE` | `85` / `3` | Regla principal |
| `ALERT_MEM_THRESHOLD`, `ALERT_DISK_THRESHOLD` | `85` / `90` | Reglas sostenidas de RAM/disco; 0 desactiva |

Ejemplo — Windows: `set TELEMETRY_PORT=9000` · Linux: `TELEMETRY_PORT=9000 python -m backend.main`.

---

## API

Todas las respuestas son JSON. Éxito: `{"status":"ok","data":…}`. Error: `{"status":"error","detail":…}`.

| Método | Endpoint | Función |
|---|---|---|
| `POST` | `/api/metrics` | Recibe una medición del agente (valida, guarda, evalúa alertas). Devuelve `201` |
| `GET` | `/api/metrics` | Métricas actuales: última instantánea completa del agente + estado del agente |
| `GET` | `/api/metrics/latest` | Última medición almacenada en SQLite (`?hostname=`) |
| `GET` | `/api/metrics/history` | Historial cronológico (`?limit=100&hostname=&since=ISO8601`) |
| `GET` | `/api/alerts` | Alertas (`?limit=&resolved=true\|false&hostname=`) |
| `POST` | `/api/alerts/{id}/resolve` | Marca una alerta como resuelta manualmente |
| `GET` | `/api/health` | Estado del backend, de la BD y de los agentes (conectado/sin señal) |

Documentación interactiva automática: **http://localhost:8000/docs**.

Ejemplo de envío manual (sin agente):

```bash
curl -X POST http://localhost:8000/api/metrics -H "Content-Type: application/json" \
  -d '{"hostname":"prueba","cpu_percent":91.2,"memory_percent":40,"disk_percent":55,"network_rx_bytes":1000,"network_tx_bytes":500}'
```

Campos obligatorios: `cpu_percent`, `memory_percent`, `disk_percent` (0–100), `network_rx_bytes`, `network_tx_bytes` (≥ 0).
Opcionales: `timestamp` (ISO 8601; si falta, usa la hora del servidor), `hostname`, `os`, `uptime_s`, `cpu_count`, `memory_used_gb`, `memory_total_gb`, `processes`, `process_count`, `sockets`, `cgroup`.

## Algoritmo de alertas (`backend/alerts.py`)

Regla: **CPU > 85 % durante 3 mediciones consecutivas** (por equipo).

| Medición | CPU | Contador | Resultado |
|---|---|---|---|
| 1 | 90 % | 1 | sin alerta |
| 2 | 88 % | 2 | sin alerta |
| 3 | 91 % | 3 | **se crea la alerta** (guardada en SQLite) |
| 4 | 95 % | 4 | no se duplica (ya hay una activa) |
| 5 | 70 % | 0 | contador a cero; la alerta pasa a **resuelta** |

Exactamente 85 % **no** cuenta (la condición es «supera»). El estado se reconstruye desde SQLite al arrancar, de modo que reiniciar el backend a mitad de una racha no pierde el contador ni duplica la alerta.
El motor es genérico (`ALERT_RULES` en `config.py`): las reglas de RAM y disco están activadas por defecto (85 % y 90 %, tres mediciones).

**Demostrarlo en vivo:** con el agente en marcha, en otra terminal del mismo equipo ejecuta `python tools/stress_cpu.py 40`. A los ~15 s aparece la alerta en el dashboard (Dashboard General y Métricas Telemetría); al terminar la carga pasa a «RESUELTA».

## Las seis vistas del dashboard

| Vista | Origen de los datos |
|---|---|
| Dashboard General | Aviso rojo si hay una alerta activa, franja con equipo/SO/uptime, CPU, RAM, disco y red del **agente**, gráfico CPU/RAM en vivo con línea de umbral (85 %), alertas recientes, req/s medidos en el backend |
| Métricas Telemetría | Gráficos de CPU/RAM y red (con historial guardado), tabla de historial SQLite, alertas, consola de eventos |
| Monitoreo del SO | CPU, RAM, disco, sistema operativo, uptime y procesos con más RAM del equipo del agente |
| Procesos (/proc) | Procesos reales del equipo del agente (PID, estado, descriptores, RAM) con filtros |
| Sockets & Red | Tráfico (bytes/s calculados con los contadores del agente) y sockets TCP en escucha del agente |
| Cgroups & RAM | Lee `/sys/fs/cgroup` en el equipo del agente (solo Linux). En Windows muestra «no disponible» |

La cabecera muestra dos insignias —**Backend** (navegador→servidor) y **Agente** (verde = enviando, ámbar = sin señal, rojo = nunca ha enviado)— y la fecha/hora de la última actualización. Si el agente se detiene, el panel conserva la última medición **atenuada** y avisa; no inventa valores.

## Pruebas automáticas

```bash
pip install pytest httpx
python -m pytest -q
```

Ver `PRUEBAS.md` para los resultados y para lo que no pudo comprobarse.

## Solución de problemas

| Síntoma | Causa probable |
|---|---|
| El agente dice «no se pudo conectar» | URL/IP incorrecta, backend apagado, o firewall. Prueba `curl <URL>/api/health` desde la máquina del agente |
| Funciona en local pero no desde otra máquina | El backend se inició con `--host 127.0.0.1`; usa `0.0.0.0` |
| El dashboard dice «backend activo pero sin agente» | Falta ejecutar el agente, o apunta a otra URL |
| Panel sin estilos | El navegador no llega a `cdn.tailwindcss.com` (necesita internet) |
| «Sockets en escucha» vacío | Sin permisos para listar sockets: ejecuta el agente con más privilegios (`sudo` en Linux) |
| Error al instalar psutil/pydantic en Python muy nuevo | `python -m pip install -U pip` y reintenta |

## Notificaciones de alertas por Telegram

El backend puede enviar un mensaje al crear una alerta de severidad crítica. La alerta se crea
con la regla existente (CPU superior al 85 % durante tres mediciones consecutivas); mientras
siga activa, no se repiten mensajes. Si Telegram no está configurado o no está disponible, la
recepción y persistencia de métricas continúan funcionando.

1. En Telegram, abre **@TelemetryOS_UNAMBA_bot** y envíale `/start`. Configura el token del bot
   y el Chat ID de destino; no los compartas ni los guardes en el código fuente.
2. En la carpeta raíz, copia `.env.example` como `.env` y completa `TELEGRAM_BOT_TOKEN` y
   `TELEGRAM_CHAT_ID`. El archivo `.env` está excluido por `.gitignore`.
3. Inicia el backend desde la raíz del proyecto para que cargue esas variables del entorno.

### Windows (PowerShell)

```powershell
Copy-Item .env.example .env
notepad .env   # completa los dos valores de Telegram
Get-Content .env | Where-Object { $_ -match '^\s*[^#].+=' } | ForEach-Object {
    $name, $value = $_ -split '=', 2
    [Environment]::SetEnvironmentVariable($name.Trim(), $value.Trim(), 'Process')
}
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

### Ubuntu

```bash
cp .env.example .env
nano .env  # completa TELEGRAM_BOT_TOKEN y TELEGRAM_CHAT_ID
set -a
source .env
set +a
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

Para comprobar el envío manualmente sin esperar a una alerta, puedes usar el servicio desde la
raíz (con el entorno activo y las variables ya cargadas):

```bash
python -c "from backend.telegram_notifications import send_telegram_message; print(send_telegram_message('Prueba de TelemetryOS'))"
```

El comando imprime `True` si Telegram acepta el mensaje y `False` si faltan variables o falla el
envío. Las pruebas automatizadas simulan la respuesta HTTP y no requieren credenciales ni acceso
a Telegram: `python -m pytest tests/test_telegram_notifications.py -q`.
