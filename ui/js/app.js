/*
  CARBON PULSE v0.2 • app.js
  Shell da interface: navegação por hash, i18n por data-i18n, tema por variáveis CSS,
  níveis de animação, modo Super Low-End e carregamento dinâmico de páginas.
*/
(() => {
  'use strict';

  const CP = (window.CP = window.CP || {});
  const MAX_PARTICLES = 10;
  const STORAGE_PREFIX = 'cp.';
  const MOTION_LEVELS = ['full', 'reduced', 'off'];
  const MOTION_KEYS = {
    full: 'shell.motion.full',
    reduced: 'shell.motion.reduced',
    off: 'shell.motion.off'
  };

  /* Recurso de cada página (catálogo em src/core/edition.py, FEATURES).
     Página sem entrada aqui é livre em todos os planos. */
  const PAGE_FEATURES = {
    optimizer: 'otimizador',
    network: 'rede',
    battery: 'energia',
    cpu: 'otimizador',
    rescue: 'resgate',
    drivers: 'driver_center',
    about: 'relatorios'
  };

  const STRINGS =
  /* i18n-strings:begin */
  {
    "pt-BR": {
      "a11y.skip": "Pular para o conteúdo",
      "app.title": "Carbon Pulse",
      "app.tagline": "Centro de otimização e cuidado do PC",
      "nav.primary": "Navegação principal",
      "shell.sidebar": "Barra lateral",
      "shell.tools": "Preferências rápidas",
      "shell.sidebar.open": "Abrir menu",
      "shell.sidebar.close": "Fechar menu",
      "shell.sidebar.collapse": "Recolher barra lateral",
      "shell.sidebar.expand": "Expandir barra lateral",
      "shell.motion.full": "Animações: completas",
      "shell.motion.reduced": "Animações: reduzidas",
      "shell.motion.off": "Animações: desativadas",
      "shell.lowEnd.on": "Super Low-End: ativado",
      "shell.lowEnd.off": "Super Low-End: desativado",
      "page.loading": "Carregando página…",
      "page.notFound": "Página não encontrada.",
      "page.error": "Não foi possível carregar esta página.",
      "page.empty": "Nenhuma página disponível.",
      "dash.title": "Visão geral",
      "dash.subtitle": "Estado atual do seu PC, direto do servidor local.",
      "dash.status.connecting": "Conectando…",
      "dash.status.online": "Conectado",
      "dash.status.offline": "Servidor indisponível",
      "dash.status.noData": "Sem dados de hardware",
      "dash.refresh": "Atualizar",
      "dash.cpu": "CPU",
      "dash.ram": "Memória RAM",
      "dash.gpu": "GPU",
      "dash.disk": "Disco",
      "dash.network": "Rede",
      "dash.battery": "Bateria",
      "dash.temperature": "Temperatura",
      "dash.uptime": "Tempo ligado",
      "dash.unavailable": "Não disponível",
      "dash.cores": "{n} núcleos",
      "dash.usedOf": "{used} de {total}",
      "dash.free": "{value} livres",
      "dash.diskDetail": "{name} • {free} livres",
      "dash.down": "↓ {value}",
      "dash.up": "↑ {value}",
      "dash.totalNet": "Total ↓ {down} ↑ {up}",
      "dash.charging": "Carregando",
      "dash.discharging": "Na bateria",
      "dash.plugged": "Na tomada",
      "dash.full": "Cheia",
      "dash.sensors": "{n} sensores",
      "dash.more": "+{n}",
      "dash.chart.title": "Atividade recente",
      "dash.chart.cpu": "CPU",
      "dash.chart.ram": "RAM",
      "dash.chart.empty": "Aguardando dados do servidor local…",
      "dash.chart.hint": "Histórico local • até {n} amostras",
      "dash.uptime.dhm": "{d} d {h} h {m} min",
      "dash.uptime.hm": "{h} h {m} min",
      "dash.uptime.m": "{m} min",
      "dash.uptime.less": "menos de 1 min"
    }
  }
  /* i18n-strings:end */;

  const storage = {
    get(key, fallback) {
      try {
        const value = window.localStorage.getItem(STORAGE_PREFIX + key);
        return value === null ? fallback : value;
      } catch (error) {
        return fallback;
      }
    },
    set(key, value) {
      try {
        window.localStorage.setItem(STORAGE_PREFIX + key, String(value));
      } catch (error) {
        /* armazenamento indisponível: preferências ficam só na sessão */
      }
    }
  };

  const state = {
    motion: 'full',
    lowEnd: false,
    collapsed: false,
    theme: 'blood-carbon',
    /* Edição atual vinda de /api/edition: { id, name, features: Set, editions }.
       Fica null quando a API falha -- e aí nenhuma página é bloqueada. */
    edition: null
  };

  const i18n = {
    locale: 'pt-BR',
    dicts: STRINGS,
    add(locale, map) {
      if (!locale || !map || typeof map !== 'object') return;
      this.dicts[locale] = Object.assign({}, this.dicts[locale] || {}, map);
      if (locale === this.locale) {
        applyI18n(document);
        updateMotionUI();
        updateLowEndUI();
        syncSidebar();
      }
    },
    lookup(key) {
      const current = this.dicts[this.locale];
      if (current && Object.prototype.hasOwnProperty.call(current, key)) return current[key];
      const fallback = this.dicts['pt-BR'];
      if (fallback && Object.prototype.hasOwnProperty.call(fallback, key)) return fallback[key];
      return undefined;
    },
    t(key, vars) {
      let text = this.lookup(key);
      if (text === undefined) text = key;
      if (vars) {
        for (const name of Object.keys(vars)) {
          text = text.split('{' + name + '}').join(String(vars[name]));
        }
      }
      return text;
    }
  };

  const t = (key, vars) => i18n.t(key, vars);
  const $ = (selector, root = document) => root.querySelector(selector);

  const mobileQuery = window.matchMedia
    ? window.matchMedia('(max-width: 860px)')
    : { matches: false, addEventListener: null, addListener: null };

  CP.version = '0.2';
  CP.state = state;
  CP.i18n = i18n;
  CP.t = t;
  CP.isLowEnd = () => state.lowEnd;

  /* ---------- i18n ---------- */

  const I18N_ATTRS = [
    ['data-i18n', null],
    ['data-i18n-title', 'title'],
    ['data-i18n-aria-label', 'aria-label'],
    ['data-i18n-placeholder', 'placeholder']
  ];

  function applyI18n(root) {
    if (!root || typeof root.querySelectorAll !== 'function') return;
    for (const pair of I18N_ATTRS) {
      const selector = '[' + pair[0] + ']';
      const attribute = pair[1];
      root.querySelectorAll(selector).forEach((node) => {
        const key = node.getAttribute(pair[0]);
        const value = i18n.lookup(key);
        if (value === undefined) return;
        if (attribute) {
          node.setAttribute(attribute, value);
        } else if (node.children.length === 0) {
          node.textContent = value;
        }
      });
    }
  }

  function setLocale(locale) {
    const requested = typeof locale === 'string' && locale ? locale : 'pt-BR';
    i18n.locale = i18n.dicts[requested] ? requested : 'pt-BR';
    document.documentElement.lang = i18n.locale;
    storage.set('locale', i18n.locale);
    applyI18n(document);
    updateMotionUI();
    updateLowEndUI();
    syncSidebar();
    renderNav();
    updatePageChrome();
    document.dispatchEvent(new CustomEvent('cp:locale', { detail: { locale: i18n.locale } }));
  }

  /* ---------- tema ---------- */

  function setTheme(name) {
    if (typeof name !== 'string' || name === '') return;
    const themes = window.CarbonThemes;
    const delegated = Boolean(themes && typeof themes.applyTheme === 'function');
    if (delegated) themes.applyTheme(name);
    else document.documentElement.dataset.theme = name;

    state.theme = document.documentElement.dataset.theme || name;
    storage.set('theme', state.theme);
    if (!delegated) {
      document.dispatchEvent(new CustomEvent('cp:theme', { detail: { theme: state.theme } }));
    }
  }

  /* ---------- movimento ---------- */

  function updateMotionUI() {
    const key = MOTION_KEYS[state.motion] || MOTION_KEYS.full;
    const label = $('#motion-label');
    const button = $('#motion-toggle');
    if (label) {
      label.textContent = t(key);
      label.setAttribute('data-i18n', key);
    }
    if (button) {
      button.title = t(key);
      button.setAttribute('aria-label', t(key));
      button.setAttribute('data-i18n-title', key);
      button.setAttribute('data-i18n-aria-label', key);
    }
  }

  function applyMotion(level, options) {
    const opts = options || {};
    const next = MOTION_LEVELS.indexOf(level) !== -1 ? level : 'full';
    state.motion = next;
    for (const candidate of MOTION_LEVELS) {
      document.body.classList.toggle('motion-' + candidate, candidate === next);
    }
    if (opts.persist !== false) storage.set('motion', next);
    updateMotionUI();
    buildParticles();
    document.dispatchEvent(new CustomEvent('cp:motion', { detail: { level: next } }));
  }

  function setMotion(level) {
    applyMotion(level);
  }

  /* ---------- Super Low-End ---------- */

  function updateLowEndUI() {
    const key = state.lowEnd ? 'shell.lowEnd.on' : 'shell.lowEnd.off';
    const label = $('#lowend-label');
    const button = $('#lowend-toggle');
    if (label) {
      label.textContent = t(key);
      label.setAttribute('data-i18n', key);
    }
    if (button) {
      button.title = t(key);
      button.setAttribute('aria-label', t(key));
      button.setAttribute('data-i18n-title', key);
      button.setAttribute('data-i18n-aria-label', key);
      button.setAttribute('aria-pressed', String(state.lowEnd));
    }
  }

  function applyLowEnd(enabled, options) {
    const opts = options || {};
    state.lowEnd = Boolean(enabled);
    document.body.classList.toggle('super-low-end', state.lowEnd);
    if (opts.persist !== false) storage.set('lowEnd', state.lowEnd ? '1' : '0');
    updateLowEndUI();
    buildParticles();
    document.dispatchEvent(new CustomEvent('cp:lowend', { detail: { enabled: state.lowEnd } }));
  }

  function setLowEnd(enabled) {
    applyLowEnd(enabled);
  }

  /* ---------- partículas com teto ---------- */

  function buildParticles() {
    const host = $('#ambient');
    if (!host) return;
    host.replaceChildren();

    const reducedBySystem = window.matchMedia
      ? window.matchMedia('(prefers-reduced-motion: reduce)').matches
      : false;
    if (state.lowEnd || state.motion !== 'full' || reducedBySystem) return;

    const count = Math.min(MAX_PARTICLES, Math.max(3, Math.round(window.innerWidth / 220)));
    const fragment = document.createDocumentFragment();
    for (let index = 0; index < count; index += 1) {
      const particle = document.createElement('span');
      const size = 2 + Math.random() * 4;
      particle.style.setProperty('--x', (Math.random() * 100).toFixed(2) + '%');
      particle.style.setProperty('--y', (Math.random() * 100).toFixed(2) + '%');
      particle.style.setProperty('--s', size.toFixed(1) + 'px');
      particle.style.setProperty('--dx', (Math.random() * 120 - 60).toFixed(0) + 'px');
      particle.style.setProperty('--dy', (-60 - Math.random() * 120).toFixed(0) + 'px');
      particle.style.setProperty('--drift-dur', (14 + Math.random() * 16).toFixed(1) + 's');
      particle.style.setProperty('--delay', (-Math.random() * 20).toFixed(1) + 's');
      fragment.appendChild(particle);
    }
    host.appendChild(fragment);
  }

  /* ---------- visibilidade ---------- */

  function syncVisibility(dispatch) {
    document.body.classList.toggle('is-hidden', document.hidden);
    if (dispatch !== false) {
      document.dispatchEvent(new CustomEvent('cp:visibility', { detail: { hidden: document.hidden } }));
    }
  }

  /* ---------- shell ---------- */

  function closeSidebar(focusMenu) {
    document.body.classList.remove('sidebar-open');
    syncSidebar();
    if (focusMenu) {
      const menu = $('#menu-btn');
      if (menu) menu.focus();
    }
  }

  function syncSidebar() {
    const menu = $('#menu-btn');
    const icon = $('#menu-icon');
    const sidebar = $('#sidebar');
    const mobile = mobileQuery.matches;
    const open = document.body.classList.contains('sidebar-open');

    document.body.classList.toggle('sidebar-collapsed', state.collapsed);

    if (menu) {
      menu.setAttribute('aria-expanded', String(mobile ? open : !state.collapsed));
      const key = mobile
        ? (open ? 'shell.sidebar.close' : 'shell.sidebar.open')
        : (state.collapsed ? 'shell.sidebar.expand' : 'shell.sidebar.collapse');
      menu.setAttribute('aria-label', t(key));
      menu.setAttribute('data-i18n-aria-label', key);
    }

    if (icon) icon.textContent = mobile && open ? '✕' : '☰';

    if (sidebar) {
      if (mobile && !open) sidebar.setAttribute('inert', '');
      else sidebar.removeAttribute('inert');
    }
  }

  function bindShell() {
    const menu = $('#menu-btn');
    const backdrop = $('#sidebar-backdrop');
    const motionButton = $('#motion-toggle');
    const lowEndButton = $('#lowend-toggle');

    if (menu) {
      menu.addEventListener('click', () => {
        if (mobileQuery.matches) {
          const open = !document.body.classList.contains('sidebar-open');
          document.body.classList.toggle('sidebar-open', open);
          syncSidebar();
          if (open) {
            const first = $('#nav .nav-item');
            if (first) first.focus({ preventScroll: true });
          }
        } else {
          state.collapsed = !state.collapsed;
          storage.set('collapsed', state.collapsed ? '1' : '0');
          syncSidebar();
        }
      });
    }

    if (backdrop) {
      backdrop.addEventListener('click', () => closeSidebar(true));
    }

    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && document.body.classList.contains('sidebar-open')) {
        closeSidebar(true);
      }
    });

    if (motionButton) {
      motionButton.addEventListener('click', () => {
        const index = MOTION_LEVELS.indexOf(state.motion);
        setMotion(MOTION_LEVELS[(index + 1) % MOTION_LEVELS.length]);
      });
    }

    if (lowEndButton) {
      lowEndButton.addEventListener('click', () => setLowEnd(!state.lowEnd));
    }

    const onThemeChange = (event) => {
      const detail = event && event.detail ? event.detail : {};
      const theme = detail.theme || document.documentElement.dataset.theme || state.theme;
      state.theme = theme;
      document.dispatchEvent(new CustomEvent('cp:theme', { detail: { theme } }));
    };
    document.addEventListener('cp:themechange', onThemeChange);
    document.addEventListener('carbon:theme', onThemeChange);

    const onMobileChange = () => {
      document.body.classList.remove('sidebar-open');
      syncSidebar();
    };
    if (mobileQuery.addEventListener) mobileQuery.addEventListener('change', onMobileChange);
    else if (mobileQuery.addListener) mobileQuery.addListener(onMobileChange);

    document.addEventListener('visibilitychange', () => syncVisibility(true));

    let resizeTimer = 0;
    window.addEventListener('resize', () => {
      window.clearTimeout(resizeTimer);
      resizeTimer = window.setTimeout(buildParticles, 250);
    }, { passive: true });
  }

  /* ---------- API local ---------- */

  CP.api = async (path, options) => {
    const opts = options || {};
    const method = String(opts.method || 'GET').toUpperCase();
    const headers = Object.assign({ Accept: 'application/json' }, opts.headers || {});
    let body = opts.body;
    if (body !== undefined && body !== null && typeof body !== 'string') {
      headers['Content-Type'] = 'application/json';
      body = JSON.stringify(body);
    }
    if (method !== 'GET' && method !== 'HEAD') headers['X-Carbon'] = '1';

    const request = { method, headers, body, cache: 'no-store' };
    if (opts.signal) request.signal = opts.signal;
    const response = await fetch(path, request);
    const text = await response.text();
    let data = null;
    if (text) {
      try {
        data = JSON.parse(text);
      } catch (error) {
        throw new Error('Resposta inválida do servidor (' + response.status + ').');
      }
    }
    if (!response.ok) {
      const message = data && data.message ? data.message : 'HTTP ' + response.status;
      const failure = new Error(message);
      failure.status = response.status;
      failure.data = data;
      throw failure;
    }
    return data;
  };

  /* ---------- edição / planos ---------- */

  let editionRequest = null;

  function pageFeature(id) {
    return Object.prototype.hasOwnProperty.call(PAGE_FEATURES, id) ? PAGE_FEATURES[id] : null;
  }

  function isPageLocked(id) {
    const feature = pageFeature(id);
    if (!feature || !state.edition || !state.edition.features) return false;
    return !state.edition.features.has(feature);
  }

  function planLabel(edition) {
    if (!edition) return '';
    return edition.free ? edition.name : 'Painel ' + edition.name;
  }

  function requiredEdition(feature) {
    const editions = state.edition && Array.isArray(state.edition.editions)
      ? state.edition.editions
      : [];
    for (const item of editions) {
      const features = Array.isArray(item.features) ? item.features : [];
      if (features.some((entry) => entry && entry.id === feature)) return item;
    }
    return null;
  }

  function currentEditionInfo() {
    if (!state.edition) return null;
    const editions = Array.isArray(state.edition.editions) ? state.edition.editions : [];
    return editions.find((item) => item.id === state.edition.id) || null;
  }

  function loadEdition() {
    if (editionRequest) return editionRequest;
    editionRequest = (async () => {
      try {
        const data = await CP.api('/api/edition');
        if (!data || !data.edition) return;
        const editions = Array.isArray(data.editions) ? data.editions : [];
        const current = editions.find((item) => item.id === data.edition) || null;
        const features = new Set();
        if (current && Array.isArray(current.features)) {
          for (const feature of current.features) {
            if (feature && feature.id) features.add(feature.id);
          }
        }
        state.edition = {
          id: String(data.edition),
          name: data.edition_name || (current ? current.name : String(data.edition)),
          features,
          editions
        };
      } catch (error) {
        /* API indisponível: sem bloqueio, o app continua funcionando inteiro. */
        state.edition = null;
        console.warn('Carbon Pulse: /api/edition indisponível; bloqueios de plano desativados.', error);
      } finally {
        renderNav();
      }
    })();
    return editionRequest;
  }

  function upgradeCard(page) {
    const required = requiredEdition(pageFeature(page.id));
    const current = currentEditionInfo();
    const currentName = current
      ? planLabel(current)
      : (state.edition ? state.edition.name : '');

    const card = document.createElement('section');
    card.className = 'upgrade-card';

    const icon = document.createElement('span');
    icon.className = 'upgrade-icon';
    icon.setAttribute('aria-hidden', 'true');
    icon.textContent = '🔒';

    const title = document.createElement('h2');
    title.className = 'upgrade-title';
    title.textContent = 'Essa ferramenta faz parte de um plano maior';

    const text = document.createElement('p');
    text.className = 'upgrade-text';
    text.textContent = required
      ? 'Para desbloquear ' + pageTitle(page) + ', você precisa do ' + planLabel(required) + '.'
      : 'Para desbloquear ' + pageTitle(page) + ', você precisa de um plano maior.';

    const muted = document.createElement('p');
    muted.className = 'upgrade-muted';
    muted.textContent = 'Seu plano atual: ' + (currentName || 'Não disponível') + '.';

    const action = document.createElement('a');
    action.className = 'btn upgrade-action';
    action.href = '#/edition';
    action.textContent = 'Ver planos e desbloquear';

    card.append(icon, title, text, muted, action);
    return card;
  }

  /* ---------- páginas ---------- */

  const pages = new Map();
  let currentPageId = null;
  let cleanupCurrent = null;
  let renderToken = 0;

  function pageTitle(page) {
    if (!page) return t('app.title');
    if (page.tituloKey) {
      const translated = i18n.lookup(page.tituloKey);
      if (translated !== undefined) return translated;
    }
    return page.titulo;
  }

  /* Ícones monocromáticos da navegação, por id de página.
     São glifos geométricos de texto simples para o menu ficar uniforme;
     se a página tiver entrada aqui, o campo "icone" dela é ignorado. */
  const NAV_ICONS = {
    dashboard: '◉',
    cpu: '▣',
    gpu: '▦',
    network: '⌁',
    optimizer: '⚡',
    ram: '▤',
    rescue: '✚',
    startup: '⟳',
    storage: '▥',
    battery: '◫',
    settings: '⚙'
  };

  function renderNav() {
    const nav = $('#nav');
    if (!nav) return;
    const fragment = document.createDocumentFragment();
    const prioridade = (id) => (id === 'dashboard' ? 0 : id === 'settings' ? 2 : 1);
    const orderedPages = Array.from(pages.values()).sort((a, b) =>
      prioridade(a.id) - prioridade(b.id));
    for (const page of orderedPages) {
      const title = pageTitle(page);
      const locked = isPageLocked(page.id);
      const link = document.createElement('a');
      link.className = locked ? 'nav-item nav-locked' : 'nav-item';
      link.href = '#/' + encodeURIComponent(page.id);
      link.dataset.page = page.id;
      link.title = title;
      link.setAttribute('aria-label', title);
      if (page.id === currentPageId) link.setAttribute('aria-current', 'page');

      const icon = document.createElement('span');
      icon.className = 'nav-icon';
      icon.setAttribute('aria-hidden', 'true');
      /* símbolo monocromático do mapa; sem entrada, usa o ícone da página.
         Página fora do plano atual mostra o cadeado. */
      icon.textContent = locked ? '🔒' : (NAV_ICONS[page.id] || page.icone || '•');

      const label = document.createElement('span');
      label.className = 'nav-label';
      label.textContent = title;

      link.append(icon, label);
      fragment.appendChild(link);
    }
    nav.replaceChildren(fragment);
  }

  function updateNavActive() {
    const links = document.querySelectorAll('#nav .nav-item');
    links.forEach((link) => {
      if (link.dataset.page === currentPageId) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    });
  }

  function registerPage(page) {
    if (!page || typeof page.id !== 'string' || page.id.trim() === '' || typeof page.render !== 'function') {
      console.warn('Carbon Pulse: registerPage exige { id, titulo, icone, render }.');
      return false;
    }
    const id = page.id.trim();
    pages.set(id, {
      id,
      titulo: typeof page.titulo === 'string' && page.titulo ? page.titulo : id,
      tituloKey: typeof page.tituloKey === 'string' && page.tituloKey ? page.tituloKey : null,
      icone: typeof page.icone === 'string' && page.icone ? page.icone : '•',
      render: page.render,
      destroy: typeof page.destroy === 'function' ? page.destroy : null
    });
    renderNav();
    return true;
  }

  function updatePageChrome() {
    const title = $('#page-title');
    const page = currentPageId ? pages.get(currentPageId) : null;
    if (page) {
      const text = pageTitle(page);
      if (title) title.textContent = text;
      document.title = text + ' • ' + t('app.title');
    } else {
      if (title) title.textContent = t('app.title');
      document.title = t('app.title');
    }
  }

  function notice(message, tone) {
    const box = document.createElement('div');
    box.className = 'notice';
    if (tone) box.dataset.tone = tone;
    const text = document.createElement('p');
    text.textContent = message;
    box.appendChild(text);
    return box;
  }

  async function showPage(id) {
    const content = $('#page-content');
    if (!content) return;

    /* Espera a edição atual (vem da API local) para decidir o bloqueio.
       Se a API falhar, loadEdition resolve sem bloqueio. */
    try {
      await loadEdition();
    } catch (error) {
      /* sem bloqueio */
    }

    const page = pages.get(id);
    const previous = currentPageId ? pages.get(currentPageId) : null;

    if (cleanupCurrent) {
      try {
        cleanupCurrent();
      } catch (error) {
        console.error('Carbon Pulse: erro ao limpar página anterior.', error);
      }
      cleanupCurrent = null;
    }
    if (previous && typeof previous.destroy === 'function') {
      try {
        previous.destroy();
      } catch (error) {
        console.error('Carbon Pulse: erro no destroy da página anterior.', error);
      }
    }

    currentPageId = page ? id : null;
    updateNavActive();
    updatePageChrome();
    content.replaceChildren();
    if (mobileQuery.matches) {
      const sidebar = $('#sidebar');
      const cameFromSidebar = Boolean(sidebar && document.activeElement && sidebar.contains(document.activeElement));
      closeSidebar(false);
      if (cameFromSidebar) {
        const heading = $('#page-title');
        if (heading) heading.focus({ preventScroll: true });
      }
    }

    if (!page) {
      content.appendChild(notice(t('page.notFound'), 'danger'));
      return;
    }

    /* Página fora do plano atual: não renderiza, mostra o cartão de upgrade. */
    if (isPageLocked(page.id)) {
      renderToken += 1; /* invalida render assíncrono pendente da página anterior */
      content.appendChild(upgradeCard(page));
      return;
    }

    const host = document.createElement('div');
    host.className = 'page';
    content.appendChild(host);

    const token = (renderToken += 1);
    try {
      const result = page.render(host);
      if (result && typeof result.then === 'function') {
        const resolved = await result;
        if (token !== renderToken) {
          if (typeof resolved === 'function') resolved();
          return;
        }
        if (typeof resolved === 'function') cleanupCurrent = resolved;
      } else if (typeof result === 'function') {
        cleanupCurrent = result;
      }
    } catch (error) {
      console.error('Carbon Pulse: falha ao renderizar página.', error);
      if (token === renderToken) {
        host.replaceChildren();
        const detail = error && error.message ? ' (' + error.message + ')' : '';
        host.appendChild(notice(t('page.error') + detail, 'danger'));
      }
    }
  }

  function showNoPages() {
    const content = $('#page-content');
    if (!content) return;
    content.replaceChildren(notice(t('page.empty'), 'danger'));
    currentPageId = null;
    updateNavActive();
    updatePageChrome();
  }

  function route() {
    const raw = window.location.hash || '';
    let id = '';
    if (raw.startsWith('#/')) {
      try {
        id = decodeURIComponent(raw.slice(2));
      } catch (error) {
        id = raw.slice(2);
      }
    }

    if (!id) {
      if (pages.size === 0) {
        showNoPages();
        return;
      }
      const fallback = pages.has('dashboard') ? 'dashboard' : pages.keys().next().value;
      try {
        window.history.replaceState(null, '', '#/' + encodeURIComponent(fallback));
      } catch (error) {
        /* alguns contextos não permitem alterar o histórico: segue sem hash */
      }
      showPage(fallback);
      return;
    }

    showPage(id);
  }

  function navigate(id) {
    if (typeof id !== 'string' || id === '') return;
    const target = '#/' + encodeURIComponent(id);
    if (window.location.hash === target) showPage(id);
    else window.location.hash = target;
  }

  CP.registerPage = registerPage;
  CP.navigate = navigate;
  CP.setLocale = setLocale;
  CP.setTheme = setTheme;
  CP.setMotion = setMotion;
  CP.setLowEnd = setLowEnd;
  CP.getPages = () => Array.from(pages.values()).map((page) => ({
    id: page.id,
    titulo: pageTitle(page),
    icone: page.icone
  }));

  /* ---------- carregamento dinâmico ---------- */

  const loadedScripts = new Set();

  function normalizePageName(raw) {
    if (typeof raw !== 'string') return null;
    let name = raw.trim();
    if (name === '') return null;
    while (name.startsWith('./')) name = name.slice(2);
    while (name.startsWith('/')) name = name.slice(1);
    if (name.startsWith('pages/')) name = name.slice(6);
    if (name === '' || name.includes('..') || name.includes('\\') || name.includes(':')) return null;

    const allowed = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-/.';
    for (const char of name) {
      if (!allowed.includes(char)) return null;
    }

    if (!name.endsWith('.js')) name += '.js';
    const file = name.slice(name.lastIndexOf('/') + 1);
    if (file === '' || file === '.js') return null;
    return name;
  }

  function loadPageScript(name) {
    return new Promise((resolve) => {
      if (loadedScripts.has(name)) {
        resolve(true);
        return;
      }
      loadedScripts.add(name);
      const script = document.createElement('script');
      script.src = 'pages/' + name;
      script.async = false;
      script.dataset.cpPage = name;
      script.addEventListener('load', () => resolve(true), { once: true });
      script.addEventListener('error', () => {
        console.warn('Carbon Pulse: falha ao carregar ' + script.src);
        resolve(false);
      }, { once: true });
      document.body.appendChild(script);
    });
  }

  async function loadPageScripts() {
    let list = ['dashboard'];
    try {
      const response = await fetch('/api/pages', { headers: { Accept: 'application/json' }, cache: 'no-store' });
      if (response.ok) {
        const data = await response.json();
        if (data && Array.isArray(data.pages) && data.pages.length > 0) list = data.pages;
      }
    } catch (error) {
      console.warn('Carbon Pulse: /api/pages indisponível; carregando dashboard.', error);
    }

    const seen = new Set();
    for (const raw of list) {
      const name = normalizePageName(raw);
      if (!name || seen.has(name)) continue;
      seen.add(name);
      await loadPageScript(name);
    }
  }

  /* ---------- inicialização ---------- */

  function init() {
    const reduced = window.matchMedia
      ? window.matchMedia('(prefers-reduced-motion: reduce)').matches
      : false;

    const storedLocale = storage.get('locale', 'pt-BR');
    i18n.locale = i18n.dicts[storedLocale] ? storedLocale : 'pt-BR';
    const storedMotion = storage.get('motion', '');
    state.motion = MOTION_LEVELS.indexOf(storedMotion) !== -1
      ? storedMotion
      : (reduced ? 'reduced' : 'full');
    state.lowEnd = storage.get('lowEnd', '0') === '1';
    state.collapsed = storage.get('collapsed', '0') === '1';
    const storedTheme = storage.get('theme', 'christmas');
    state.theme = window.CarbonThemes && typeof window.CarbonThemes.getCurrentTheme === 'function'
      ? window.CarbonThemes.getCurrentTheme()
      : storedTheme;

    document.documentElement.lang = i18n.locale;
    document.documentElement.dataset.theme = state.theme;
    for (const level of MOTION_LEVELS) {
      document.body.classList.toggle('motion-' + level, level === state.motion);
    }
    document.body.classList.toggle('super-low-end', state.lowEnd);
    document.body.classList.toggle('sidebar-collapsed', state.collapsed);

    bindShell();
    applyI18n(document);
    updateMotionUI();
    updateLowEndUI();
    syncSidebar();
    syncVisibility(false);
    buildParticles();

    /* Busca a edição atual logo no início; o menu e as páginas usam depois. */
    loadEdition();

    loadPageScripts()
      .then(() => {
        route();
        window.addEventListener('hashchange', route);
      })
      .catch((error) => {
        console.error('Carbon Pulse: falha ao carregar páginas.', error);
        showNoPages();
      });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init, { once: true });
  } else {
    init();
  }
})();
