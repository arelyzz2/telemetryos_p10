# Ubuntu Server + Windows por SSH

Extraer el ZIP en el directorio personal, de modo que exista ~/telemetryos.

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip unzip
cd ~/telemetryos
bash scripts/setup.sh
bash scripts/run_backend.sh
```

En otra terminal SSH: `cd ~/telemetryos && bash scripts/run_agent.sh`.
En Windows, usar el reenvío de puertos de VS Code Remote SSH (panel Ports, Forward a Port, 8000), o ejecutar `ssh -N -L 8000:127.0.0.1:8000 usuario@IP_UBUNTU` usando los parámetros SSH que ya funcionan. Abrir http://localhost:8000 y http://localhost:8000/docs. No hace falta abrir el puerto 8000 a la red.

## Servicios persistentes (opcional, no probado en la VM)

Detener los procesos manuales primero. Desde ~/telemetryos:

```bash
mkdir -p ~/.config/systemd/user
cp deploy/systemd/*.service ~/.config/systemd/user/
cp -n .env.example .env
chmod 600 .env
systemctl --user daemon-reload
systemctl --user enable --now telemetryos-backend telemetryos-agent
systemctl --user status telemetryos-backend telemetryos-agent
journalctl --user -u telemetryos-agent -f
```

Para mantenerlos tras cerrar sesión, el administrador puede ejecutar `sudo loginctl enable-linger "$USER"`. Las unidades usan el usuario normal y requieren la ruta ~/telemetryos. Para detener: `systemctl --user disable --now telemetryos-agent telemetryos-backend`.

## Pruebas

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
curl http://127.0.0.1:8000/health
curl http://127.0.0.1:8000/api/metrics/latest
```

En una VM de laboratorio, con agente activo: `.venv/bin/python tools/stress_cpu.py 40`. Observar alerta y recuperación. No ejecutar carga en un servidor de producción.

El dashboard requiere acceso a CDN Tailwind y opcionalmente Google Fonts desde el navegador; Chart.js está incluido. La clave API opcional protege escrituras, no lecturas. No publicar directamente en Internet. Para ejecución manual, exportar las variables de entorno en ambas terminales si se usa una clave; el archivo .env se lee automáticamente solo por las unidades systemd.
