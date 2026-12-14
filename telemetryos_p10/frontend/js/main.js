(() => {
  // ---------------------------------------------------------------- helpers
  const $ = id => document.getElementById(id);
  const bind = (key, value) =>
    document.querySelectorAll(`[data-bind="${key}"]`).forEach(el => { el.textContent = value; });
  const bar = (key, pct) =>
    document.querySelectorAll(`[data-bar="${key}"]`).forEach(el => {
      el.style.width = `${Math.max(0, Math.min(100, pct || 0))}%`;
    });
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const clock = () => new Date().toLocaleTimeString('es-PE', { hour12: false });

  const fmtRate = bytesPerSec => {
    const kb = bytesPerSec / 1024;
    return kb >= 1024 ? `${(kb / 1024).toFixed(2)} MB/s` : `${kb.toFixed(1)} KB/s`;
  };
  const fmtUptime = s => {
    const d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60);
    return d ? `${d} d ${h} h` : h ? `${h} h ${m} min` : `${m} min`;
  };
  const loadLabel = cpu => cpu < 70 ? 'Carga normal' : cpu < 90 ? 'Carga alta' : 'Carga crítica';
  const apiPort = (() => { try { return new URL(API_BASE).port || '80'; } catch { return '—'; } })();

  const TITLES = {
    dashboard: ['Panel General de Telemetría y Monitoreo', 'Supervisión integrada en tiempo real de métricas del Kernel del SO'],
    telemetry: ['Servicio de Métricas de Telemetría', 'Captura, extracción y transmisión de datos del sistema vía JSON'],
    so:        ['Servicio de Monitoreo del SO', 'Supervisión de salud del sistema, hardware y tabla de procesos'],
    proc:      ['Filtro de Procesos e Inodos (/proc)', 'Inspección de PIDs y descriptores de archivo del sistema'],
    sockets:   ['Monitoreo de Sockets TCP & Red', 'Conexiones del puerto REST, sockets en escucha y tráfico de red'],
    cgroups:   ['Control de Cgroups y Memoria RAM', 'Límites de recursos impuestos por el kernel'],
  };

  // ------------------------------------------------------------------ estado
  const state = {
    view: 'dashboard', online: null, data: null, agent: null, host: null,
    lastTs: null, prevNet: null, peakRx: 1, peakTx: 1, rx: 0, tx: 0,
    procSearch: '', procStatus: '', failures: 0, agentConnected: null,
  };
  let reqChart, sysChart, netChart, dashChart;
  const THRESHOLD = 85;   // umbral de la regla principal de alertas (solo para dibujar la línea)
  const fmtDateTime = iso => {
    const d = new Date(iso);
    return isNaN(d) ? '—' : d.toLocaleString('es-PE', { hour12: false });
  };
  const fmtTime = iso => {
    const d = new Date(iso);
    return isNaN(d) ? '—' : d.toLocaleTimeString('es-PE', { hour12: false });
  };
  const fmtBytes = b => {
    if (b == null) return '—';
    const u = ['B', 'KB', 'MB', 'GB', 'TB']; let i = 0, v = b;
    while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
    return `${v.toFixed(i ? 1 : 0)} ${u[i]}`;
  };
  const fmtAge = s => s < 90 ? `${Math.round(s)} s` : s < 5400 ? `${Math.round(s / 60)} min` : `${(s / 3600).toFixed(1)} h`;

  // ------------------------------------------------------------ navegación
  function setView(name) {
    if (!TITLES[name]) name = 'dashboard';
    state.view = name;
    document.querySelectorAll('[data-view]').forEach(s => s.classList.toggle('hidden', s.dataset.view !== name));
    document.querySelectorAll('[data-nav]').forEach(b => b.classList.toggle('active', b.dataset.nav === name));
    $('mobile-nav').value = name;
    $('view-title').textContent = TITLES[name][0];
    $('view-subtitle').textContent = TITLES[name][1];
    if (location.hash !== `#${name}`) history.replaceState(null, '', `#${name}`);
    requestAnimationFrame(() => { reqChart.resize(); sysChart.resize(); netChart.resize(); dashChart.resize(); });
  }
  document.querySelectorAll('[data-nav]').forEach(b => b.addEventListener('click', () => setView(b.dataset.nav)));
  $('mobile-nav').addEventListener('change', e => setView(e.target.value));
  window.addEventListener('hashchange', () => setView(location.hash.slice(1)));

  // ------------------------------------------------------------ consola
  function logLine(msg, cls = '') {
    const box = $('console-log');
    const p = document.createElement('p');
    p.innerHTML = `<span class="t">[${clock()}]</span><span class="${cls}">${esc(msg)}</span>`;
    box.appendChild(p);
    while (box.children.length > 80) box.removeChild(box.firstChild);
    box.scrollTop = box.scrollHeight;
  }

  // ------------------------------------------------------------ estado de conexión
  function setOnline(online) {
    const changed = state.online !== online;
    state.online = online;
    const badge = $('status-badge');
    badge.className = `badge ${online ? 'badge-on' : 'badge-off'} self-start whitespace-nowrap`;
    $('status-text').textContent = online ? `Backend activo · puerto ${apiPort}` : 'Backend desconectado';
    $('offline-banner').classList.toggle('hidden', online);
    if (!online) setAgent(null, null);
    if (changed) {
      logLine(online ? `Conexión establecida con ${API_BASE}` : `Sin respuesta de ${API_BASE}`, online ? 'ok' : 'err');
    }
  }

  // Estado del agente: lo decide el backend según cuándo llegó la última medición.
  function setAgent(agent, hasData) {
    state.agent = agent;
    const badge = $('agent-badge'), banner = $('agent-banner');
    const connected = !!(agent && agent.connected);
    badge.className = `badge ${connected ? 'badge-on' : agent ? 'badge-warn' : 'badge-off'} self-start whitespace-nowrap`;
    $('sidebar-agent').textContent = connected ? `${agent.hostname} · enviando` : agent ? `${agent.hostname} · sin señal` : 'sin datos';
    $('agent-text').textContent = connected ? `Agente: ${agent.hostname}`
      : agent ? `Agente: ${agent.hostname} sin señal` : 'Agente: sin datos';
    bar('link', connected ? 100 : 0);
    bind('health', connected ? 'ONLINE' : agent ? 'SIN SEÑAL' : 'SIN AGENTE');
    document.querySelectorAll('[data-view] .big').forEach(el => el.classList.toggle('stale', !connected));

    if (!state.online) { banner.classList.add('hidden'); }
    else if (!agent) {
      banner.classList.remove('hidden');
      banner.innerHTML = '<p class="font-semibold">El backend está activo pero todavía no ha recibido datos de ningún agente.</p>' +
        '<p class="mt-1 text-amber-100/80">Inicia el agente apuntando a este servidor: <code class="font-mono bg-black/30 px-1.5 py-0.5 rounded">python agent/agent.py --server ' + esc(API_BASE) + '</code>. No se muestran datos inventados.</p>';
    } else if (!connected) {
      banner.classList.remove('hidden');
      banner.innerHTML = `<p class="font-semibold">El agente «${esc(agent.hostname)}» no envía datos desde hace ${fmtAge(agent.age_s)}.</p>` +
        '<p class="mt-1 text-amber-100/80">Se muestra su última medición conocida (atenuada). Revisa que el agente siga en ejecución y que la IP/puerto sean correctos.</p>';
    } else { banner.classList.add('hidden'); }

    if (state.agentConnected !== connected && (agent || state.agentConnected !== null)) {
      logLine(connected ? `Agente «${agent.hostname}» conectado` : (agent ? `Agente «${agent.hostname}» sin señal` : 'Sin agente'),
              connected ? 'ok' : 'err');
    }
    state.agentConnected = connected;
  }

  // ------------------------------------------------------------ tablas
  const statusTag = s => `<span class="tag tag-${esc(s)}">${esc(s)}</span>`;

  function renderProcTable(target, limit) {
    const body = document.querySelector(`[data-table="${target}"]`);
    const d = state.data;
    if (!d || !Array.isArray(d.processes)) {
      body.innerHTML = '<tr><td colspan="5" class="empty">Sin datos de procesos todavía.</td></tr>';
      return 0;
    }
    const q = state.procSearch.trim().toLowerCase();
    let list = d.processes;
    if (target === 'proc') {
      list = list.filter(p =>
        (!q || p.name.toLowerCase().includes(q) || String(p.pid).includes(q)) &&
        (!state.procStatus || p.status === state.procStatus));
    }
    if (limit) list = list.slice(0, limit);
    const fdWord = d.fd_kind === 'handles' ? 'handles' : 'archivos abiertos';
    body.innerHTML = list.length ? list.map(p => `
      <tr>
        <td class="mono pid">#${esc(p.pid)}</td>
        <td class="name">${esc(p.name)}</td>
        <td>${statusTag(p.status)}</td>
        <td class="text-slate-400">${p.fds == null ? '—' : `${esc(p.fds)} ${fdWord}`}</td>
        <td class="mono text-slate-200">${esc(p.ram_mb)} MB</td>
      </tr>`).join('') : '<tr><td colspan="5" class="empty">Ningún proceso coincide con el filtro.</td></tr>';
    return list.length;
  }

  function renderSockets(d) {
    const body = document.querySelector('[data-table="sockets"]');
    const list = d.sockets?.listening || [];
    body.innerHTML = list.length ? list.map(s => `
      <tr>
        <td class="mono pid">${esc(s.port)}</td>
        <td class="mono">${esc(s.address)}</td>
        <td>${statusTag('LISTEN')} <span class="text-slate-400 ml-1">${esc(s.proto)}</span></td>
        <td class="mono">${s.pid ? '#' + esc(s.pid) : '—'}</td>
        <td class="name">${esc(s.process || '—')}</td>
      </tr>`).join('') : '<tr><td colspan="5" class="empty">No hay permisos para listar sockets (ejecuta el backend como administrador).</td></tr>';
  }

  const sevLabel = { critical: 'CRÍTICA', warning: 'AVISO' };
  const typeLabel = { CPU_HIGH: 'CPU alta', MEMORY_HIGH: 'RAM alta', DISK_HIGH: 'Disco alto' };

  function renderAlerts(list) {
    const rowFor = a => `
      <tr>
        <td class="mono">${esc(fmtDateTime(a.timestamp))}</td>
        <td class="name">${esc(a.hostname || '—')}</td>
        <td>${esc(typeLabel[a.type] || a.type)}</td>
        <td><span class="tag tag-${esc(a.severity)}">${esc(sevLabel[a.severity] || a.severity)}</span></td>
        <td class="msg">${esc(a.message)}</td>
        <td>${statusTag(a.resolved ? 'RESUELTA' : 'ACTIVA')}</td>
      </tr>`;
    const empty = '<tr><td colspan="6" class="empty">Sin alertas: ninguna medición ha superado las reglas configuradas.</td></tr>';
    const active = list.filter(a => !a.resolved).length;
    document.querySelector('[data-table="alerts"]').innerHTML = list.length ? list.map(rowFor).join('') : empty;
    document.querySelector('[data-table="alerts-short"]').innerHTML = list.length ? list.slice(0, 5).map(rowFor).join('') : empty;
    bind('alerts-pill', `${active} activas · ${list.length} registradas`);
    const ban = $('alert-banner'), act = list.filter(a => !a.resolved);
    ban.classList.toggle('hidden', !act.length);
    if (act.length) ban.innerHTML = `<p class="font-semibold">⚠ ${act.length} alerta(s) activa(s)</p><p class="mt-1 text-rose-100/80">${esc(act[0].message)} · ${esc(fmtDateTime(act[0].timestamp))}</p>`;
  }

  function renderHistoryTable(rows) {
    const body = document.querySelector('[data-table="history"]');
    const list = rows.slice(-HISTORY_ROWS).reverse();
    body.innerHTML = list.length ? list.map(r => `
      <tr>
        <td class="mono pid">${esc(r.id)}</td>
        <td class="mono">${esc(fmtDateTime(r.timestamp))}</td>
        <td class="name">${esc(r.hostname)}</td>
        <td class="mono ${r.cpu_percent > 85 ? 'text-rose-400' : ''}">${r.cpu_percent.toFixed(1)}%</td>
        <td class="mono">${r.memory_percent.toFixed(1)}%</td>
        <td class="mono">${r.disk_percent.toFixed(1)}%</td>
        <td class="mono">${fmtBytes(r.network_rx_bytes)}</td>
        <td class="mono">${fmtBytes(r.network_tx_bytes)}</td>
      </tr>`).join('') : '<tr><td colspan="8" class="empty">Aún no hay mediciones almacenadas.</td></tr>';
    bind('history-pill', `últimas ${list.length} mediciones`);
  }

  // Alertas e historial vienen de SQLite (persisten aunque se reinicie el backend)
  async function refreshLists() {
    try {
      const [alerts, hist] = await Promise.all([fetchAlerts(30, state.host), fetchHistory(HISTORY_ROWS, state.host)]);
      renderAlerts(alerts.data || []);
      renderHistoryTable(hist.data || []);
    } catch (err) { /* el estado de conexión lo gestiona tick() */ }
  }

  // Carga el historial guardado para pintar los gráficos con datos anteriores
  async function loadHistoryIntoCharts() {
    try {
      const hist = await fetchHistory(HISTORY_POINTS, state.host);
      const rows = hist.data || [];
      rows.forEach((r, i) => {
        const label = fmtTime(r.timestamp);
        pushPoint(sysChart, label, [r.cpu_percent, r.memory_percent], HISTORY_POINTS);
        pushPoint(dashChart, label, [r.cpu_percent, r.memory_percent, THRESHOLD], HISTORY_POINTS);
        let rx = 0, tx = 0;
        if (i > 0) {
          const dt = (new Date(r.timestamp) - new Date(rows[i - 1].timestamp)) / 1000;
          if (dt > 0) {
            rx = Math.max(0, (r.network_rx_bytes - rows[i - 1].network_rx_bytes) / dt / 1024);
            tx = Math.max(0, (r.network_tx_bytes - rows[i - 1].network_tx_bytes) / dt / 1024);
          }
        }
        pushPoint(netChart, label, [rx, tx], HISTORY_POINTS);
      });
      if (rows.length) {
        const last = rows[rows.length - 1];
        state.lastTs = last.timestamp;
        state.prevNet = { t: new Date(last.timestamp).getTime(), rx: last.network_rx_bytes, tx: last.network_tx_bytes };
      }
      renderHistoryTable(rows);
    } catch (err) { /* sin historial todavía */ }
  }

  // ------------------------------------------------------------ cgroups
  function renderCgroups(d) {
    const cg = d.cgroup || { available: false, reason: 'El agente no reporta cgroups.' };
    const note = $('cgroup-note');
    note.classList.toggle('hidden', cg.available);
    if (!cg.available) {
      note.textContent = `${cg.reason} Se muestran solo los datos reales de RAM del equipo.`;
      bind('cg-ram', 'No disponible'); bind('cg-ram-sub', 'Requiere Linux con cgroups'); bar('cg-ram', 0);
      bind('cg-cpu', 'No disponible'); bind('cg-cpu-sub', 'Requiere Linux con cgroups'); bar('cg-cpu', 0);
      return;
    }
    const hostMb = (d.memory_total_gb || 0) * 1024;
    const cur = cg.ram_current_mb;
    if (cg.ram_limit_mb) {
      bind('cg-ram', `${Math.round(cg.ram_limit_mb)} MB`);
      bind('cg-ram-sub', `Consumo actual: ${cur ?? '—'} MB`);
      bar('cg-ram', cur != null ? cur / cg.ram_limit_mb * 100 : 0);
    } else {
      bind('cg-ram', 'Sin límite');
      bind('cg-ram-sub', `Consumo actual: ${cur ?? '—'} MB (tope = RAM del equipo)`);
      bar('cg-ram', cur != null && hostMb ? cur / hostMb * 100 : 0);
    }
    const cpu = cg.cpu_current_percent;
    if (cg.cpu_limit_percent) {
      bind('cg-cpu', `${cg.cpu_limit_percent}% Máx`);
      bind('cg-cpu-sub', `Uso actual: ${cpu ?? '…'}%`);
      bar('cg-cpu', cpu != null ? cpu / cg.cpu_limit_percent * 100 : 0);
    } else {
      bind('cg-cpu', 'Sin límite');
      bind('cg-cpu-sub', `Uso actual: ${cpu ?? '…'}% de un núcleo`);
      bar('cg-cpu', cpu != null ? cpu / ((d.cpu_count || 1) * 100) * 100 : 0);
    }
  }

  // ------------------------------------------------------------ render principal
  // d = última instantánea del agente. Solo se añaden puntos a los gráficos cuando llega una
  // medición NUEVA (el agente envía cada N segundos; el panel consulta con más frecuencia).
  function render(d, agent, body) {
    const isNew = d.timestamp !== state.lastTs;
    state.data = d;
    state.host = d.hostname;
    const ts = new Date(d.timestamp).getTime();

    if (isNew && state.prevNet) {
      const dt = (ts - state.prevNet.t) / 1000;
      if (dt > 0) {
        state.rx = Math.max(0, (d.network_rx_bytes - state.prevNet.rx) / dt);
        state.tx = Math.max(0, (d.network_tx_bytes - state.prevNet.tx) / dt);
        state.peakRx = Math.max(state.peakRx, state.rx);
        state.peakTx = Math.max(state.peakTx, state.tx);
      }
    }
    if (isNew) state.prevNet = { t: ts, rx: d.network_rx_bytes, tx: d.network_tx_bytes };

    bind('last-update', fmtDateTime(d.received_at || d.timestamp));
    bind('host', d.hostname);
    document.querySelectorAll('[data-bar="cpu"]').forEach(el => el.classList.toggle('bar-danger', d.cpu_percent > THRESHOLD));

    // CPU
    bind('cpu', d.cpu_percent.toFixed(1));
    bar('cpu', d.cpu_percent);
    bind('cpu-sub', `${loadLabel(d.cpu_percent)} · ${d.cpu_count ?? '?'} núcleos lógicos · ${d.hostname}`);

    // RAM
    if (d.memory_used_gb != null && d.memory_total_gb) {
      bind('ram', d.memory_used_gb.toFixed(1)); bind('ram-unit', 'GB');
      bind('ram-sub', `${Math.round(d.memory_percent)}% de ${d.memory_total_gb.toFixed(1)} GB utilizados`);
    } else {
      bind('ram', d.memory_percent.toFixed(1)); bind('ram-unit', '%');
      bind('ram-sub', 'Memoria en uso');
    }
    bar('ram', d.memory_percent);

    // Disco
    bind('disk', d.disk_percent.toFixed(1)); bar('disk', d.disk_percent);
    bind('disk-sub', d.disk_percent < 85 ? 'Espacio saludable en disco principal' : 'Poco espacio libre en disco');

    // Red / telemetría
    bind('port', apiPort);
    bind('net-sub', `↓ ${fmtRate(state.rx)} ↑ ${fmtRate(state.tx)} · total ↓ ${fmtBytes(d.network_rx_bytes)} ↑ ${fmtBytes(d.network_tx_bytes)}`);
    bind('rx', fmtRate(state.rx)); bar('rx', state.rx / state.peakRx * 100);
    bind('tx', fmtRate(state.tx)); bar('tx', state.tx / state.peakTx * 100);
    const req = body.server?.req_per_sec ?? 0;
    bind('req', req.toFixed(1)); bar('req', req * 20);
    bind('latency', body._latencyMs);

    // Sistema
    bind('health', agent?.connected ? 'ONLINE' : 'SIN SEÑAL');
    bind('os', d.os || '—');
    bind('uptime', d.uptime_s != null ? fmtUptime(d.uptime_s) : '—');

    // Sockets
    renderSockets(d);
    const counts = d.sockets?.counts || {};
    const est = counts.ESTABLISHED || 0;
    const total = Object.values(counts).reduce((a, b) => a + b, 0);
    bind('est', est); bar('est', total ? est / total * 100 : 0);
    bind('conn-sub', total ? `${total} conexiones totales · ${counts.LISTEN || 0} en escucha` : 'El agente no informó conexiones (¿sin permisos?)');

    // Procesos
    const hasProcs = Array.isArray(d.processes);
    const shownSo = renderProcTable('so', 6);
    renderProcTable('proc');
    const procs = d.processes?.length || 0;
    bind('proc-pill', hasProcs ? `${shownSo} de ${d.process_count ?? procs} procesos` : 'El agente no envía procesos');
    bind('proc-shown', procs); bind('proc-total', d.process_count ?? procs);

    renderCgroups(d);

    // Gráficos y consola
    pushPoint(reqChart, clock(), [req], HISTORY_POINTS);
    if (isNew) {
      state.lastTs = d.timestamp;
      const label = fmtTime(d.timestamp);
      pushPoint(sysChart, label, [d.cpu_percent, d.memory_percent], HISTORY_POINTS);
      pushPoint(dashChart, label, [d.cpu_percent, d.memory_percent, THRESHOLD], HISTORY_POINTS);
      pushPoint(netChart, label, [state.rx / 1024, state.tx / 1024], HISTORY_POINTS);
      logLine(`Medición de ${d.hostname} · CPU ${d.cpu_percent.toFixed(1)}% · RAM ${d.memory_percent.toFixed(1)}% · Disco ${d.disk_percent.toFixed(1)}%`, 'ok');
      refreshLists();
    }
  }

  function renderEmpty() {
    bind('last-update', '—');
    bind('health', 'SIN AGENTE');
    ['cpu', 'ram', 'disk'].forEach(k => { bind(k, '—'); bar(k, 0); });
    bind('cpu-sub', 'Esperando datos del agente…'); bind('ram-sub', 'Esperando datos del agente…');
    bind('disk-sub', 'Esperando datos del agente…'); bind('net-sub', 'Esperando datos del agente…');
    renderProcTable('so', 6); renderProcTable('proc'); renderSockets({});
    bind('proc-pill', '—');
    renderCgroups({});
  }

  // ------------------------------------------------------------ bucle de consulta
  async function tick() {
    try {
      const body = await fetchMetrics();
      state.failures = 0;
      setOnline(true);
      setAgent(body.agent, !!body.data);
      if (body.data) render(body.data, body.agent, body);
      else renderEmpty();
    } catch (err) {
      state.failures++;
      setOnline(false);
      if (state.failures === 1) logLine(`Error al consultar la API: ${err.message}`, 'err');
    } finally {
      setTimeout(tick, POLL_MS);
    }
  }

  // ------------------------------------------------------------ arranque
  $('proc-search').addEventListener('input', e => { state.procSearch = e.target.value; renderProcTable('proc'); });
  $('proc-status').addEventListener('change', e => { state.procStatus = e.target.value; renderProcTable('proc'); });

  document.addEventListener('DOMContentLoaded', () => {
    $('api-url').textContent = API_BASE;
    $('sidebar-api').textContent = API_BASE;
    reqChart = createAreaChart('reqChart', [{ label: 'req/s', color: '#06b6d4' }], { suggestedMax: 2, precision: 1 });
    sysChart = createAreaChart('sysChart', [
      { label: 'CPU %', color: '#38bdf8' },
      { label: 'RAM %', color: '#a78bfa' },
    ], { yMax: 100 });
    dashChart = createAreaChart('dashChart', [
      { label: 'CPU %', color: '#38bdf8' },
      { label: 'RAM %', color: '#a78bfa' },
      { label: 'Umbral 85 %', color: '#f43f5e' },
    ], { yMax: 100 });
    const th = dashChart.data.datasets[2];
    th.fill = false; th.pointRadius = 0; th.borderDash = [6, 6]; th.borderWidth = 1.5; th.tension = 0;
    netChart = createAreaChart('netChart', [
      { label: 'Recibido KB/s', color: '#34d399' },
      { label: 'Enviado KB/s', color: '#f472b6' },
    ], { suggestedMax: 10, precision: 1 });
    setView(location.hash.slice(1));
    logLine(`Iniciando telemetría contra ${API_BASE}`);
    // primero se conoce el equipo del agente y luego se carga su historial guardado
    fetchMetrics().then(b => { state.host = b.data?.hostname || null; }).catch(() => {})
      .then(loadHistoryIntoCharts).then(refreshLists).finally(tick);
    setInterval(refreshLists, SLOW_POLL_MS);
  });
})();
