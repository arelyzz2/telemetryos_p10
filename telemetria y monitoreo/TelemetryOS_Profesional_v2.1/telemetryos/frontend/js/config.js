// Dirección del backend. Por defecto es el mismo servidor que sirve esta página.
// Se puede cambiar sin editar código: index.html?api=http://IP:PUERTO
const API_BASE = (new URLSearchParams(location.search).get('api')
  || (location.protocol.startsWith('http') ? location.origin : 'http://127.0.0.1:8000')).replace(/\/$/, '');
const POLL_MS = 2000;           // cada cuánto se consultan las métricas actuales
const SLOW_POLL_MS = 5000;      // alertas e historial
const HISTORY_POINTS = 60;      // puntos visibles en los gráficos
const HISTORY_ROWS = 15;        // filas de la tabla de historial
