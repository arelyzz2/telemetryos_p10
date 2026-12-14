# Evidencias de pruebas — TelemetryOS

Entorno donde se ejecutaron: **Ubuntu 24.04, Python 3.12, psutil 7.2, FastAPI 0.162, Pydantic 2.14** (máquina virtual Linux, sin interfaz gráfica).
Todo lo marcado ✅ se ejecutó realmente; lo marcado ⚠️ **no pudo probarse** y debe verificarlo el equipo (ver al final).

## 1. Pruebas automáticas (`python -m pytest -q`) → 24 pasaron, 0 fallaron

| Área | Qué comprueban |
|---|---|
| Endpoints | health, POST→latest, GET /api/metrics antes/después del agente, historial cronológico y con `limit`/`hostname`/`since`, 404 JSON en rutas inexistentes |
| Validación | CPU 150 / −1, bytes negativos, hostname vacío, campos faltantes → HTTP 422 con JSON y **nada se guarda** |
| Alertas | 90→88→91 genera 1 alerta; 70 reinicia el contador; 2+reinicio+2 no alerta; **85 exacto no cuenta**; sin duplicados durante 10 mediciones al 99 %; nueva alerta tras recuperarse; alertas independientes por equipo; resolución manual; reglas RAM/disco apagadas por defecto pero funcionales |
| Persistencia | Tras «reiniciar» (nuevo arranque con la misma BD) persisten métricas, alertas y estado del agente; una racha 2/3 interrumpida por el reinicio se completa sin perder el contador ni duplicar |
| Esquema | Las tablas `metrics` y `alerts` contienen todos los campos pedidos |
| Seguridad | `X-API-Key` opcional: 401 sin clave / clave errónea, 201 con clave correcta |
| Agente | El colector devuelve datos reales; URL configurable por argumento y variable; **cola offline**: 2 mediciones guardadas sin backend, y al volver se envían las 3 en orden |

## 2. Prueba de integración real (agente + backend + SQLite + carga de CPU)

Procesos reales (uvicorn + `agent.py` cada 2 s + `tools/stress_cpu.py`), todo en la misma máquina Ubuntu:

| Prueba | Resultado |
|---|---|
| Iniciar backend | ✅ responde en el puerto 8000 (`/api/health`, `/`, `/docs`) |
| Formas de arranque del README | ✅ `uvicorn backend.main:app`, `python -m backend.main`, `python backend/main.py` (también desde otra carpeta), `--port 9100`, `TELEMETRY_PORT=9200`, `scripts/run_backend.sh` |
| Ejecutar agente / recopila métricas | ✅ CPU, RAM, disco, red, SO, procesos, sockets y cgroups reales (`Ubuntu 24.04.5 LTS · kernel 6.18…`) |
| POST recibido | ✅ HTTP 201; 16 mediciones almacenadas en ~30 s |
| Agente arranca **antes** que el backend | ✅ lo detecta, encola 3 mediciones y al conectar las envía; log: `✗ Sin conexión…` → `✓ Conectado` |
| SQLite contiene los registros | ✅ consulta directa con `sqlite3`: tabla `metrics` con id, timestamp, hostname, cpu, ram, disco, rx, tx |
| Historial | ✅ `/api/metrics/history` devolvió 16 filas en orden cronológico |
| CPU > 85 % tres veces | ✅ con carga real el agente midió `100, 100, 100, 100, 100, 100` → **una sola alerta** `CPU_HIGH / critical` (sin duplicar pese a 6 mediciones seguidas) |
| CPU baja → contador reinicia | ✅ la medición siguiente (70 %) cerró la alerta (`resolved=1`, con `resolved_at`) |
| Reiniciar backend | ✅ tras matar y relanzar: 19 mediciones y la alerta siguen en la base; el agente se reconectó solo |

Medición intermedia del ciclo de carga (CPU % por medición): `0, 0, 8, 14, 2, 0, 12, 100, 100, 100, 100, 100, 100, 70, 1, 0`.

## 3. Dashboard (verificación de la lógica del frontend con jsdom)

Se ejecutó el `main.js` real contra el backend en vivo, simulando el DOM, en cuatro estados:

| Estado | Resultado observado |
|---|---|
| Backend activo, sin agente | ✅ insignia «Backend activo · puerto 8000», «Agente: sin datos», aviso explicativo, valores «—» (sin números inventados), tablas con mensaje vacío |
| Agente conectado | ✅ «Agente: vm» en verde; CPU/RAM/disco reales; SO y uptime; velocidad de red calculada; 12 procesos; sockets; cgroups; historial (10 filas); alertas (1 registrada, «RESUELTA»); gráficos con puntos del historial guardado + puntos en vivo |
| Agente detenido >20 s | ✅ insignia ámbar «sin señal», aviso «no envía datos desde hace 26 s», datos atenuados, última actualización conservada |
| Backend apagado | ✅ «Backend desconectado», aviso con el comando de arranque correcto |

Sin errores de JavaScript en ninguno de los estados.

Mejoras del index, verificadas durante una carga real de CPU: aviso rojo «1 alerta(s) activa(s)» con el mensaje de la alerta, franja con equipo/SO/uptime, estado del agente en la barra lateral, barra de CPU en rojo por encima de 85 % y gráfico del Dashboard recibiendo el historial más los puntos en vivo. Sigue pendiente ver el aspecto en un navegador real.

## 4. ⚠️ Lo que NO se pudo comprobar (verificar antes de la presentación)

* **Windows**: no se dispuso de un equipo Windows. El código usa solo librerías multiplataforma (`psutil`, `requests`, FastAPI) y rutas con `pathlib`/`os.sep` (disco `C:\`), y se incluyen `run_*.bat`, pero **no se ejecutó**.
* **Ubuntu → Windows por VirtualBox** (agente en la VM, backend en Windows) y **reenvío de puertos**: no se pudo montar VirtualBox. Las instrucciones del README (NAT `10.0.2.2`, puente, host-only, regla de firewall) siguen el comportamiento documentado de VirtualBox, pero **no están probadas aquí**. Prueba de 30 s sugerida: desde Ubuntu, `curl http://10.0.2.2:8000/api/health`.
* **Render visual en un navegador real**: no hay navegador con interfaz; no se vieron los gráficos de Chart.js ni los estilos de Tailwind (se cargan desde CDN y el sandbox no tiene acceso). Se verificó la lógica y el DOM, no la apariencia. Revisa el aspecto de las secciones nuevas (insignia del agente, tablas de historial y alertas, gráfico de red).
* **Python 3.14** (el que aparecía en la base de datos del integrante 2): no probado; se probó con 3.12.
* **Cgroups con límites**: en la VM de pruebas los cgroups no tenían límites, así que la vista mostró «Sin límite». Con límites (p. ej. Docker `--memory=512m --cpus=0.2`) debería mostrar los valores, pero no se ejecutó.
