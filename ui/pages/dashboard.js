/*
  CARBON PULSE v0.2 • dashboard.js
  Página inicial: cards de CPU, RAM, GPU, disco, rede, bateria, temperatura e
  uptime a partir de /api/system, com gráfico em canvas. Sem dado real, o card
  mostra "Não disponível" — nunca um número inventado. O polling e o desenho
  pausam quando a aba está oculta ou o gráfico sai da tela.

  Visual (A6): ícones SVG monocromáticos, medidores com mini-histórico por
  cartão e gráfico com curvas suaves. Os estilos são injetados por esta página
  (id "cp-dashboard-style") e escopados em .dashboard; só transform/opacity se
  movem e os modos de movimento/Super Low-End são respeitados.
*/
(() => {
  'use strict';

  const CP = window.CP;
  if (!CP || typeof CP.registerPage !== 'function') {
    console.warn('Carbon Pulse: shell não carregado; dashboard ignorado.');
    return;
  }

  const POLL_MS = 5000;
  const POLL_LOW_END_MS = 10000;
  const MAX_SAMPLES = 60;
  const SPARK_BARS = 14;
  const REQUEST_TIMEOUT_MS = 12000;

  const CARDS = [
    { id: 'cpu', label: 'dash.cpu', icon: 'cpu' },
    { id: 'ram', label: 'dash.ram', icon: 'ram' },
    { id: 'gpu', label: 'dash.gpu', icon: 'gpu' },
    { id: 'disk', label: 'dash.disk', icon: 'disk' },
    { id: 'network', label: 'dash.network', icon: 'network' },
    { id: 'battery', label: 'dash.battery', icon: 'battery' },
    { id: 'temperature', label: 'dash.temperature', icon: 'temperature' },
    { id: 'uptime', label: 'dash.uptime', icon: 'uptime' }
  ];

  CP.registerPage({
    id: 'dashboard',
    titulo: 'Visão geral',
    tituloKey: 'dash.title',
    icone: '◎',
    render
  });

  /* ---------- helpers de DOM ---------- */

  function el(tag, attrs, ...children) {
    const node = document.createElement(tag);
    if (attrs) {
      for (const key of Object.keys(attrs)) {
        const value = attrs[key];
        if (key === 'text') {
          node.textContent = String(value);
          continue;
        }
        if (value === false || value === null || value === undefined) continue;
        node.setAttribute(key, value === true ? '' : String(value));
      }
    }
    for (const child of children) {
      if (child === null || child === undefined) continue;
      node.appendChild(child instanceof Node ? child : document.createTextNode(String(child)));
    }
    return node;
  }

  /* ---------- ícones (SVG monocromático, traço único) ---------- */

  const SVG_NS = 'http://www.w3.org/2000/svg';

  const ICON_SHAPES = {
    cpu: [
      ['rect', { x: 6.5, y: 6.5, width: 11, height: 11, rx: 2 }],
      ['rect', { x: 10, y: 10, width: 4, height: 4, rx: .75 }],
      ['path', { d: 'M9.5 6.5v-3M12 6.5v-3M14.5 6.5v-3M9.5 17.5v3M12 17.5v3M14.5 17.5v3M6.5 9.5h-3M6.5 12h-3M6.5 14.5h-3M17.5 9.5h3M17.5 12h3M17.5 14.5h3' }]
    ],
    ram: [
      ['rect', { x: 3, y: 7.5, width: 18, height: 10, rx: 2 }],
      ['path', { d: 'M6.5 17.5v3M10 17.5v3M14 17.5v3M17.5 17.5v3' }],
      ['path', { d: 'M7.5 11v3M12 11v3M16.5 11v3' }]
    ],
    gpu: [
      ['rect', { x: 2.5, y: 6, width: 19, height: 12, rx: 2 }],
      ['circle', { cx: 8.5, cy: 12, r: 2.5 }],
      ['path', { d: 'M14 9.5h4.5M14 12h4.5M14 14.5h3M6 18v2.5M18 18v2.5' }]
    ],
    disk: [
      ['ellipse', { cx: 12, cy: 6.5, rx: 6.5, ry: 2.8 }],
      ['path', { d: 'M5.5 6.5v11c0 1.55 2.9 2.8 6.5 2.8s6.5-1.25 6.5-2.8v-11' }],
      ['path', { d: 'M5.5 12c0 1.55 2.9 2.8 6.5 2.8s6.5-1.25 6.5-2.8' }]
    ],
    network: [
      ['path', { d: 'M8 19V5M8 5l-3 3M8 5l3 3' }],
      ['path', { d: 'M16 5v14M16 19l-3-3M16 19l3-3' }]
    ],
    battery: [
      ['rect', { x: 2.5, y: 8, width: 17, height: 8, rx: 2 }],
      ['path', { d: 'M21.5 11v2' }]
    ],
    temperature: [
      ['path', { d: 'M14 14.75V5a2 2 0 0 0-4 0v9.75a4 4 0 1 0 4 0Z' }],
      ['path', { d: 'M12 9v6.5' }]
    ],
    uptime: [
      ['circle', { cx: 12, cy: 12, r: 8 }],
      ['path', { d: 'M12 7.5V12l3 1.8' }]
    ]
  };

  function svgIcon(name) {
    const svg = document.createElementNS(SVG_NS, 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('fill', 'none');
    svg.setAttribute('stroke', 'currentColor');
    svg.setAttribute('stroke-width', '1.6');
    svg.setAttribute('stroke-linecap', 'round');
    svg.setAttribute('stroke-linejoin', 'round');
    svg.setAttribute('aria-hidden', 'true');
    svg.setAttribute('focusable', 'false');
    for (const shape of ICON_SHAPES[name] || []) {
      const node = document.createElementNS(SVG_NS, shape[0]);
      const attrs = shape[1];
      for (const key of Object.keys(attrs)) node.setAttribute(key, attrs[key]);
      svg.appendChild(node);
    }
    return svg;
  }

  /* ---------- estilos da página ---------- */

  const STYLE_ID = 'cp-dashboard-style';

  function injectStyles() {
    if (document.getElementById(STYLE_ID)) return;
    const style = document.createElement('style');
    style.id = STYLE_ID;
    style.textContent = `
.dashboard {
  --dash-red: var(--neon, #ff2740);
  --dash-metal: var(--metal, #b7bac2);
  --dash-line: var(--line, rgba(255, 255, 255, .085));
}

/* ---------- cartões ---------- */
.dashboard .stat-card {
  position: relative;
  gap: 9px;
  min-height: 138px;
  padding: 14px 15px 15px;
  overflow: hidden;
  background:
    radial-gradient(130% 100% at 100% 0%, rgba(255, 39, 64, .08), transparent 58%),
    var(--panel);
  animation: dash-rise var(--dur-slow) var(--ease) backwards;
}

.dashboard .stats-grid > .stat-card:nth-child(2) { animation-delay: 28ms; }
.dashboard .stats-grid > .stat-card:nth-child(3) { animation-delay: 56ms; }
.dashboard .stats-grid > .stat-card:nth-child(4) { animation-delay: 84ms; }
.dashboard .stats-grid > .stat-card:nth-child(5) { animation-delay: 112ms; }
.dashboard .stats-grid > .stat-card:nth-child(6) { animation-delay: 140ms; }
.dashboard .stats-grid > .stat-card:nth-child(7) { animation-delay: 168ms; }
.dashboard .stats-grid > .stat-card:nth-child(8) { animation-delay: 196ms; }

@keyframes dash-rise {
  from { opacity: 0; transform: translateY(7px); }
  to { opacity: 1; transform: translateY(0); }
}

.dashboard .stat-card::before {
  content: '';
  position: absolute;
  inset: 0 14px auto;
  height: 1px;
  background: linear-gradient(90deg, transparent, rgba(255, 39, 64, .58), transparent);
  opacity: .35;
  transition: opacity var(--dur) var(--ease);
}

@media (hover: hover) {
  .dashboard .stat-card:hover::before { opacity: 1; }
}

.dashboard .stat-card:not(.has-meter)::after {
  content: '';
  margin-top: auto;
  height: 1px;
  background: linear-gradient(90deg, var(--dash-line), transparent 85%);
}

.dashboard .stat-head {
  align-items: center;
  gap: 9px;
}

.dashboard .stat-icon {
  display: inline-grid;
  flex: 0 0 auto;
  place-items: center;
  width: 27px;
  height: 27px;
  border: 1px solid var(--dash-line);
  border-radius: 8px;
  background: rgba(255, 255, 255, .035);
  color: var(--dash-metal);
}

.dashboard .stat-icon svg {
  display: block;
  width: 15px;
  height: 15px;
}

.dashboard .stat-label {
  min-width: 0;
  overflow: hidden;
  color: var(--muted);
  font-size: 10.5px;
  letter-spacing: .13em;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.dashboard .stat-value {
  font-size: 26px;
  font-variant-numeric: tabular-nums;
}

.dashboard .stat-value.is-compact { font-size: 14.5px; }

.dashboard .stat-value.is-empty { font-size: 14px; }

.dashboard .stat-detail { font-size: 11.5px; }

.dashboard .stat-bar {
  position: relative;
  height: 5px;
  border-radius: 999px;
  background:
    repeating-linear-gradient(90deg, transparent 0 calc(10% - 1px), rgba(255, 255, 255, .16) calc(10% - 1px) 10%),
    rgba(255, 255, 255, .05);
}

.dashboard .stat-bar > i {
  position: relative;
  border-radius: inherit;
  background: linear-gradient(90deg, var(--blood), var(--dash-red) 82%, #ff97a2);
  box-shadow: 0 0 12px rgba(255, 39, 64, .32);
}

.dashboard .stat-bar > i::after {
  content: '';
  position: absolute;
  inset: 0;
  border-radius: inherit;
  background: linear-gradient(180deg, rgba(255, 255, 255, .3), transparent 62%);
}

.dashboard .stat-spark {
  display: inline-flex;
  align-items: flex-end;
  gap: 2px;
  height: 16px;
  margin-left: auto;
}

.dashboard .stat-spark i {
  display: block;
  width: 2px;
  height: 100%;
  border-radius: 2px;
  background: linear-gradient(180deg, var(--dash-red), rgba(255, 39, 64, .22));
  opacity: .18;
  transform: scaleY(.12);
  transform-origin: center bottom;
  transition: transform var(--dur) var(--ease), opacity var(--dur) var(--ease);
}

/* ---------- gráfico ---------- */
.dashboard .chart-panel {
  overflow: hidden;
  background:
    radial-gradient(120% 90% at 0% 0%, rgba(255, 39, 64, .06), transparent 55%),
    var(--panel);
}

.dashboard .chart-head { align-items: center; }

.dashboard .chart-legend { gap: 10px; }

.dashboard .legend-item {
  padding: 3px 8px;
  border: 1px solid var(--dash-line);
  border-radius: 999px;
  background: rgba(255, 255, 255, .025);
  font-size: 11px;
}

.dashboard .legend-swatch {
  width: 7px;
  height: 7px;
  border-radius: 999px;
}

.dashboard .legend-swatch[data-series="cpu"] {
  background: var(--dash-red);
  box-shadow: 0 0 8px rgba(255, 39, 64, .65);
}

.dashboard .legend-swatch[data-series="ram"] {
  background: var(--dash-metal);
  box-shadow: 0 0 8px rgba(183, 186, 194, .35);
}

.dashboard .legend-value {
  color: var(--text);
  font-family: var(--font-mono);
  font-size: 10.5px;
  font-variant-numeric: tabular-nums;
}

.dashboard .chart-canvas-wrap {
  overflow: hidden;
  margin-top: 14px;
  border: 1px solid var(--dash-line);
  border-radius: 12px;
  background:
    linear-gradient(180deg, rgba(255, 39, 64, .04), transparent 42%),
    rgba(0, 0, 0, .26);
}

.dashboard .chart-canvas {
  border-radius: 0;
  background: transparent;
}

.dashboard .chart-hint {
  display: flex;
  align-items: center;
  gap: 7px;
  margin-top: 11px;
  font-size: 10.5px;
  letter-spacing: .02em;
}

.dashboard .chart-hint::before {
  content: '';
  flex: 0 0 auto;
  width: 14px;
  height: 1px;
  background: linear-gradient(90deg, var(--dash-red), transparent);
  opacity: .8;
}

/* ---------- movimento e modo econômico ---------- */
body.motion-off .dashboard .stat-card { animation: none; }

body.motion-off .dashboard .stat-card::before,
body.motion-off .dashboard .stat-spark i,
body.motion-off .dashboard .stat-bar > i {
  transition: none;
}

body.super-low-end .dashboard .stat-card {
  animation: none;
  background: var(--panel-solid);
}

body.super-low-end .dashboard .stat-card::before { display: none; }

body.super-low-end .dashboard .stat-bar { background: rgba(255, 255, 255, .06); }

body.super-low-end .dashboard .stat-bar > i {
  background: var(--dash-red);
  box-shadow: none;
}

body.super-low-end .dashboard .stat-bar > i::after { display: none; }

body.super-low-end .dashboard .stat-spark i {
  background: var(--dash-red);
  transition: none;
}

body.super-low-end .dashboard .chart-panel { background: var(--panel-solid); }

body.super-low-end .dashboard .chart-canvas-wrap { background: var(--bg-soft); }

body.super-low-end .dashboard .legend-swatch { box-shadow: none; }

@media (prefers-reduced-motion: reduce) {
  .dashboard .stat-card { animation: none; }
  .dashboard .stat-spark i,
  .dashboard .stat-bar > i { transition: none; }
}
`;
    document.head.appendChild(style);
  }

  /* ---------- conversão de dados ---------- */

  function asObject(value) {
    return value && typeof value === 'object' && !Array.isArray(value) ? value : undefined;
  }

  function pick(source, keys) {
    if (!source || typeof source !== 'object') return undefined;
    for (const key of keys) {
      const value = source[key];
      if (value !== undefined && value !== null) return value;
    }
    return undefined;
  }

  function pickValue(values) {
    for (const value of values) {
      if (value !== undefined && value !== null) return value;
    }
    return undefined;
  }

  function toNumber(value) {
    if (typeof value === 'number') return Number.isFinite(value) ? value : undefined;
    if (typeof value === 'string') {
      const text = value.trim();
      if (text === '') return undefined;
      const normalized = text.replace(',', '.');
      const direct = Number(normalized);
      if (Number.isFinite(direct)) return direct;
      const parsed = parseFloat(normalized);
      if (Number.isFinite(parsed)) return parsed;
    }
    return undefined;
  }

  function clampPercent(value) {
    const number = toNumber(value);
    if (number === undefined) return undefined;
    return Math.max(0, Math.min(100, number));
  }

  function isNumericLike(value) {
    if (typeof value === 'number') return Number.isFinite(value);
    if (typeof value !== 'string') return false;
    const text = value.trim();
    if (text === '') return false;
    return Number.isFinite(Number(text.replace(',', '.')));
  }

  function fmtBytes(value) {
    if (value === undefined || value === null) return undefined;
    if (typeof value === 'string') {
      const text = value.trim();
      if (text === '') return undefined;
      if (!isNumericLike(text)) return text;
      value = Number(text.replace(',', '.'));
    }
    const number = toNumber(value);
    if (number === undefined) return undefined;
    const units = ['B', 'KB', 'MB', 'GB', 'TB', 'PB'];
    let scaled = Math.abs(number);
    let index = 0;
    while (scaled >= 1024 && index < units.length - 1) {
      scaled /= 1024;
      index += 1;
    }
    const digits = index === 0 || scaled >= 100 ? 0 : (scaled >= 10 ? 1 : 2);
    const sign = number < 0 ? '-' : '';
    return sign + scaled.toFixed(digits).replace('.', ',') + ' ' + units[index];
  }

  function fmtRate(value) {
    if (typeof value === 'string' && !isNumericLike(value)) return value.trim();
    const bytes = fmtBytes(value);
    if (bytes === undefined) return undefined;
    return bytes + '/s';
  }

  function truthy(value) {
    if (value === undefined || value === null) return undefined;
    if (typeof value === 'boolean') return value;
    if (typeof value === 'number') return value !== 0;
    if (typeof value === 'string') {
      const text = value.trim().toLowerCase();
      if (text === 'true' || text === 'yes' || text === '1' || text === 'on' || text === 'charging') return true;
      if (text === 'false' || text === 'no' || text === '0' || text === 'off' || text === '') return false;
      return Boolean(text);
    }
    return Boolean(value);
  }

  function formatUptime(value) {
    if (value === undefined || value === null) return undefined;
    if (typeof value === 'string') {
      let hasLetters = false;
      for (const char of value) {
        const lower = char.toLowerCase();
        if (lower >= 'a' && lower <= 'z') {
          hasLetters = true;
          break;
        }
      }
      if (hasLetters) return value;
    }
    const number = toNumber(value);
    if (number === undefined) return undefined;
    let seconds = Math.max(0, Math.floor(number));
    const days = Math.floor(seconds / 86400);
    seconds -= days * 86400;
    const hours = Math.floor(seconds / 3600);
    seconds -= hours * 3600;
    const minutes = Math.floor(seconds / 60);
    if (days > 0) return CP.t('dash.uptime.dhm', { d: days, h: hours, m: minutes });
    if (hours > 0) return CP.t('dash.uptime.hm', { h: hours, m: minutes });
    if (minutes > 0) return CP.t('dash.uptime.m', { m: minutes });
    return CP.t('dash.uptime.less');
  }

  /* ---------- render ---------- */

  function render(container) {
    injectStyles();
    const samples = { cpu: [], ram: [] };
    const histories = {};
    const refs = {};
    const live = {
      stopped: false,
      timer: 0,
      fetching: false,
      chartVisible: true,
      raf: 0,
      dirty: false
    };

    const status = el('span', {
      class: 'status-pill',
      id: 'dash-status',
      'data-state': 'connecting',
      role: 'status',
      'aria-live': 'polite',
      text: CP.t('dash.status.connecting')
    });
    const refresh = el('button', { class: 'btn', type: 'button' }, CP.t('dash.refresh'));

    const grid = el('div', { class: 'stats-grid' });
    for (const card of CARDS) {
      const value = el('div', { class: 'stat-value is-empty', text: CP.t('dash.unavailable') });
      const detail = el('div', { class: 'stat-detail', hidden: true });
      const fill = el('i');
      const bar = el('div', { class: 'stat-bar', 'aria-hidden': 'true', hidden: true }, fill);
      const spark = el('span', { class: 'stat-spark', 'aria-hidden': 'true', hidden: true });
      const sparkBars = [];
      for (let index = 0; index < SPARK_BARS; index += 1) {
        const tick = el('i');
        tick.style.transform = 'scaleY(0)';
        tick.style.opacity = '0';
        sparkBars.push(tick);
        spark.appendChild(tick);
      }
      const article = el('article', { class: 'stat-card glass', 'data-card': card.id },
        el('div', { class: 'stat-head' },
          el('span', { class: 'stat-icon', 'aria-hidden': 'true' }, svgIcon(card.icon)),
          el('h3', { class: 'stat-label', text: CP.t(card.label) }),
          spark
        ),
        value,
        detail,
        bar
      );
      refs[card.id] = { card: article, value, detail, bar, fill, spark, sparkBars };
      grid.appendChild(article);
    }

    const canvas = el('canvas', {
      class: 'chart-canvas',
      id: 'dash-chart',
      role: 'img',
      'aria-label': CP.t('dash.chart.title')
    });

    const legendValues = {};
    const chartLegend = el('div', { class: 'chart-legend', 'aria-hidden': 'true' });
    for (const entry of [['dash.chart.cpu', 'cpu'], ['dash.chart.ram', 'ram']]) {
      const legendValue = el('b', { class: 'legend-value', text: '—' });
      legendValues[entry[1]] = legendValue;
      chartLegend.appendChild(legend(entry[0], entry[1], legendValue));
    }

    const chartPanel = el('section', { class: 'panel glass chart-panel', 'aria-labelledby': 'dash-chart-title' },
      el('div', { class: 'chart-head' },
        el('h3', { class: 'panel-title', id: 'dash-chart-title', text: CP.t('dash.chart.title') }),
        chartLegend
      ),
      el('div', { class: 'chart-canvas-wrap' }, canvas),
      el('p', { class: 'chart-hint', text: CP.t('dash.chart.hint', { n: MAX_SAMPLES }) })
    );

    const root = el('section', { class: 'dashboard', 'aria-labelledby': 'dash-heading' },
      el('header', { class: 'page-head' },
        el('div', { class: 'page-head-text' },
          el('h2', { class: 'page-title', id: 'dash-heading', text: CP.t('dash.title') }),
          el('p', { class: 'page-sub', text: CP.t('dash.subtitle') })
        ),
        el('div', { class: 'page-actions' }, status, refresh)
      ),
      grid,
      chartPanel
    );
    container.appendChild(root);

    /* ---------- observadores (economia de CPU) ---------- */

    let intersectionObserver = null;
    let resizeObserver = null;

    if ('IntersectionObserver' in window) {
      live.chartVisible = false;
      intersectionObserver = new IntersectionObserver((entries) => {
        for (const entry of entries) live.chartVisible = entry.isIntersecting;
        if (live.chartVisible) requestDraw();
      }, { threshold: 0.05 });
      intersectionObserver.observe(chartPanel);
    }

    if ('ResizeObserver' in window) {
      resizeObserver = new ResizeObserver(() => requestDraw());
      resizeObserver.observe(canvas);
    } else {
      window.addEventListener('resize', requestDraw);
    }

    /* ---------- eventos ---------- */

    function onRefresh() {
      fetchNow(true);
    }

    function onVisibilityChange() {
      if (live.stopped) return;
      if (document.hidden) {
        window.clearTimeout(live.timer);
        live.timer = 0;
      } else {
        fetchNow(false);
        if (live.dirty) requestDraw();
      }
    }

    function onLowEndChange() {
      if (live.stopped) return;
      window.clearTimeout(live.timer);
      schedule();
      requestDraw();
    }

    function onThemeChange() {
      requestDraw();
    }

    refresh.addEventListener('click', onRefresh);
    document.addEventListener('visibilitychange', onVisibilityChange);
    document.addEventListener('cp:lowend', onLowEndChange);
    document.addEventListener('cp:theme', onThemeChange);

    /* ---------- atualização de dados ---------- */

    function setStatus(stateName, text) {
      if (status.getAttribute('data-state') !== stateName) status.setAttribute('data-state', stateName);
      if (status.textContent !== text) status.textContent = text;
    }

    function setCard(id, value, detail, percent) {
      const ref = refs[id];
      if (!ref) return;
      const available = value !== undefined && value !== null && String(value).trim() !== '';
      const text = available ? String(value) : CP.t('dash.unavailable');
      ref.value.textContent = text;
      ref.value.classList.toggle('is-empty', !available);
      ref.value.classList.toggle('is-compact', available && text.length > 16 && !text.endsWith('%'));
      ref.detail.textContent = detail || '';
      ref.detail.hidden = !detail;
      const hasBar = percent !== undefined;
      ref.card.classList.toggle('has-meter', hasBar);
      ref.bar.hidden = !hasBar;
      ref.spark.hidden = !hasBar;
      if (!hasBar) return;

      const ratio = Math.max(0, Math.min(1, percent / 100));
      ref.fill.style.transform = 'scaleX(' + ratio.toFixed(4) + ')';

      const history = histories[id] || (histories[id] = []);
      history.push(percent);
      if (history.length > SPARK_BARS) history.splice(0, history.length - SPARK_BARS);
      ref.sparkBars.forEach((tick, index) => {
        const sample = history[index - (SPARK_BARS - history.length)];
        if (sample === undefined) {
          tick.style.transform = 'scaleY(0)';
          tick.style.opacity = '0';
          return;
        }
        const level = Math.max(0, Math.min(100, sample)) / 100;
        tick.style.transform = 'scaleY(' + level.toFixed(3) + ')';
        tick.style.opacity = (0.4 + level * 0.6).toFixed(2);
      });
    }

    function pushSample(series, value) {
      const list = samples[series];
      list.push(value);
      if (list.length > MAX_SAMPLES) list.splice(0, list.length - MAX_SAMPLES);
    }

    function update(payload) {
      const data = payload && typeof payload === 'object' ? payload : {};
      const inner = asObject(data.data) || data;
      const sys = asObject(inner.system)
        ? Object.assign({}, inner.system, inner)
        : inner;

      updateCpu(sys);
      updateRam(sys);
      updateGpu(sys);
      updateDisk(sys);
      updateNetwork(sys);
      updateBattery(sys);
      updateTemperature(sys);
      updateUptime(sys);
      updateChartAria();
      requestDraw();
    }

    function updateCpu(sys) {
      const cpuList = Array.isArray(sys.cpus) ? sys.cpus : [];
      const raw = pickValue([pick(sys, ['cpu', 'processor', 'cpu_info']), cpuList[0]]);
      const info = asObject(raw);
      const percent = clampPercent(pickValue([
        info && info.percent,
        info && info.overall_percent,
        info && info.usage,
        info && info.usage_percent,
        info && info.load,
        info && info.load_percent,
        sys.cpu_percent,
        sys.cpu_usage,
        sys.cpu_load
      ]));
      const name = pickValue([
        info && info.name,
        info && info.model,
        typeof raw === 'string' ? raw : undefined,
        sys.cpu_name
      ]);
      const nameText = typeof name === 'string' || typeof name === 'number' ? String(name) : undefined;
      const cores = toNumber(pickValue([info && info.cores, info && info.logical_processors, info && info.logical_cores, info && info.threads, sys.cpu_cores]));
      const detail = [];
      if (percent !== undefined && nameText !== undefined) detail.push(nameText);
      if (cores !== undefined) detail.push(CP.t('dash.cores', { n: cores }));
      if (percent !== undefined) pushSample('cpu', percent);
      setCard('cpu', percent !== undefined ? Math.round(percent) + '%' : nameText, detail.join(' • '), percent);
    }

    function updateRam(sys) {
      const raw = pick(sys, ['ram', 'memory', 'mem']);
      const info = asObject(raw);
      const percent = clampPercent(pickValue([
        info && info.percent,
        info && info.percent_used,
        info && info.usage_percent,
        info && info.usage,
        sys.ram_percent,
        sys.memory_percent
      ]));
      const used = fmtBytes(pickValue([info && info.used, info && info.used_bytes, sys.ram_used]));
      const total = fmtBytes(pickValue([info && info.total, info && info.total_bytes, sys.ram_total]));
      let detail;
      if (used !== undefined && total !== undefined) {
        detail = CP.t('dash.usedOf', { used, total });
      } else if (total !== undefined) {
        detail = total;
      }
      if (percent !== undefined) pushSample('ram', percent);
      setCard('ram', percent !== undefined ? Math.round(percent) + '%' : undefined, detail, percent);
    }

    function updateGpu(sys) {
      const raw = pick(sys, ['gpu', 'gpus', 'video', 'graphics']);
      const list = Array.isArray(raw) ? raw : (raw === undefined || raw === null ? [] : [raw]);
      if (list.length === 0) {
        setCard('gpu');
        return;
      }
      const first = list[0];
      const info = asObject(first);
      const adapters = info && Array.isArray(info.adapters) ? info.adapters : [];
      const adapter = asObject(adapters[0]);
      const name = pickValue([
        info && info.name,
        info && info.model,
        adapter && adapter.name,
        typeof first === 'string' ? first : undefined
      ]);
      const percent = clampPercent(pickValue([
        info && info.percent,
        info && info.usage,
        info && info.usage_percent,
        info && info.utilization_percent,
        info && info.load,
        info && info.load_percent,
        info && info.utilization,
        sys.gpu_percent
      ]));
      const gpuName = typeof name === 'string' || typeof name === 'number' ? String(name) : undefined;
      const detail = [];
      if (percent !== undefined && gpuName !== undefined) detail.push(gpuName);
      if (list.length > 1) detail.push(CP.t('dash.more', { n: list.length - 1 }));
      if (adapters.length > 1) detail.push(CP.t('dash.more', { n: adapters.length - 1 }));
      setCard('gpu', percent !== undefined ? Math.round(percent) + '%' : gpuName, detail.join(' • '), percent);
    }

    function updateDisk(sys) {
      const raw = pick(sys, ['disk', 'disks', 'storage', 'drives']);
      const rawInfo = asObject(raw);
      const volumeList = rawInfo && Array.isArray(rawInfo.volumes) ? rawInfo.volumes : null;
      const list = volumeList || (Array.isArray(raw) ? raw : (raw === undefined || raw === null ? [] : [raw]));
      const entries = list.map((item) => {
        const info = asObject(item);
        if (!info) return { name: typeof item === 'string' ? item : undefined };
        const used = pick(info, ['used', 'used_bytes']);
        const total = pick(info, ['total', 'total_bytes', 'size', 'size_bytes']);
        let percent = clampPercent(pick(info, ['percent', 'percent_used', 'usage', 'used_percent']));
        if (percent === undefined) {
          const usedNumber = toNumber(used);
          const totalNumber = toNumber(total);
          if (usedNumber !== undefined && totalNumber && totalNumber > 0) {
            percent = clampPercent((usedNumber / totalNumber) * 100);
          }
        }
        return {
          name: pick(info, ['name', 'mount', 'path', 'label', 'model']),
          percent,
          free: pick(info, ['free', 'available', 'free_bytes']),
          total
        };
      });

      const primary = entries.find((entry) => entry.percent !== undefined) || entries[0];
      if (!primary) {
        setCard('disk');
        return;
      }
      const detail = [];
      const diskName = typeof primary.name === 'string' || typeof primary.name === 'number'
        ? String(primary.name)
        : undefined;
      const freeText = fmtBytes(primary.free);
      if (diskName !== undefined && freeText !== undefined) {
        detail.push(CP.t('dash.diskDetail', { name: diskName, free: freeText }));
      } else if (diskName !== undefined) {
        detail.push(diskName);
      } else if (freeText !== undefined) {
        detail.push(CP.t('dash.free', { value: freeText }));
      }
      if (entries.length > 1) detail.push(CP.t('dash.more', { n: entries.length - 1 }));
      const totalText = fmtBytes(primary.total);
      const value = primary.percent !== undefined ? Math.round(primary.percent) + '%' : totalText;
      setCard('disk', value, detail.join(' • '), primary.percent);
    }

    function updateNetwork(sys) {
      const info = asObject(pick(sys, ['network', 'net', 'netio'])) || {};
      const downRate = pickValue([
        pick(info, ['down', 'down_speed', 'recv_rate', 'rx_speed', 'rx_rate', 'rx_bytes_per_sec', 'download']),
        pick(sys, ['net_down', 'download_speed'])
      ]);
      const upRate = pickValue([
        pick(info, ['up', 'up_speed', 'send_rate', 'tx_speed', 'tx_rate', 'tx_bytes_per_sec', 'upload']),
        pick(sys, ['net_up', 'upload_speed'])
      ]);
      const downTotal = pickValue([
        pick(info, ['received', 'recv', 'bytes_recv', 'rx_bytes', 'total_down']),
        pick(sys, ['net_received'])
      ]);
      const upTotal = pickValue([
        pick(info, ['sent', 'bytes_sent', 'tx_bytes', 'total_up']),
        pick(sys, ['net_sent'])
      ]);

      const downRateText = fmtRate(downRate);
      const upRateText = fmtRate(upRate);
      const downTotalText = fmtBytes(downTotal);
      const upTotalText = fmtBytes(upTotal);

      let value;
      if (downRateText !== undefined) value = CP.t('dash.down', { value: downRateText });
      else if (upRateText !== undefined) value = CP.t('dash.up', { value: upRateText });
      else if (downTotalText !== undefined) value = downTotalText;
      else if (upTotalText !== undefined) value = upTotalText;

      const detail = [];
      if (downRateText !== undefined && upRateText !== undefined) {
        detail.push(CP.t('dash.up', { value: upRateText }));
      }
      if (downTotalText !== undefined || upTotalText !== undefined) {
        detail.push(CP.t('dash.totalNet', {
          down: downTotalText !== undefined ? downTotalText : '—',
          up: upTotalText !== undefined ? upTotalText : '—'
        }));
      }
      setCard('network', value, detail.join(' • '));
    }

    function updateBattery(sys) {
      const raw = pick(sys, ['battery', 'power']);
      const info = asObject(raw);
      if (info && info.present === false) {
        setCard('battery');
        return;
      }
      const percent = clampPercent(pickValue([
        info && info.percent,
        info && info.charge_percent,
        info && info.level,
        info && info.capacity,
        typeof raw === 'number' ? raw : undefined,
        sys.battery_percent
      ]));
      const charging = info ? truthy(pick(info, ['charging', 'is_charging'])) : undefined;
      const plugged = info ? truthy(pick(info, ['plugged', 'ac_online', 'ac', 'external_power', 'power_plugged'])) : undefined;
      const statusText = info && typeof info.status === 'string' && info.status ? info.status : undefined;

      let detail;
      if (charging === true) detail = CP.t('dash.charging');
      else if (plugged === true) detail = percent !== undefined && percent >= 100 ? CP.t('dash.full') : CP.t('dash.plugged');
      else if (plugged === false || charging === false) detail = CP.t('dash.discharging');
      else if (percent !== undefined && percent >= 100) detail = CP.t('dash.full');
      else if (statusText) detail = statusText;

      setCard('battery', percent !== undefined ? Math.round(percent) + '%' : undefined, detail, percent);
    }

    function updateTemperature(sys) {
      const raw = pick(sys, ['temperature', 'temp', 'temperatures', 'thermal']);
      const values = [];

      function collect(source, prefix, depth) {
        if (source === undefined || source === null || depth > 3) return;
        const direct = toNumber(source);
        if (direct !== undefined && (typeof source === 'number' || typeof source === 'string')) {
          values.push({ name: prefix, value: direct });
          return;
        }
        if (Array.isArray(source)) {
          source.forEach((entry, index) => {
            const info = asObject(entry);
            const named = info ? pick(info, ['sensor', 'name', 'label', 'source', 'zone']) : undefined;
            const base = typeof named === 'string' && named ? named : String(index + 1);
            collect(entry, prefix ? prefix + ' ' + base : base, depth + 1);
          });
          return;
        }
        const info = asObject(source);
        if (!info) return;
        const valueKeys = ['celsius', 'value', 'temp', 'temperature', 'current'];
        for (const key of Object.keys(info)) {
          const entry = info[key];
          const label = prefix && valueKeys.indexOf(key) !== -1
            ? prefix
            : (prefix ? prefix + ' ' + key : key);
          const value = toNumber(entry);
          if (value !== undefined && (typeof entry === 'number' || typeof entry === 'string')) {
            values.push({ name: label, value });
          } else {
            collect(entry, label, depth + 1);
          }
        }
      }

      collect(raw, '', 0);
      if (values.length === 0) {
        const fallback = toNumber(pick(sys, ['temperature_c', 'temp_c']));
        if (fallback !== undefined) values.push({ name: '', value: fallback });
      }
      if (values.length === 0) {
        setCard('temperature');
        return;
      }

      values.sort((a, b) => b.value - a.value);
      const hottest = values[0];
      const names = values.slice(0, 2).map((entry) => entry.name).filter(Boolean);
      let detail = names.join(' • ');
      if (values.length > 1) {
        const count = CP.t('dash.sensors', { n: values.length });
        detail = detail ? detail + ' • ' + count : count;
      }
      setCard('temperature', Math.round(hottest.value) + ' °C', detail);
    }

    function updateUptime(sys) {
      const raw = pickValue([
        pick(sys, ['uptime', 'uptime_seconds', 'uptimeSeconds']),
        pick(asObject(sys.os) || {}, ['uptime_seconds', 'uptime']),
        pick(asObject(sys.system) || {}, ['uptime', 'uptime_seconds'])
      ]);
      const info = asObject(raw);
      const value = info
        ? pickValue([pick(info, ['seconds', 'uptime', 'value', 'total']), pick(info, ['formatted', 'text'])])
        : raw;
      setCard('uptime', formatUptime(value));
    }

    function updateChartAria() {
      const lastCpu = samples.cpu.length ? samples.cpu[samples.cpu.length - 1] : undefined;
      const lastRam = samples.ram.length ? samples.ram[samples.ram.length - 1] : undefined;
      const cpuText = lastCpu === undefined ? CP.t('dash.unavailable') : Math.round(lastCpu) + '%';
      const ramText = lastRam === undefined ? CP.t('dash.unavailable') : Math.round(lastRam) + '%';
      if (legendValues.cpu) legendValues.cpu.textContent = lastCpu === undefined ? '—' : Math.round(lastCpu) + '%';
      if (legendValues.ram) legendValues.ram.textContent = lastRam === undefined ? '—' : Math.round(lastRam) + '%';
      canvas.setAttribute(
        'aria-label',
        CP.t('dash.chart.title') + ' — ' +
        CP.t('dash.chart.cpu') + ': ' + cpuText + '; ' +
        CP.t('dash.chart.ram') + ': ' + ramText
      );
    }

    /* ---------- gráfico ---------- */

    function readVar(styles, name, fallback) {
      const value = styles.getPropertyValue(name).trim();
      return value || fallback;
    }

    function withAlpha(color, alpha) {
      const amount = Math.max(0, Math.min(1, alpha));
      const text = String(color || '').trim();
      if (text.charAt(0) === '#') {
        let hex = text.slice(1);
        if (hex.length === 3 || hex.length === 4) {
          hex = hex.split('').map((part) => part + part).join('');
        }
        if (hex.length === 6 || hex.length === 8) {
          const red = parseInt(hex.slice(0, 2), 16);
          const green = parseInt(hex.slice(2, 4), 16);
          const blue = parseInt(hex.slice(4, 6), 16);
          return 'rgba(' + red + ', ' + green + ', ' + blue + ', ' + amount + ')';
        }
      }
      const rgb = text.match(/^rgba?\(([^)]+)\)$/i);
      if (rgb) {
        const parts = rgb[1].split(/[,/ ]+/).filter(Boolean);
        if (parts.length >= 3) {
          return 'rgba(' + parts[0] + ', ' + parts[1] + ', ' + parts[2] + ', ' + amount + ')';
        }
      }
      return text;
    }

    function traceSmooth(ctx, points, pad, plotWidth, plotHeight) {
      const minX = pad.left;
      const maxX = pad.left + plotWidth;
      const minY = pad.top;
      const maxY = pad.top + plotHeight;
      const clampX = (value) => Math.max(minX, Math.min(maxX, value));
      const clampY = (value) => Math.max(minY, Math.min(maxY, value));

      ctx.beginPath();
      ctx.moveTo(points[0][0], points[0][1]);
      if (points.length === 1) return;
      for (let index = 0; index < points.length - 1; index += 1) {
        const p0 = points[index - 1] || points[index];
        const p1 = points[index];
        const p2 = points[index + 1];
        const p3 = points[index + 2] || p2;
        ctx.bezierCurveTo(
          clampX(p1[0] + (p2[0] - p0[0]) / 6),
          clampY(p1[1] + (p2[1] - p0[1]) / 6),
          clampX(p2[0] - (p3[0] - p1[0]) / 6),
          clampY(p2[1] - (p3[1] - p1[1]) / 6),
          p2[0],
          p2[1]
        );
      }
    }

    function drawSeries(ctx, values, color, pad, plotWidth, plotHeight, lowEnd, phase) {
      const count = values.length;
      if (count === 0) return;
      const xFor = (index) => count === 1
        ? pad.left + plotWidth / 2
        : pad.left + (index / (count - 1)) * plotWidth;
      const yFor = (value) => pad.top + (1 - Math.max(0, Math.min(100, value)) / 100) * plotHeight;
      const points = values.map((value, index) => [xFor(index), yFor(value)]);
      const baseline = pad.top + plotHeight;

      if (count > 1 && phase !== 'line') {
        traceSmooth(ctx, points, pad, plotWidth, plotHeight);
        ctx.lineTo(points[count - 1][0], baseline);
        ctx.lineTo(points[0][0], baseline);
        ctx.closePath();
        if (lowEnd) {
          ctx.fillStyle = withAlpha(color, 0.1);
        } else {
          const gradient = ctx.createLinearGradient(0, pad.top, 0, baseline);
          gradient.addColorStop(0, withAlpha(color, 0.22));
          gradient.addColorStop(0.6, withAlpha(color, 0.07));
          gradient.addColorStop(1, withAlpha(color, 0));
          ctx.fillStyle = gradient;
        }
        ctx.fill();
      }
      if (phase === 'area') return;

      traceSmooth(ctx, points, pad, plotWidth, plotHeight);
      ctx.lineWidth = 2;
      ctx.lineJoin = 'round';
      ctx.lineCap = 'round';
      ctx.strokeStyle = color;
      ctx.stroke();

      const last = points[count - 1];
      if (!lowEnd) {
        ctx.beginPath();
        ctx.arc(last[0], last[1], 6.5, 0, Math.PI * 2);
        ctx.fillStyle = withAlpha(color, 0.16);
        ctx.fill();
      }
      ctx.beginPath();
      ctx.arc(last[0], last[1], 2.6, 0, Math.PI * 2);
      ctx.fillStyle = color;
      ctx.fill();
    }

    function draw() {
      if (live.stopped || document.hidden || !live.chartVisible) return;
      const rect = canvas.getBoundingClientRect();
      const width = Math.floor(rect.width);
      const height = Math.floor(rect.height);
      if (width < 10 || height < 10) return;

      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const pixelWidth = Math.round(width * dpr);
      const pixelHeight = Math.round(height * dpr);
      if (canvas.width !== pixelWidth || canvas.height !== pixelHeight) {
        canvas.width = pixelWidth;
        canvas.height = pixelHeight;
      }

      const ctx = canvas.getContext('2d');
      if (!ctx) return;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, width, height);

      const styles = getComputedStyle(document.documentElement);
      const colorLine = readVar(styles, '--line', 'rgba(255,255,255,0.08)');
      const colorMuted = readVar(styles, '--muted', '#9d9da7');
      const colorNeon = readVar(styles, '--neon', '#ff2740');
      const colorMetal = readVar(styles, '--metal', '#b7bac2');
      const fontUi = readVar(styles, '--font-ui', 'Segoe UI, sans-serif');
      const fontMono = readVar(styles, '--font-mono', 'Consolas, monospace');
      const lowEnd = typeof CP.isLowEnd === 'function' && CP.isLowEnd();

      const pad = { left: 36, right: 10, top: 14, bottom: 16 };
      const plotWidth = width - pad.left - pad.right;
      const plotHeight = height - pad.top - pad.bottom;
      if (plotWidth <= 0 || plotHeight <= 0) return;

      const yFor = (value) => pad.top + (1 - Math.max(0, Math.min(100, value)) / 100) * plotHeight;
      const baseline = Math.round(yFor(0)) + 0.5;

      /* grade horizontal discreta */
      ctx.lineWidth = 1;
      ctx.strokeStyle = colorLine;
      ctx.fillStyle = colorMuted;
      ctx.font = '10px ' + fontMono;
      ctx.textAlign = 'right';
      ctx.textBaseline = 'middle';
      ctx.setLineDash([2, 6]);

      for (const value of [25, 50, 75]) {
        const y = Math.round(yFor(value)) + 0.5;
        ctx.beginPath();
        ctx.moveTo(pad.left, y);
        ctx.lineTo(width - pad.right, y);
        ctx.stroke();
      }
      ctx.setLineDash([]);

      for (const value of [0, 50, 100]) {
        ctx.fillText(value + '%', pad.left - 8, yFor(value));
      }

      /* linha de base */
      ctx.beginPath();
      ctx.moveTo(pad.left, baseline);
      ctx.lineTo(width - pad.right, baseline);
      ctx.strokeStyle = colorLine;
      ctx.stroke();

      if (samples.cpu.length === 0 && samples.ram.length === 0) {
        ctx.setLineDash([3, 6]);
        ctx.beginPath();
        ctx.moveTo(pad.left, pad.top + plotHeight / 2);
        ctx.lineTo(width - pad.right, pad.top + plotHeight / 2);
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.textAlign = 'center';
        ctx.fillStyle = colorMuted;
        ctx.font = '12px ' + fontUi;
        ctx.fillText(CP.t('dash.chart.empty'), pad.left + plotWidth / 2, pad.top + plotHeight / 2 - 14);
        return;
      }

      drawSeries(ctx, samples.ram, colorMetal, pad, plotWidth, plotHeight, lowEnd, 'area');
      drawSeries(ctx, samples.cpu, colorNeon, pad, plotWidth, plotHeight, lowEnd, 'area');
      drawSeries(ctx, samples.ram, colorMetal, pad, plotWidth, plotHeight, lowEnd, 'line');
      drawSeries(ctx, samples.cpu, colorNeon, pad, plotWidth, plotHeight, lowEnd, 'line');
    }

    function requestDraw() {
      if (live.stopped) return;
      if (document.hidden || !live.chartVisible) {
        live.dirty = true;
        return;
      }
      if (live.raf) return;
      live.raf = window.requestAnimationFrame(() => {
        live.raf = 0;
        live.dirty = false;
        draw();
      });
    }

    /* ---------- polling ---------- */

    function schedule() {
      if (live.stopped || document.hidden) return;
      window.clearTimeout(live.timer);
      const delay = CP.isLowEnd() ? POLL_LOW_END_MS : POLL_MS;
      live.timer = window.setTimeout(() => fetchNow(false), delay);
    }

    async function fetchNow(manual) {
      if (live.stopped || live.fetching || document.hidden) return;
      live.fetching = true;
      if (manual) refresh.disabled = true;
      try {
        const controller = typeof AbortController === 'function' ? new AbortController() : null;
        const timeout = controller ? window.setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS) : 0;
        let payload;
        try {
          payload = await CP.api('/api/system', controller ? { signal: controller.signal } : undefined);
        } finally {
          if (timeout) window.clearTimeout(timeout);
        }
        if (live.stopped) return;
        if (!payload || typeof payload !== 'object') throw new Error('Resposta vazia do servidor.');
        const onlyError = payload.error && Object.keys(payload).every(
          (key) => key === 'error' || key === 'ok' || key === 'message'
        );
        if (payload.ok === false || onlyError) {
          setStatus('degraded', CP.t('dash.status.noData'));
          grid.setAttribute('data-stale', 'true');
          status.title = String(payload.error || payload.message || '');
          update(payload);
          return;
        }
        update(payload);
        setStatus('online', CP.t('dash.status.online'));
        grid.removeAttribute('data-stale');
        status.removeAttribute('title');
      } catch (error) {
        if (live.stopped) return;
        setStatus('offline', CP.t('dash.status.offline'));
        grid.setAttribute('data-stale', 'true');
        status.title = error && error.message ? error.message : '';
      } finally {
        live.fetching = false;
        if (manual) refresh.disabled = false;
        schedule();
      }
    }

    fetchNow(false);

    /* ---------- limpeza ao trocar de página ---------- */

    return function cleanup() {
      live.stopped = true;
      window.clearTimeout(live.timer);
      if (live.raf) window.cancelAnimationFrame(live.raf);
      document.removeEventListener('visibilitychange', onVisibilityChange);
      document.removeEventListener('cp:lowend', onLowEndChange);
      document.removeEventListener('cp:theme', onThemeChange);
      if (intersectionObserver) intersectionObserver.disconnect();
      if (resizeObserver) resizeObserver.disconnect();
      else window.removeEventListener('resize', requestDraw);
    };
  }

  function legend(labelKey, series, valueNode) {
    return el('span', { class: 'legend-item' },
      el('i', { class: 'legend-swatch', 'data-series': series }),
      CP.t(labelKey),
      valueNode
    );
  }
})();
