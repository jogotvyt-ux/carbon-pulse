/*
 * CARBON PULSE v0.2 • @estais_bem_morto
 * Página Memória RAM (A4)
 *
 * Consome as rotas do módulo src/memory/ram_cleaner.py:
 *   GET  /api/ram_status            -> memória real, configuração e decisão da automação
 *   POST /api/ram_clean             -> {"mode": "inteligente"|"avancado"|"automatico",
 *                                      "confirm_advanced": bool, "config": {...}}
 *   GET  /api/ram_auto_config       -> configuração da automação
 *   POST /api/ram_auto_config_save  -> {"config": {...}}
 *   GET  /api/ram_history           -> últimas limpezas registradas
 *
 * A vitrine "Processos com mais RAM" apenas lê a rota já existente do
 * gerenciador de processos (nada é alterado por ela):
 *   GET  /api/processes             -> processos reais com RAM em MB
 *
 * Integração com o shell (A3): usa CP.registerPage({ id, titulo, tituloKey,
 * icone, render }) e devolve a função de limpeza no render. Também expõe
 * window.CarbonPages.ram com mount/unmount para compatibilidade.
 *
 * Nada é inventado: campo ausente vira "Não disponível". O modo avançado
 * (API não documentada) só roda depois de um aviso e de confirmação.
 */
(function () {
  "use strict";

  const API = {
    status: "/api/ram_status",
    clean: "/api/ram_clean",
    config: "/api/ram_auto_config",
    configSave: "/api/ram_auto_config_save",
    history: "/api/ram_history",
    processes: "/api/processes"
  };

  const REFRESH_MS = 15000;
  const GAUGE_TICKS = 44;
  const TOP_PROCESSES = 6;

  const MODE_LABELS = {
    inteligente: "Inteligente",
    avancado: "Avançado",
    automatico: "Automático"
  };

  const STRINGS = {
    "ram.title": "Memória RAM",
    "ram.subtitle": "Veja quanto da sua memória está em uso e libere espaço com segurança.",
    "ram.refresh": "Atualizar",
    "ram.admin": "Administrador",
    "ram.no_admin": "Sem elevação",
    "ram.load": "Uso de RAM",
    "ram.hero_hint": "a marca na barra é o limite da limpeza inteligente",
    "ram.gauge_caption": "em uso",
    "ram.used_of": "{used} de {total} em uso",
    "ram.of_total": "de {total}",
    "ram.total": "Total",
    "ram.used": "Usada",
    "ram.available": "Disponível",
    "ram.cache": "Cache do sistema",
    "ram.commit": "Commit",
    "ram.commit_hint": "{used} de {limit}",
    "ram.standby": "Standby",
    "ram.modified": "Modified",
    "ram.free_now": "Limpar RAM agora",
    "ram.smart": "Limpeza inteligente",
    "ram.advanced": "Modo avançado",
    "ram.actions_note": "O modo inteligente só age quando a RAM passa do limite. Nenhum modo promete liberar toda a memória.",
    "ram.advanced_title": "Atenção: modo avançado",
    "ram.advanced_warning": "O modo avançado usa NtSetSystemInformation (SystemMemoryListInformation) para esvaziar a standby list. Essa API NÃO é documentada pela Microsoft: pode mudar sem aviso e forçar o recarregamento de páginas do disco. Use com consciência.",
    "ram.advanced_confirm": "Entendi o risco e quero continuar",
    "ram.advanced_run": "Limpar standby list agora",
    "ram.advanced_admin": "A standby list exige administrador.",
    "ram.result_title": "Resultado da limpeza",
    "ram.before": "Antes",
    "ram.after": "Depois",
    "ram.compare_title": "Memória disponível",
    "ram.freed": "Diferença real",
    "ram.processes": "Processos ajustados",
    "ram.processes_skipped": "Ignorados",
    "ram.processes_failed": "Falhas",
    "ram.duration": "Duração",
    "ram.cache_done": "Cache do sistema",
    "ram.standby_done": "Standby list",
    "ram.cleared": "limpo",
    "ram.not_cleared": "não limpo",
    "ram.procs_title": "Processos com mais RAM",
    "ram.procs_note": "As barras comparam os processos entre si.",
    "ram.procs_empty": "Nenhum processo com leitura de RAM disponível.",
    "ram.auto_title": "Automação",
    "ram.auto_enabled": "Ativar limpeza automática",
    "ram.auto_threshold": "Limite de RAM (%)",
    "ram.auto_interval": "Intervalo mínimo (min)",
    "ram.auto_window": "Horário permitido",
    "ram.save": "Salvar automação",
    "ram.saved": "Configuração salva.",
    "ram.history": "Histórico de limpezas",
    "ram.history_empty": "Nenhuma limpeza registrada ainda.",
    "ram.loading": "Carregando…",
    "ram.working": "Limpando…",
    "ram.error": "Falha ao falar com o servidor local.",
    "ram.no_gain_hint": "Sem ganho relevante: o Windows já gerencia a memória sozinho.",
    "ram.mode": "Modo",
    "common.unavailable": "Não disponível"
  };

  /* ---------------------------------------------------------------- i18n */

  function t(key, vars) {
    let text;
    const CP = window.CP;
    if (CP && CP.i18n && typeof CP.i18n.lookup === "function") text = CP.i18n.lookup(key);
    if (text === undefined) text = STRINGS[key] !== undefined ? STRINGS[key] : key;
    if (vars) {
      for (const name of Object.keys(vars)) text = text.split("{" + name + "}").join(String(vars[name]));
    }
    return text;
  }

  function registerStrings() {
    const CP = window.CP;
    if (CP && CP.i18n && typeof CP.i18n.add === "function") CP.i18n.add("pt-BR", STRINGS);
  }

  function applyI18n(root) {
    if (!root || typeof root.querySelectorAll !== "function") return;
    root.querySelectorAll("[data-i18n]").forEach((node) => {
      if (node.children.length === 0) node.textContent = t(node.getAttribute("data-i18n"));
    });
    root.querySelectorAll("[data-i18n-aria-label]").forEach((node) => {
      node.setAttribute("aria-label", t(node.getAttribute("data-i18n-aria-label")));
    });
  }

  /* ------------------------------------------------------------ utilidades */

  const $ = (selector, root) => (root || document).querySelector(selector);
  const $$ = (selector, root) => Array.from((root || document).querySelectorAll(selector));

  const numberFormat = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 1 });

  function mb(value) {
    if (value === null || value === undefined || Number.isNaN(Number(value))) return t("common.unavailable");
    return numberFormat.format(Number(value)) + " MB";
  }

  function pct(value) {
    if (value === null || value === undefined) return t("common.unavailable");
    return numberFormat.format(Number(value)) + "%";
  }

  async function api(path, payload) {
    const CP = window.CP;
    if (CP && typeof CP.api === "function") {
      return CP.api(path, payload === undefined ? {} : { method: "POST", body: payload });
    }
    const options = payload === undefined
      ? { cache: "no-store" }
      : {
          method: "POST",
          cache: "no-store",
          headers: { "Content-Type": "application/json", "X-Carbon": "1" },
          body: JSON.stringify(payload)
        };
    const response = await fetch(path, options);
    const text = await response.text();
    let data = null;
    if (text) {
      try { data = JSON.parse(text); } catch (error) { data = null; }
    }
    if (!response.ok) throw new Error((data && data.message) || "HTTP " + response.status);
    return data;
  }

  function ensureStyles() {
    if (document.querySelector('link[data-cp-page="ram"]')) return;
    const link = document.createElement("link");
    link.rel = "stylesheet";
    link.href = "css/ram.css";
    link.dataset.cpPage = "ram";
    document.head.appendChild(link);
  }

  function formatWhen(iso) {
    if (!iso) return t("common.unavailable");
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return String(iso);
    return date.toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
  }

  /* ---------------------------------------------------------------- página */

  function render(host) {
    ensureStyles();
    registerStrings();

    const ticks = Array.from({ length: GAUGE_TICKS }, (_, index) => '<i style="--i:' + index + '"></i>').join("");

    host.innerHTML = `
      <section class="ram-page" aria-labelledby="ram-title">
        <header class="ram-head">
          <div class="ram-head-text">
            <h2 class="ram-title" id="ram-title" data-i18n="ram.title">Memória RAM</h2>
            <p class="ram-sub" data-i18n="ram.subtitle"></p>
          </div>
          <div class="ram-head-actions">
            <span class="ram-badge" data-role="admin">—</span>
            <button type="button" class="ram-btn ram-btn-ghost ram-btn-refresh" data-action="refresh">
              <span class="ram-refresh-icon" aria-hidden="true">↻</span>
              <span data-i18n="ram.refresh">Atualizar</span>
            </button>
          </div>
        </header>

        <div class="ram-hero ram-panel">
          <div class="ram-gauge" data-role="gauge" data-tone="ok" data-known="false" aria-hidden="true">
            <div class="ram-gauge-ring" data-role="gauge-ring" style="--count:${GAUGE_TICKS}">${ticks}</div>
            <div class="ram-gauge-core">
              <strong class="ram-gauge-value" data-field="load">—</strong>
              <span class="ram-gauge-caption" data-i18n="ram.gauge_caption">em uso</span>
            </div>
          </div>
          <div class="ram-hero-info">
            <div class="ram-hero-top">
              <span class="ram-hero-label" data-i18n="ram.load">Uso de RAM</span>
              <span class="ram-hero-hint" data-i18n="ram.hero_hint"></span>
            </div>
            <p class="ram-hero-detail" data-field="used_of">—</p>
            <div class="ram-loadbar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0" data-role="loadbar" data-i18n-aria-label="ram.load">
              <i data-role="loadfill"></i>
            </div>
            <div class="ram-hero-chips">
              <span class="ram-chip"><em data-i18n="ram.available">Disponível</em><b data-field="available">—</b></span>
              <span class="ram-chip"><em data-i18n="ram.commit">Commit</em><b data-field="commit">—</b></span>
            </div>
          </div>
        </div>

        <div class="ram-actions">
          <button type="button" class="ram-btn ram-btn-primary ram-btn-xl" data-action="free-now" aria-busy="false">
            <span class="ram-btn-text" data-i18n="ram.free_now">Limpar RAM agora</span>
          </button>
          <div class="ram-actions-side">
            <button type="button" class="ram-btn ram-btn-ghost" data-action="smart" data-i18n="ram.smart">Limpeza inteligente</button>
            <button type="button" class="ram-btn ram-btn-danger" data-action="advanced-open" data-i18n="ram.advanced">Modo avançado</button>
          </div>
        </div>
        <p class="ram-note" data-i18n="ram.actions_note"></p>
        <p class="ram-status-line" data-role="status" role="status" aria-live="polite"></p>

        <div class="ram-warning" data-role="advanced-box" hidden>
          <strong class="ram-warning-title" data-i18n="ram.advanced_title">Atenção: modo avançado</strong>
          <p data-i18n="ram.advanced_warning"></p>
          <label class="ram-check">
            <input type="checkbox" data-role="advanced-confirm">
            <span data-i18n="ram.advanced_confirm">Entendi o risco e quero continuar</span>
          </label>
          <div class="ram-warning-actions">
            <button type="button" class="ram-btn ram-btn-danger" data-action="advanced-run" disabled data-i18n="ram.advanced_run">Limpar standby list agora</button>
            <span class="ram-warning-admin" data-role="advanced-admin" hidden data-i18n="ram.advanced_admin"></span>
          </div>
        </div>

        <section class="ram-result ram-panel" data-role="result" aria-live="polite" hidden>
          <div class="ram-result-head">
            <h3 class="ram-panel-title" data-i18n="ram.result_title">Resultado da limpeza</h3>
            <span class="ram-result-gain" data-role="result-gain" hidden></span>
          </div>
          <p class="ram-result-message" data-role="result-message"></p>
          <div class="ram-compare" data-role="compare" hidden>
            <span class="ram-compare-title" data-i18n="ram.compare_title">Memória disponível</span>
            <div class="ram-compare-rows" data-role="compare-rows"></div>
          </div>
          <div class="ram-result-grid" data-role="result-grid"></div>
          <ul class="ram-result-warnings" data-role="result-warnings"></ul>
        </section>

        <div class="ram-grid">
          <article class="ram-card ram-panel">
            <span class="ram-card-label" data-i18n="ram.available">Disponível</span>
            <strong class="ram-card-value" data-field="available">—</strong>
            <span class="ram-card-hint" data-field="total_hint">—</span>
          </article>
          <article class="ram-card ram-panel">
            <span class="ram-card-label" data-i18n="ram.used">Usada</span>
            <strong class="ram-card-value" data-field="used">—</strong>
            <span class="ram-card-hint" data-field="total">—</span>
          </article>
          <article class="ram-card ram-panel">
            <span class="ram-card-label" data-i18n="ram.cache">Cache do sistema</span>
            <strong class="ram-card-value" data-field="cache">—</strong>
          </article>
          <article class="ram-card ram-panel">
            <span class="ram-card-label" data-i18n="ram.commit">Commit</span>
            <strong class="ram-card-value" data-field="commit">—</strong>
            <span class="ram-card-hint" data-field="commit_hint">—</span>
          </article>
          <article class="ram-card ram-panel" data-role="standby-card">
            <span class="ram-card-label" data-i18n="ram.standby">Standby</span>
            <strong class="ram-card-value" data-field="standby">—</strong>
          </article>
          <article class="ram-card ram-panel" data-role="modified-card">
            <span class="ram-card-label" data-i18n="ram.modified">Modified</span>
            <strong class="ram-card-value" data-field="modified">—</strong>
          </article>
        </div>

        <section class="ram-panel ram-procs">
          <div class="ram-panel-head">
            <h3 class="ram-panel-title" data-i18n="ram.procs_title">Processos com mais RAM</h3>
            <span class="ram-panel-hint" data-i18n="ram.procs_note">As barras comparam os processos entre si.</span>
          </div>
          <ul class="ram-proc-list" data-role="procs"><li class="ram-proc-empty" data-i18n="ram.loading">Carregando…</li></ul>
        </section>

        <div class="ram-columns">
          <section class="ram-panel ram-auto">
            <h3 class="ram-panel-title" data-i18n="ram.auto_title">Automação</h3>
            <p class="ram-auto-reason" data-role="auto-reason">—</p>
            <form class="ram-form" data-role="auto-form" novalidate>
              <label class="ram-switch">
                <span data-i18n="ram.auto_enabled">Ativar limpeza automática</span>
                <input type="checkbox" data-config="enabled">
                <span class="ram-switch-track" aria-hidden="true"><i></i></span>
              </label>
              <div class="ram-form-fields">
                <label class="ram-field">
                  <span data-i18n="ram.auto_threshold">Limite de RAM (%)</span>
                  <input type="number" min="1" max="99" step="1" value="80" data-config="threshold_percent">
                </label>
                <label class="ram-field">
                  <span data-i18n="ram.auto_interval">Intervalo mínimo (min)</span>
                  <input type="number" min="1" max="1440" step="1" value="30" data-config="interval_min">
                </label>
              </div>
              <div class="ram-field ram-field-window">
                <span data-i18n="ram.auto_window">Horário permitido</span>
                <div class="ram-window-inputs">
                  <input type="time" value="00:00" data-config="window_start" aria-label="Início">
                  <span aria-hidden="true">–</span>
                  <input type="time" value="23:59" data-config="window_end" aria-label="Fim">
                </div>
              </div>
              <div class="ram-form-actions">
                <button type="submit" class="ram-btn ram-btn-primary" data-i18n="ram.save">Salvar automação</button>
                <span class="ram-form-status" data-role="form-status" role="status"></span>
              </div>
            </form>
          </section>

          <section class="ram-panel ram-history-panel">
            <h3 class="ram-panel-title" data-i18n="ram.history">Histórico de limpezas</h3>
            <ul class="ram-history" data-role="history"><li class="ram-history-empty" data-i18n="ram.loading">Carregando…</li></ul>
          </section>
        </div>
      </section>`;

    applyI18n(host);

    const refs = {
      admin: $('[data-role="admin"]', host),
      gauge: $('[data-role="gauge"]', host),
      gaugeRing: $('[data-role="gauge-ring"]', host),
      loadbar: $('[data-role="loadbar"]', host),
      loadfill: $('[data-role="loadfill"]', host),
      advancedBox: $('[data-role="advanced-box"]', host),
      advancedConfirm: $('[data-role="advanced-confirm"]', host),
      advancedRun: $('[data-action="advanced-run"]', host),
      advancedAdmin: $('[data-role="advanced-admin"]', host),
      result: $('[data-role="result"]', host),
      resultGain: $('[data-role="result-gain"]', host),
      resultMessage: $('[data-role="result-message"]', host),
      compare: $('[data-role="compare"]', host),
      compareRows: $('[data-role="compare-rows"]', host),
      resultGrid: $('[data-role="result-grid"]', host),
      resultWarnings: $('[data-role="result-warnings"]', host),
      procs: $('[data-role="procs"]', host),
      autoReason: $('[data-role="auto-reason"]', host),
      autoForm: $('[data-role="auto-form"]', host),
      formStatus: $('[data-role="form-status"]', host),
      history: $('[data-role="history"]', host),
      status: $('[data-role="status"]', host),
      smart: $('[data-action="smart"]', host),
      freeNow: $('[data-action="free-now"]', host),
      advancedOpen: $('[data-action="advanced-open"]', host),
      refresh: $('[data-action="refresh"]', host)
    };

    const gaugeTicks = refs.gaugeRing ? $$("i", refs.gaugeRing) : [];

    const state = {
      busy: false,
      admin: false,
      formDirty: false,
      procsToken: 0,
      timer: 0,
      disposed: false
    };

    /* -------------------------------------------------------- renderização */

    function setField(name, value) {
      $$('[data-field="' + name + '"]', host).forEach((node) => { node.textContent = value; });
    }

    function setStatus(message, tone) {
      refs.status.textContent = message || "";
      refs.status.dataset.tone = tone || "";
    }

    function setAdmin(admin) {
      state.admin = Boolean(admin);
      refs.admin.textContent = state.admin ? t("ram.admin") : t("ram.no_admin");
      refs.admin.dataset.admin = String(state.admin);
      refs.advancedAdmin.hidden = state.admin;
      refs.advancedRun.disabled = !state.admin || !refs.advancedConfirm.checked;
    }

    function toneForLoad(load) {
      const value = Number(load);
      if (!Number.isFinite(value)) return "ok";
      if (value >= 85) return "high";
      if (value >= 65) return "warn";
      return "ok";
    }

    function renderMemory(memory) {
      const data = memory || {};
      const load = data.load_percent;
      const known = load !== null && load !== undefined && Number.isFinite(Number(load));
      const safeLoad = known ? Math.min(100, Math.max(0, Number(load))) : 0;

      setField("load", known ? pct(safeLoad) : t("common.unavailable"));
      setField("available", mb(data.available_mb));
      setField("used", mb(data.used_mb));
      setField("total", data.total_mb === undefined
        ? t("common.unavailable")
        : t("ram.total") + ": " + mb(data.total_mb));
      setField("total_hint", data.total_mb === undefined
        ? ""
        : t("ram.of_total", { total: mb(data.total_mb) }));
      setField("used_of", data.total_mb === undefined
        ? "—"
        : t("ram.used_of", { used: mb(data.used_mb), total: mb(data.total_mb) }));
      setField("cache", mb(data.cache_mb));
      setField("commit", mb(data.commit_used_mb));
      setField("commit_hint", data.commit_limit_mb === undefined
        ? ""
        : t("ram.commit_hint", { used: mb(data.commit_used_mb), limit: mb(data.commit_limit_mb) }));
      setField("standby", mb(data.standby_mb));
      setField("modified", mb(data.modified_mb));

      if (refs.gauge) {
        refs.gauge.dataset.known = String(known);
        refs.gauge.dataset.tone = known ? toneForLoad(safeLoad) : "ok";
        const filled = Math.round((safeLoad / 100) * gaugeTicks.length);
        gaugeTicks.forEach((tick, index) => {
          tick.classList.toggle("on", index < filled);
        });
      }

      refs.loadfill.style.transform = "scaleX(" + safeLoad / 100 + ")";
      refs.loadbar.setAttribute("aria-valuenow", String(Math.round(safeLoad)));
      refs.loadbar.setAttribute("aria-valuetext", known ? pct(safeLoad) : t("common.unavailable"));

      const standbyHidden = data.standby_mb === null || data.standby_mb === undefined;
      const modifiedHidden = data.modified_mb === null || data.modified_mb === undefined;
      $('[data-role="standby-card"]', host).hidden = standbyHidden;
      $('[data-role="modified-card"]', host).hidden = modifiedHidden;
    }

    function renderAuto(auto) {
      const reason = auto && auto.reason ? auto.reason : "—";
      refs.autoReason.textContent = reason;
      refs.autoReason.dataset.willClean = String(Boolean(auto && auto.should_clean));
    }

    function syncThresholdMarker() {
      if (!refs.loadbar || !refs.autoForm) return;
      const input = $('[data-config="threshold_percent"]', refs.autoForm);
      if (!input) return;
      const value = Math.min(100, Math.max(0, Number(input.value) || 80));
      refs.loadbar.style.setProperty("--ram-threshold", value + "%");
    }

    function fillForm(config) {
      if (config && !state.formDirty) {
        $$("[data-config]", refs.autoForm).forEach((node) => {
          const name = node.dataset.config;
          if (!(name in config)) return;
          if (node.type === "checkbox") node.checked = Boolean(config[name]);
          else node.value = String(config[name]);
        });
      }
      syncThresholdMarker();
    }

    function renderHistory(items) {
      refs.history.replaceChildren();
      if (!Array.isArray(items) || items.length === 0) {
        const empty = document.createElement("li");
        empty.className = "ram-history-empty";
        empty.textContent = t("ram.history_empty");
        refs.history.appendChild(empty);
        return;
      }
      for (const item of items) {
        const row = document.createElement("li");
        row.className = "ram-history-item";

        const when = document.createElement("span");
        when.className = "ram-history-when";
        when.textContent = formatWhen(item.ts);

        const mode = document.createElement("span");
        mode.className = "ram-history-mode";
        mode.textContent = MODE_LABELS[item.mode] || item.mode || "—";

        const freed = document.createElement("span");
        freed.className = "ram-history-freed";
        if (item.freed_mb === null || item.freed_mb === undefined) {
          freed.textContent = t("common.unavailable");
          freed.dataset.tone = "none";
        } else {
          const value = Number(item.freed_mb);
          freed.textContent = (value > 0 ? "+" : "") + numberFormat.format(value) + " MB";
          freed.dataset.tone = value > 0 ? "ok" : "muted";
        }

        row.append(when, mode, freed);
        refs.history.appendChild(row);
      }
    }

    function addResultCell(label, value, tone) {
      const cell = document.createElement("div");
      cell.className = "ram-result-cell";
      if (tone) cell.dataset.tone = tone;
      const name = document.createElement("span");
      name.textContent = label;
      const strong = document.createElement("strong");
      strong.textContent = value;
      cell.append(name, strong);
      refs.resultGrid.appendChild(cell);
    }

    function renderResult(result) {
      if (!result) return;
      refs.result.hidden = false;
      refs.result.dataset.tone = result.ok === false ? "danger" : result.gain ? "ok" : "warn";
      refs.resultMessage.textContent = result.message || "";

      const freed = Number(result.freed_mb);
      const hasFreed = Boolean(result.cleaned) && result.freed_mb !== null && result.freed_mb !== undefined && Number.isFinite(freed);
      refs.resultGain.hidden = !hasFreed;
      if (hasFreed) {
        refs.resultGain.textContent = (freed > 0 ? "+" : "") + mb(freed);
        refs.resultGain.dataset.tone = freed > 0.5 ? "ok" : "warn";
      }

      const before = result.before || null;
      const after = result.after || null;
      const showCompare = Boolean(result.cleaned && before && after);
      refs.compare.hidden = !showCompare;
      refs.compareRows.replaceChildren();
      if (showCompare) {
        const total = Number(after.total_mb || before.total_mb || 0);
        [
          ["before", t("ram.before"), before],
          ["after", t("ram.after"), after]
        ].forEach((entry) => {
          const phase = entry[0];
          const info = entry[2];
          const row = document.createElement("div");
          row.className = "ram-compare-row";
          row.dataset.phase = phase;

          const label = document.createElement("span");
          label.className = "ram-compare-label";
          label.textContent = entry[1];

          const track = document.createElement("div");
          track.className = "ram-compare-bar";
          track.setAttribute("aria-hidden", "true");
          const fill = document.createElement("i");
          track.appendChild(fill);

          const value = document.createElement("strong");
          value.className = "ram-compare-value";
          value.textContent = mb(info.available_mb);

          row.append(label, track, value);
          refs.compareRows.appendChild(row);

          const available = Number(info.available_mb);
          const hasValue = info.available_mb !== null && info.available_mb !== undefined && Number.isFinite(available);
          if (total > 0 && hasValue) {
            const share = Math.min(1, Math.max(0, available / total));
            window.requestAnimationFrame(() => {
              fill.style.transform = "scaleX(" + share.toFixed(3) + ")";
            });
          }
        });
      }

      refs.resultGrid.replaceChildren();
      if (result.cleaned) {
        addResultCell(t("ram.processes"), String(result.processes_trimmed || 0));
        if (result.processes_skipped !== undefined) addResultCell(t("ram.processes_skipped"), String(result.processes_skipped));
        if (result.processes_failed !== undefined) addResultCell(t("ram.processes_failed"), String(result.processes_failed));
        addResultCell(t("ram.cache_done"), result.cache_cleared ? t("ram.cleared") : t("ram.not_cleared"), result.cache_cleared ? "ok" : "muted");
        addResultCell(t("ram.standby_done"), result.standby_purged ? t("ram.cleared") : t("ram.not_cleared"), result.standby_purged ? "ok" : "muted");
        if (result.duration_ms !== undefined) addResultCell(t("ram.duration"), numberFormat.format(Number(result.duration_ms) / 1000) + " s");
      }

      refs.resultWarnings.replaceChildren();
      const warnings = Array.isArray(result.warnings) ? result.warnings.slice() : [];
      if (!warnings.length && result.cleaned && !result.gain) warnings.push(t("ram.no_gain_hint"));
      for (const warning of warnings) {
        const item = document.createElement("li");
        item.textContent = warning;
        refs.resultWarnings.appendChild(item);
      }
    }

    function renderProcesses(items, unavailable) {
      refs.procs.replaceChildren();
      const ranked = (Array.isArray(items) ? items : [])
        .filter((item) => item && item.ram_mb !== null && item.ram_mb !== undefined && Number.isFinite(Number(item.ram_mb)))
        .sort((a, b) => Number(b.ram_mb) - Number(a.ram_mb))
        .slice(0, TOP_PROCESSES);

      if (!ranked.length) {
        const empty = document.createElement("li");
        empty.className = "ram-proc-empty";
        empty.textContent = unavailable ? t("common.unavailable") : t("ram.procs_empty");
        refs.procs.appendChild(empty);
        return;
      }

      const max = Math.max(...ranked.map((item) => Number(item.ram_mb))) || 1;
      ranked.forEach((item, index) => {
        const row = document.createElement("li");
        row.className = "ram-proc-item";
        row.style.setProperty("--fill", Math.min(1, Math.max(0.02, Number(item.ram_mb) / max)).toFixed(3));

        const head = document.createElement("div");
        head.className = "ram-proc-head";

        const rank = document.createElement("span");
        rank.className = "ram-proc-rank";
        rank.textContent = String(index + 1).padStart(2, "0");

        const name = document.createElement("span");
        name.className = "ram-proc-name";
        name.textContent = item.name || t("common.unavailable");
        if (item.name) name.title = item.name;

        const pid = document.createElement("span");
        pid.className = "ram-proc-pid";
        pid.textContent = item.pid === undefined || item.pid === null ? "" : "PID " + item.pid;

        const value = document.createElement("strong");
        value.className = "ram-proc-value";
        value.textContent = mb(item.ram_mb);

        head.append(rank, name, pid, value);

        const bar = document.createElement("div");
        bar.className = "ram-proc-bar";
        bar.setAttribute("aria-hidden", "true");
        bar.appendChild(document.createElement("i"));

        row.append(head, bar);
        refs.procs.appendChild(row);
      });
    }

    /* ------------------------------------------------------------- dados */

    async function loadStatus(options) {
      const quiet = Boolean(options && options.quiet);
      if (!quiet) setStatus(t("ram.loading"));
      try {
        const data = await api(API.status);
        renderMemory(data.memory);
        setAdmin(data.admin);
        renderAuto(data.auto);
        fillForm(data.config);
        setStatus("");
      } catch (error) {
        setStatus(t("ram.error") + " (" + error.message + ")", "danger");
      }
    }

    async function loadHistory() {
      try {
        const data = await api(API.history);
        renderHistory(data.items);
      } catch (error) {
        renderHistory([]);
      }
    }

    async function loadProcesses() {
      const token = ++state.procsToken;
      try {
        const data = await api(API.processes);
        if (token !== state.procsToken) return;
        const ok = !data || data.ok !== false;
        renderProcesses(data && Array.isArray(data.items) ? data.items : [], !ok);
      } catch (error) {
        if (token !== state.procsToken) return;
        renderProcesses([], true);
      }
    }

    function setBusy(busy) {
      state.busy = busy;
      for (const button of [refs.freeNow, refs.smart, refs.advancedRun, refs.refresh]) {
        if (!button) continue;
        if (button === refs.advancedRun) button.disabled = busy || !state.admin || !refs.advancedConfirm.checked;
        else button.disabled = busy;
      }
      refs.advancedOpen.disabled = busy;
    }

    function setCleanBusy(busy) {
      if (!refs.freeNow) return;
      refs.freeNow.dataset.busy = String(busy);
      refs.freeNow.setAttribute("aria-busy", String(busy));
      const label = $(".ram-btn-text", refs.freeNow);
      if (!label) return;
      if (busy) {
        label.removeAttribute("data-i18n");
        label.textContent = t("ram.working");
      } else {
        label.setAttribute("data-i18n", "ram.free_now");
        label.textContent = t("ram.free_now");
      }
    }

    async function runClean(mode, confirmAdvanced, force) {
      if (state.busy) return;
      setBusy(true);
      setCleanBusy(true);
      setStatus(t("ram.working"));
      try {
        const payload = { mode };
        if (force) payload.force = true;
        if (confirmAdvanced) payload.confirm_advanced = true;
        const result = await api(API.clean, payload);
        renderResult(result);
        if (mode === "avancado" && result.ok !== false) {
          refs.advancedConfirm.checked = false;
          refs.advancedRun.disabled = true;
        }
        setStatus(result.message || "", result.ok === false ? "danger" : result.gain ? "ok" : "warn");
        await Promise.all([loadStatus({ quiet: true }), loadHistory()]);
        loadProcesses();
      } catch (error) {
        setStatus(t("ram.error") + " (" + error.message + ")", "danger");
      } finally {
        setBusy(false);
        setCleanBusy(false);
      }
    }

    /* ------------------------------------------------------------- eventos */

    const onClick = (event) => {
      const button = event.target.closest("[data-action]");
      if (!button || !host.contains(button)) return;
      const action = button.dataset.action;
      if (action === "refresh") {
        loadStatus({ quiet: true });
        loadHistory();
        loadProcesses();
      } else if (action === "smart") {
        runClean("inteligente", false);
      } else if (action === "free-now") {
        runClean("inteligente", false, true);
      } else if (action === "advanced-open") {
        refs.advancedBox.hidden = !refs.advancedBox.hidden;
      } else if (action === "advanced-run") {
        if (!refs.advancedConfirm.checked) return;
        runClean("avancado", true);
      }
    };

    const onAdvancedConfirm = () => {
      refs.advancedRun.disabled = state.busy || !state.admin || !refs.advancedConfirm.checked;
    };

    const onFormInput = () => {
      state.formDirty = true;
      refs.formStatus.textContent = "";
      syncThresholdMarker();
    };

    const onFormSubmit = async (event) => {
      event.preventDefault();
      if (state.busy) return;
      const config = {};
      $$("[data-config]", refs.autoForm).forEach((node) => {
        const name = node.dataset.config;
        if (node.type === "checkbox") config[name] = node.checked;
        else if (node.type === "number") config[name] = Number(node.value);
        else config[name] = node.value;
      });
      setBusy(true);
      refs.formStatus.textContent = t("ram.loading");
      try {
        const data = await api(API.configSave, { config });
        state.formDirty = false;
        refs.formStatus.textContent = t("ram.saved");
        fillForm(data.config);
        renderAuto(data.auto);
        setStatus(t("ram.saved"), "ok");
      } catch (error) {
        refs.formStatus.textContent = t("ram.error") + " (" + error.message + ")";
      } finally {
        setBusy(false);
      }
    };

    const onVisibility = () => {
      if (document.hidden) stopTimer();
      else startTimer();
    };

    function startTimer() {
      stopTimer();
      if (document.hidden || state.disposed) return;
      state.timer = window.setInterval(() => {
        if (!document.hidden) loadStatus({ quiet: true });
      }, REFRESH_MS);
    }

    function stopTimer() {
      if (state.timer) {
        window.clearInterval(state.timer);
        state.timer = 0;
      }
    }

    host.addEventListener("click", onClick);
    refs.advancedConfirm.addEventListener("change", onAdvancedConfirm);
    refs.autoForm.addEventListener("input", onFormInput);
    refs.autoForm.addEventListener("submit", onFormSubmit);
    document.addEventListener("visibilitychange", onVisibility);

    setAdmin(false);
    syncThresholdMarker();
    loadStatus();
    loadHistory();
    loadProcesses();
    startTimer();

    return function cleanup() {
      state.disposed = true;
      stopTimer();
      host.removeEventListener("click", onClick);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }

  /* ------------------------------------------------------------ registro */

  const page = {
    id: "ram",
    titulo: "Memória RAM",
    tituloKey: "ram.title",
    icone: "▤",
    render
  };

  const CP = window.CP;
  registerStrings();
  if (CP && typeof CP.registerPage === "function") CP.registerPage(page);

  // Compatibilidade com a convenção usada por outras páginas do projeto.
  let activeCleanup = null;
  window.CarbonPages = window.CarbonPages || {};
  window.CarbonPages.ram = {
    id: "ram",
    title: "Memória RAM",
    mount(host) {
      if (activeCleanup) activeCleanup();
      activeCleanup = render(host);
      return activeCleanup;
    },
    unmount() {
      if (activeCleanup) {
        activeCleanup();
        activeCleanup = null;
      }
    }
  };
})();
