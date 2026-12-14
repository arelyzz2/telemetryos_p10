# Alcance y pendientes

- Conservar las seis vistas HTML/JS del ZIP; el informe anterior menciona React/Vite/Axios/Recharts y debe actualizarse o migrarse si es requisito obligatorio.
- CPU >85 %, RAM >85 %, disco >90 %, tres muestras consecutivas por host; sin duplicados mientras la condición siga activa. El tipo CPU_HIGH y HTTP 201 del ZIP se conservan; /health se agrega como alias. El informe anterior usa CPU_SOSTENIDA y HTTP 200.
- Validar en Ubuntu Server y navegador Windows: SSH, servicios, seis vistas, carga real, recuperación, reinicio y desconexión. Capturar evidencias nuevas.
- Definir integración IHC y elegir Telegram o Slack; faltan credenciales y destino, no se han implementado notificaciones externas.
- Antes de producción: autenticación de lectura, TLS si se expone en red, gestión de usuarios, retención y respaldo SQLite, migración de bases antiguas, cola persistente e idempotencia, transacciones de ingestión y alertas, tratamiento de muestras retrasadas y pruebas de concurrencia. Usar un solo worker por ahora.
- El frontend todavía depende de Tailwind CDN; falta empaquetado completamente offline y validación visual/accesibilidad. No se ha realizado un rediseño integral.
