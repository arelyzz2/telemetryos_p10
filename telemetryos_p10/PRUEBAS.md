# Validación 2.1.0

Entorno de revisión: Debian 13, Python 3.13.5. Suite pytest: 27 aprobadas, 0 fallidas. JavaScript api.js y main.js: sintaxis validada con Node. Las 24 pruebas originales pasaban antes de los cambios; se actualizó una expectativa por la activación deliberada de RAM/disco y se agregaron tres pruebas.

No se ha validado visualmente el navegador ni ejecutado systemd en la VM Ubuntu del equipo. Las evidencias anteriores se conservan separadas en PRUEBAS_VERSION_ANTERIOR.md y no certifican esta versión.
Prueba HTTP real: agente --once, /health y HTML principal respondieron correctamente.
