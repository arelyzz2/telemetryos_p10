// Gráficos de área con el estilo de TelemetryOS (Chart.js 4).
const GRID = '#1a2438';
const TICK = '#94a3b8';

function createAreaChart(canvasId, series, { yMax, yMin = 0, suggestedMax, precision = 0 } = {}) {
  const ctx = document.getElementById(canvasId).getContext('2d');

  const datasets = series.map(s => {
    const grad = ctx.createLinearGradient(0, 0, 0, 380);
    grad.addColorStop(0, s.color + '55');
    grad.addColorStop(1, s.color + '05');
    return {
      label: s.label,
      data: [],
      borderColor: s.color,
      backgroundColor: grad,
      fill: true,
      tension: 0.4,
      borderWidth: 2.5,
      pointRadius: 3,
      pointBackgroundColor: '#111a2c',
      pointBorderColor: s.color,
      pointBorderWidth: 1.5,
    };
  });

  return new Chart(ctx, {
    type: 'line',
    data: { labels: [], datasets },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: { display: series.length > 1, labels: { color: TICK, usePointStyle: true, boxWidth: 8 } },
        tooltip: { backgroundColor: '#0b101d', borderColor: '#263353', borderWidth: 1, titleColor: '#e2e8f0', bodyColor: '#cbd5e1' },
      },
      scales: {
        x: { grid: { color: GRID }, ticks: { color: TICK, maxTicksLimit: 6, maxRotation: 0 } },
        y: {
          min: yMin, max: yMax, suggestedMax,
          grid: { color: GRID },
          ticks: { color: TICK, precision },
        },
      },
    },
  });
}

// Añade un punto a cada serie y descarta los más antiguos.
function pushPoint(chart, label, values, maxPoints) {
  chart.data.labels.push(label);
  values.forEach((v, i) => chart.data.datasets[i].data.push(v));
  while (chart.data.labels.length > maxPoints) {
    chart.data.labels.shift();
    chart.data.datasets.forEach(d => d.data.shift());
  }
  chart.update('none');
}
