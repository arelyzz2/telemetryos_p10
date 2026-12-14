// Cliente de la API REST de TelemetryOS. Todas las respuestas llevan {status, data, ...}.
async function apiGet(path) {
  const t0 = performance.now();
  const response = await fetch(`${API_BASE}${path}`, { cache: 'no-store', signal: AbortSignal.timeout(8000) });
  let body = null;
  try { body = await response.json(); } catch { /* respuesta no JSON */ }
  if (!response.ok) throw new Error(body?.detail || `HTTP ${response.status}`);
  body._latencyMs = Math.round(performance.now() - t0);
  return body;
}

// Métricas actuales = última instantánea enviada por el agente (+ estado del agente).
const fetchMetrics = () => apiGet('/api/metrics');
const hostQuery = host => (host ? `&hostname=${encodeURIComponent(host)}` : '');
const fetchHistory = (limit = HISTORY_POINTS, host = null) => apiGet(`/api/metrics/history?limit=${limit}${hostQuery(host)}`);
const fetchAlerts = (limit = 30, host = null) => apiGet(`/api/alerts?limit=${limit}${hostQuery(host)}`);
const fetchHealth = () => apiGet('/api/health');
