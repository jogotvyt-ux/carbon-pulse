/* ============================================================
 * CARBON PULSE v0.2 - @estais_bem_morto
 * Otimizador (A9): busca, filtro por categoria, cartões com
 * benefício/risco/compatibilidade/estado, aplicar/desfazer com
 * confirmação de risco alto, aba de perfis com prévia e aba
 * "Reaplicar" para ajustes que o sistema reverteu.
 *
 * Sem dependência do shell: registra-se em window.CarbonPages.optimizer
 * e também aceita ser importado como módulo (IIFE, sem exports).
 *
 * Regra de animação: só transform/opacity; respeita
 * body.motion-off, body.motion-reduced e body.super-low-end.
 * ============================================================ */
(function () {
  "use strict";

  const API = "/api/optimizer";
  const REAPPLY_CHECK = "/api/reapply_check";
  const REAPPLY_APPLY = "/api/reapply";
  const RISK_LABEL = { low: "Baixo", medium: "Médio", high: "Alto" };
  const RISK_LEVELS = ["low", "medium", "high"];
  const STATE_CLASS = { applied: "ok", not_applied: "idle", partial: "warn", unknown: "muted" };

  const state = {
    root: null,
    actions: [],
    categories: [],
    isAdmin: false,
    query: "",
    category: "",
    tab: "actions",
    profiles: [],
    selectedProfile: null,
    profilePreview: null,
    profileBusy: false,
    customIds: new Set(),
    busy: new Map(),
    reapply: null,
    reapplyLoading: false,
    reapplyBusy: new Set(),
  };

  // ---------------------------------------------------------- utilidades
  function esc(value) {
    return String(value === null || value === undefined ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function $(selector) {
    return state.root ? state.root.querySelector(selector) : null;
  }

  function errorText(error) {
    return (error && error.message) || String(error || "Falha desconhecida.");
  }

  function monogram(value) {
    const text = String(value || "").trim();
    return text ? text.charAt(0).toUpperCase() : "?";
  }

  function formatDate(value) {
    if (!value) return "";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return String(value);
    try {
      return date.toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
    } catch (error) {
      return date.toLocaleString("pt-BR");
    }
  }

  async function callRaw(url, payload) {
    if (window.CP && typeof window.CP.api === "function") {
      return window.CP.api(url, payload === undefined
        ? { method: "GET" }
        : { method: "POST", body: payload });
    }
    const method = payload === undefined ? "GET" : "POST";
    const bridge = (window.carbon && window.carbon.api) ||
      (window.pywebview && window.pywebview.api);
    if (bridge && typeof bridge.dispatch === "function") {
      return bridge.dispatch(method, url, payload || {});
    }
    const options = payload === undefined
      ? { method: "GET" }
      : {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Carbon": "1" },
        body: JSON.stringify(payload),
      };
    const response = await fetch(url, options);
    let data = null;
    try {
      data = await response.json();
    } catch (error) {
      data = null;
    }
    if (!response.ok) {
      const message = data && data.message ? data.message : "HTTP " + response.status;
      throw new Error(message);
    }
    return data === null ? {} : data;
  }

  function call(path, payload) {
    return callRaw(API + path, payload);
  }

  function toast(message, kind) {
    const box = $("#opt-toast");
    if (!box) return;
    box.textContent = message || "";
    box.className = "opt-toast show " + (kind || "info");
    window.clearTimeout(toast._timer);
    toast._timer = window.setTimeout(() => {
      box.className = "opt-toast";
      box.textContent = "";
    }, 4200);
  }

  // ---------------------------------------------------------- selos
  function chip(text, kind) {
    return '<span class="opt-chip' + (kind ? " " + kind : "") + '">' +
      '<i class="opt-chip-dot" aria-hidden="true"></i>' + esc(text) + "</span>";
  }

  function riskBadge(risk) {
    const level = RISK_LEVELS.includes(risk) ? risk : "medium";
    return '<span class="opt-badge risk-' + level + '">' +
      '<i class="opt-dot" aria-hidden="true"></i>Risco ' +
      esc(RISK_LABEL[level] || level) + "</span>";
  }

  function riskText(action) {
    const level = RISK_LEVELS.includes(action.risk) ? action.risk : "medium";
    return '<span class="opt-risk-text risk-' + level + '">' +
      esc(action.risk_label || RISK_LABEL[level] || level) + "</span>";
  }

  function compatBadge(action) {
    if (action.compatible === false) {
      const note = action.compat_note ? ' title="' + esc(action.compat_note) + '"' : "";
      return '<span class="opt-badge bad"' + note + '><i class="opt-dot" aria-hidden="true"></i>Incompatível</span>';
    }
    if (action.admin && !action.admin_ok) {
      return '<span class="opt-badge warn"><i class="opt-dot" aria-hidden="true"></i>Requer administrador</span>';
    }
    return '<span class="opt-badge ok"><i class="opt-dot" aria-hidden="true"></i>Compatível</span>';
  }

  function stateBadge(action) {
    const cls = STATE_CLASS[action.state] || "muted";
    return '<span class="opt-state ' + cls + '">' + esc(action.state_label || "Indisponível") +
      "</span>";
  }

  // ---------------------------------------------------------- carregamento
  async function loadActions() {
    const data = await call("/list");
    state.actions = Array.isArray(data.actions) ? data.actions : [];
    state.categories = Array.isArray(data.categories) ? data.categories : [];
    state.isAdmin = !!data.is_admin;
    renderStatus();
    renderCategoryOptions();
    renderActions();
  }

  async function loadProfiles() {
    const data = await call("/profiles");
    state.profiles = Array.isArray(data.profiles) ? data.profiles : [];
    if (!state.profiles.some((profile) => profile.id === state.selectedProfile)) {
      state.selectedProfile = state.profiles.length ? state.profiles[0].id : null;
    }
    renderProfiles();
    if (state.selectedProfile) await loadProfilePreview(state.selectedProfile);
  }

  async function loadProfilePreview(profileId) {
    if (!profileId) return;
    state.profilePreview = null;
    renderProfileDetail();
    try {
      const payload = { id: profileId };
      if (profileId === "personalizado") payload.ids = Array.from(state.customIds);
      const data = await call("/profile-preview", payload);
      if (state.selectedProfile === profileId) {
        state.profilePreview = data;
        renderProfileDetail();
      }
    } catch (error) {
      state.profilePreview = { ok: false, message: "Falha ao carregar a prévia: " + errorText(error) };
      renderProfileDetail();
      toast("Falha na prévia do perfil: " + errorText(error), "error");
    }
  }

  // ---------------------------------------------------------- render: base
  function shellHtml() {
    return [
      '<section id="optimizer-page" class="opt-page">',
      '  <header class="opt-head">',
      "    <div>",
      '      <h1 data-i18n="optimizer.title">Otimizador</h1>',
      '      <p class="opt-sub" data-i18n="optimizer.subtitle">Ajustes reais do Windows com prévia, histórico e desfazer.</p>',
      "    </div>",
      '    <div class="opt-tabs" role="tablist">',
      '      <button class="opt-tab active" data-tab="actions" role="tab" data-i18n="optimizer.tab_actions">Otimizações</button>',
      '      <button class="opt-tab" data-tab="profiles" role="tab" data-i18n="optimizer.tab_profiles">Perfis</button>',
      '      <button class="opt-tab" data-tab="reapply" role="tab">Reaplicar</button>',
      "    </div>",
      "  </header>",
      '  <div class="opt-statusbar" id="opt-status"></div>',
      '  <div class="opt-panel" data-panel="actions">',
      '    <div class="opt-toolbar">',
      '      <label class="opt-search">',
      '        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"></circle><path d="m20 20-3.2-3.2"></path></svg>',
      '        <input id="opt-search" type="search" autocomplete="off" placeholder="Buscar otimização..." data-i18n-placeholder="optimizer.search">',
      "      </label>",
      '      <span class="opt-select-wrap">',
      '        <select id="opt-category" aria-label="Categoria"></select>',
      '        <span class="opt-select-arrow" aria-hidden="true">▾</span>',
      "      </span>",
      '      <button class="opt-btn" id="opt-refresh" data-i18n="optimizer.refresh">Atualizar</button>',
      '      <button class="opt-btn danger-ghost" id="opt-undo-all" data-i18n="optimizer.undo_all">Desfazer tudo</button>',
      "    </div>",
      '    <div class="opt-filter-line">',
      '      <span id="opt-count" class="opt-count"></span>',
      '      <button class="opt-link hidden" id="opt-clear">Limpar filtros</button>',
      "    </div>",
      '    <div id="opt-list" class="opt-grid"></div>',
      "  </div>",
      '  <div class="opt-panel hidden" data-panel="profiles">',
      '    <div class="opt-profiles">',
      '      <aside id="opt-profile-list" class="opt-profile-list"></aside>',
      '      <section id="opt-profile-detail" class="opt-profile-detail"></section>',
      "    </div>",
      "  </div>",
      '  <div class="opt-panel hidden" data-panel="reapply">',
      '    <section class="opt-reapply">',
      '      <header class="opt-reapply-head">',
      '        <div class="opt-reapply-text">',
      "          <h2>Reaplicar ajustes</h2>",
      '          <p class="opt-sub">O Windows ou outros programas podem desfazer otimizações. Veja o que foi revertido e reaplique quando quiser.</p>',
      "        </div>",
      '        <div class="opt-reapply-actions">',
      '          <button class="opt-btn" id="opt-reapply-check">Verificar agora</button>',
      '          <button class="opt-btn primary" id="opt-reapply-all" disabled>Reaplicar todos</button>',
      "        </div>",
      "      </header>",
      '      <div id="opt-reapply-body" class="opt-reapply-body" aria-live="polite"></div>',
      "    </section>",
      "  </div>",
      '  <dialog id="opt-dialog" class="opt-dialog"></dialog>',
      '  <div id="opt-toast" class="opt-toast" role="status"></div>',
      "</section>",
    ].join("\n");
  }

  function renderStatus() {
    const box = $("#opt-status");
    if (!box) return;
    const total = state.actions.length;
    const applied = state.actions.filter((action) => action.state === "applied").length;
    const undoable = state.actions.filter((action) => action.can_undo).length;
    box.innerHTML = [
      chip(total + " otimizações"),
      chip(applied + " aplicadas", applied ? "ok" : ""),
      chip(undoable + " com desfazer"),
      chip(state.isAdmin ? "Administrador" : "Sem privilégios de administrador", state.isAdmin ? "ok" : "warn"),
    ].join("");
  }

  function renderCategoryOptions() {
    const select = $("#opt-category");
    if (!select) return;
    const current = state.category;
    select.innerHTML = ['<option value="">Todas as categorias</option>']
      .concat(state.categories.map((category) =>
        '<option value="' + esc(category) + '">' + esc(category) + "</option>"))
      .join("");
    select.value = current;
  }

  function filteredActions() {
    const query = state.query.trim().toLowerCase();
    return state.actions.filter((action) => {
      if (state.category && action.category !== state.category) return false;
      if (!query) return true;
      return [action.id, action.name, action.category, action.description, action.benefit]
        .join(" ").toLowerCase().includes(query);
    });
  }

  function cardHtml(action) {
    const busyKind = state.busy.get(action.id) || "";
    const busy = !!busyKind;
    const applyDisabled = !action.can_apply || busy;
    const undoDisabled = !action.can_undo || busy;
    const applyLabel = busyKind === "apply"
      ? (action.kind === "info" ? "Executando…" : "Aplicando…")
      : (action.kind === "info" ? "Executar" : "Aplicar");
    const undoLabel = busyKind === "undo" ? "Desfazendo…" : "Desfazer";
    const risk = RISK_LEVELS.includes(action.risk) ? action.risk : "medium";
    const detail = action.state_detail
      ? '<small class="opt-detail">' + esc(action.state_detail) + "</small>" : "";
    return [
      '<article class="opt-card risk-' + risk + '" data-id="' + esc(action.id) + '">',
      '  <header class="opt-card-head">',
      '    <div class="opt-card-title">',
      '      <span class="opt-card-icon" aria-hidden="true">' + esc(monogram(action.category)) + "</span>",
      "      <div>",
      "        <h3>" + esc(action.name) + "</h3>",
      '        <span class="opt-cat">' + esc(action.category) + "</span>",
      "      </div>",
      "    </div>",
      "    " + riskBadge(action.risk),
      "  </header>",
      '  <p class="opt-desc">' + esc(action.description || "Sem descrição.") + "</p>",
      '  <dl class="opt-meta">',
      "    <div><dt>Benefício</dt><dd>" + esc(action.benefit || "Não disponível") + "</dd></div>",
      "    <div><dt>Risco</dt><dd>" + riskText(action) + "</dd></div>",
      "    <div><dt>Compatibilidade</dt><dd>" + compatBadge(action) + "</dd></div>",
      "    <div><dt>Estado</dt><dd>" + stateBadge(action) + detail + "</dd></div>",
      "  </dl>",
      '  <footer class="opt-card-actions">',
      '    <button class="opt-btn primary" data-act="apply"' +
        (busyKind === "apply" ? ' aria-busy="true"' : "") +
        (applyDisabled ? " disabled" : "") + ">" + applyLabel + "</button>",
      '    <button class="opt-btn" data-act="undo"' +
        (busyKind === "undo" ? ' aria-busy="true"' : "") +
        (undoDisabled ? " disabled" : "") + ">" + undoLabel + "</button>",
      '    <button class="opt-btn ghost" data-act="preview"' + (busy ? " disabled" : "") + ">Prévia</button>",
      "  </footer>",
      "</article>",
    ].join("\n");
  }

  function renderActions() {
    const list = $("#opt-list");
    if (!list) return;
    const items = filteredActions();
    const count = $("#opt-count");
    if (count) {
      count.textContent = items.length === state.actions.length
        ? state.actions.length + " otimizações"
        : items.length + " de " + state.actions.length + " otimizações";
    }
    const clear = $("#opt-clear");
    if (clear) clear.classList.toggle("hidden", !state.query && !state.category);
    if (!items.length) {
      list.innerHTML = '<div class="opt-empty"><strong>Nada por aqui</strong><span>' +
        (state.query || state.category
          ? "Nenhuma otimização combina com este filtro. Tente limpar a busca."
          : "Os catálogos ainda não foram carregados.") +
        "</span></div>";
      return;
    }
    list.innerHTML = items.map(cardHtml).join("");
  }

  // ---------------------------------------------------------- perfis
  function renderProfiles() {
    const list = $("#opt-profile-list");
    if (!list) return;
    if (!state.profiles.length) {
      list.innerHTML = '<div class="opt-empty"><strong>Nenhum perfil disponível</strong><span>Tente atualizar a página.</span></div>';
      return;
    }
    list.innerHTML = state.profiles.map((profile) =>
      '<button type="button" class="opt-profile' + (profile.id === state.selectedProfile ? " active" : "") +
      '" data-profile="' + esc(profile.id) + '">' +
      '<span class="opt-profile-icon" aria-hidden="true">' + esc(monogram(profile.name)) + "</span>" +
      '<span class="opt-profile-text"><strong>' + esc(profile.name) + "</strong>" +
      "<small>" + esc(profile.description) + "</small></span>" +
      '<span class="opt-profile-arrow" aria-hidden="true">›</span>' +
      "</button>"
    ).join("");
    renderProfileDetail();
  }

  function customPickerHtml() {
    if (!state.actions.length) {
      return '<div class="opt-empty"><strong>Nenhuma ação disponível</strong><span>Não há otimizações para montar a seleção.</span></div>';
    }
    return [
      '<div class="opt-custom">',
      '  <div class="opt-custom-head">',
      "    <h3>Monte sua seleção</h3>",
      '    <span class="opt-chip">' + state.customIds.size + " selecionada(s)</span>",
      "  </div>",
      '  <div class="opt-custom-list">',
      state.actions.map((action) =>
        '<label class="opt-check' + (state.customIds.has(action.id) ? " checked" : "") + '">' +
        '<input type="checkbox" data-custom="' + esc(action.id) + '"' +
        (state.customIds.has(action.id) ? " checked" : "") + "> " +
        '<span class="opt-check-name">' + esc(action.name) + "</span>" +
        riskBadge(action.risk) +
        "</label>"
      ).join(""),
      "  </div>",
      "</div>",
    ].join("\n");
  }

  function profileDetailHtml() {
    const profile = state.profiles.find((item) => item.id === state.selectedProfile);
    if (!profile) {
      return '<div class="opt-empty"><strong>Selecione um perfil</strong><span>Escolha um perfil à esquerda para ver a prévia.</span></div>';
    }
    const preview = state.profilePreview;
    const busy = state.profileBusy;
    const parts = [
      '<header class="opt-profile-head">',
      '  <span class="opt-profile-icon big" aria-hidden="true">' + esc(monogram(profile.name)) + "</span>",
      '  <div class="opt-profile-head-text">',
      "    <h2>" + esc(profile.name) + "</h2>",
      '    <p class="opt-sub">' + esc(profile.description) + "</p>",
      "  </div>",
      "</header>",
    ];
    if (profile.is_custom) parts.push(customPickerHtml());
    if (!preview) {
      parts.push('<div class="opt-loading"><span class="opt-spinner" aria-hidden="true"></span>Carregando prévia…</div>');
    } else if (!preview.ok) {
      parts.push('<div class="opt-alert"><strong>Prévia indisponível</strong><span>' +
        esc(preview.message || "A API não respondeu.") + "</span></div>");
    } else {
      const risks = preview.risk_summary || {};
      parts.push(
        '<div class="opt-statusbar">',
        chip((preview.count || 0) + " ações na prévia"),
        chip((risks.high || 0) + " de risco alto", risks.high ? "warn" : ""),
        chip(preview.admin_required ? "Exige administrador" : "Sem admin", preview.admin_required ? "warn" : "ok"),
        "</div>"
      );
      if (preview.actions && preview.actions.length) {
        parts.push('<ul class="opt-profile-actions">' +
          preview.actions.map((action) =>
            "<li>" +
            '<span class="opt-profile-name">' + esc(action.name) + "</span>" +
            stateBadge(action) + riskBadge(action.risk) +
            (action.admin ? '<span class="opt-badge warn">Admin</span>' : "") +
            (action.undoable ? "" : '<span class="opt-badge bad">Sem desfazer</span>') +
            "</li>"
          ).join("") + "</ul>");
      } else {
        parts.push('<div class="opt-empty"><strong>Nenhuma ação casou</strong><span>Este perfil não encontrou otimizações no catálogo.</span></div>');
      }
      if (preview.missing && preview.missing.length) {
        parts.push('<p class="opt-hint">Sem correspondência no catálogo: ' +
          esc(preview.missing.join(", ")) + "</p>");
      }
      parts.push('<footer class="opt-profile-footer">' +
        '<button class="opt-btn primary" data-act="profile-apply"' +
        (busy ? ' aria-busy="true"' : "") +
        (preview.can_apply && !busy ? "" : " disabled") + ">" +
        (busy ? "Aplicando perfil…" : "Aplicar perfil") + "</button>" +
        '<button class="opt-btn ghost" data-act="profile-refresh"' +
        (busy ? " disabled" : "") + ">Atualizar prévia</button>" +
        "</footer>");
    }
    return parts.join("\n");
  }

  function renderProfileDetail() {
    const box = $("#opt-profile-detail");
    if (box) box.innerHTML = profileDetailHtml();
  }

  // ---------------------------------------------------------- reaplicar
  function renderReapply() {
    const body = $("#opt-reapply-body");
    if (!body) return;
    const data = state.reapply;
    const count = data && data.ok && Array.isArray(data.reverted) ? data.reverted.length : 0;
    const anyBusy = state.reapplyBusy.size > 0;
    const allBusy = state.reapplyBusy.has("*");

    const check = $("#opt-reapply-check");
    if (check) {
      check.disabled = state.reapplyLoading || anyBusy;
      check.setAttribute("aria-busy", state.reapplyLoading ? "true" : "false");
      check.textContent = state.reapplyLoading ? "Verificando…" : "Verificar agora";
    }
    const all = $("#opt-reapply-all");
    if (all) {
      all.disabled = !count || anyBusy || state.reapplyLoading;
      all.setAttribute("aria-busy", allBusy ? "true" : "false");
      all.textContent = allBusy ? "Reaplicando…" : "Reaplicar todos" + (count ? " (" + count + ")" : "");
    }

    if (!data) {
      body.innerHTML = state.reapplyLoading
        ? '<div class="opt-loading"><span class="opt-spinner" aria-hidden="true"></span>Verificando ajustes revertidos…</div>'
        : '<div class="opt-empty"><strong>Tudo certo por aqui?</strong><span>Toque em “Verificar agora” para ver o que o sistema reverteu.</span></div>';
      return;
    }

    if (data.ok === false) {
      body.innerHTML = '<div class="opt-alert"><strong>Não foi possível verificar</strong><span>' +
        esc(data.message || "A API não respondeu.") + "</span></div>";
      return;
    }

    const reverted = Array.isArray(data.reverted) ? data.reverted : [];
    const unverified = Array.isArray(data.unverified) ? data.unverified : [];
    const parts = [];
    parts.push('<p class="opt-hint">' + esc(data.message || "") + "</p>");

    if (!reverted.length && !unverified.length) {
      parts.push('<div class="opt-empty ok"><strong>Nada foi revertido</strong><span>Os ajustes aplicados continuam ativos.</span></div>');
    }

    if (reverted.length) {
      parts.push('<div class="opt-reapply-list">' + reverted.map((item) => {
        const id = String(item.id || "");
        const busy = allBusy || state.reapplyBusy.has(id);
        const stateCls = STATE_CLASS[item.current_state] || "muted";
        const detail = item.detail || "O ajuste não está mais aplicado.";
        return [
          '<article class="opt-reapply-item" data-reapply-item="' + esc(id) + '">',
          '  <div class="opt-reapply-info">',
          "    <h3>" + esc(item.name || id) + "</h3>",
          '    <p class="opt-hint">' + esc(detail) + "</p>",
          '    <div class="opt-reapply-meta">',
          '      <span class="opt-state ' + stateCls + '">' + esc(item.current_label || "Revertido") + "</span>",
          '      <span class="opt-badge"><i class="opt-dot" aria-hidden="true"></i>Esperado: ' + esc(item.expected_label || "Aplicado") + "</span>",
          item.admin ? '<span class="opt-badge warn"><i class="opt-dot" aria-hidden="true"></i>Admin</span>' : "",
          item.last_applied ? '<span class="opt-hint">Aplicado em ' + esc(formatDate(item.last_applied)) + "</span>" : "",
          "    </div>",
          "  </div>",
          '  <button type="button" class="opt-btn primary" data-reapply="' + esc(id) + '"' +
            (anyBusy ? " disabled" : "") +
            (busy ? ' aria-busy="true"' : "") + ">" +
            (busy ? "Reaplicando…" : "Reaplicar") + "</button>",
          "</article>",
        ].join("\n");
      }).join("") + "</div>");
    }

    if (unverified.length) {
      parts.push('<details class="opt-unverified"><summary>' + unverified.length +
        " ajuste(s) sem verificação automática</summary><ul>" +
        unverified.map((item) =>
          "<li><strong>" + esc(item.name || item.id) + "</strong> · " +
          esc(item.reason || "Motivo não informado.") + "</li>").join("") +
        "</ul></details>");
    }

    body.innerHTML = parts.join("\n");
  }

  async function loadReapply() {
    if (state.reapplyLoading) return;
    state.reapplyLoading = true;
    renderReapply();
    try {
      const data = await callRaw(REAPPLY_CHECK);
      state.reapply = data && typeof data === "object"
        ? data
        : { ok: false, message: "Resposta inválida da API." };
    } catch (error) {
      const message = errorText(error);
      state.reapply = { ok: false, message: message };
      toast("Falha ao verificar ajustes revertidos: " + message, "error");
    } finally {
      state.reapplyLoading = false;
      renderReapply();
    }
  }

  async function reapplyItems(ids) {
    const list = Array.isArray(ids) ? ids.filter(Boolean) : [];
    const key = list.length === 1 ? list[0] : "*";
    if (state.reapplyBusy.has(key)) return;
    state.reapplyBusy.add(key);
    renderReapply();
    let refresh = false;
    try {
      const result = await callRaw(REAPPLY_APPLY, { ids: list });
      const ok = !!(result && result.ok);
      let message = (result && result.message) || (ok ? "Ajustes reaplicados." : "Não foi possível reaplicar.");
      if (result && result.admin) message += " Alguns ajustes exigem administrador.";
      toast(message, ok ? "ok" : "error");

      const needsConfirm = !!(result && Array.isArray(result.falhas) &&
        result.falhas.some((item) => item && item.needs_confirm));
      if (needsConfirm) {
        const proceed = await confirmDialog({
          title: "Reaplicar com confirmação?",
          message: "Um ou mais ajustes são de risco alto. Deseja reaplicar mesmo assim?",
          confirmLabel: "Reaplicar",
          danger: true,
        });
        if (proceed) {
          const retry = await callRaw(REAPPLY_APPLY, { ids: list, confirm: true });
          toast((retry && retry.message) || "Concluído.", retry && retry.ok ? "ok" : "error");
        }
      }
      refresh = true;
    } catch (error) {
      toast("Falha ao reaplicar: " + errorText(error), "error");
    } finally {
      state.reapplyBusy.delete(key);
      renderReapply();
    }
    if (refresh) {
      try {
        await loadActions();
      } catch (error) {
        toast("Falha ao atualizar a lista: " + errorText(error), "error");
      }
      await loadReapply();
    }
  }

  // ---------------------------------------------------------- diálogos
  function dialogEl() {
    return $("#opt-dialog");
  }

  function confirmDialog(options) {
    const dialog = dialogEl();
    if (!dialog) return Promise.resolve(window.confirm(options.message || options.title || "Confirmar?"));
    if (typeof dialog.showModal !== "function") {
      return Promise.resolve(window.confirm(options.message || options.title || "Confirmar?"));
    }
    return new Promise((resolve) => {
      dialog.innerHTML = [
        '<form method="dialog" class="opt-dialog-body">',
        "  <h2>" + esc(options.title || "Confirmar") + "</h2>",
        '  <div class="opt-dialog-text">' + (options.html || esc(options.message || "")) + "</div>",
        "  <footer>",
        '    <button value="cancel" class="opt-btn">Cancelar</button>',
        '    <button value="ok" class="opt-btn ' + (options.danger ? "danger" : "primary") + '">' +
          esc(options.confirmLabel || "Confirmar") + "</button>",
        "  </footer>",
        "</form>",
      ].join("\n");
      const onClose = () => {
        dialog.removeEventListener("close", onClose);
        resolve(dialog.returnValue === "ok");
      };
      dialog.addEventListener("close", onClose);
      if (dialog.open) dialog.close();
      dialog.showModal();
    });
  }

  async function openPreview(action) {
    const dialog = dialogEl();
    if (!dialog) return;
    try {
      const data = await call("/preview", { id: action.id });
      if (!data.ok) {
        toast(data.message || "Prévia indisponível.", "error");
        return;
      }
      const rows = (data.changes || []).map((change) => {
        if (change.kind === "script") {
          return "<tr><td>Script</td><td colspan='3'><code>" + esc(change.command) +
            "</code><br><small>" + esc(change.detail) + "</small></td></tr>";
        }
        const before = change.exists
          ? esc(change.current) + (change.current_type ? " <small>(" + esc(change.current_type) + ")</small>" : "")
          : "<em>não existe</em>";
        return "<tr><td><code>" + esc(change.path) + "\\" + esc(change.name) +
          "</code></td><td>" + before + "</td><td>→</td><td>" + esc(change.new) +
          (change.new_type ? " <small>(" + esc(change.new_type) + ")</small>" : "") +
          (change.same ? ' <span class="opt-badge ok">já igual</span>' : "") + "</td></tr>";
      }).join("");
      dialog.innerHTML = [
        '<div class="opt-dialog-body">',
        "  <h2>Prévia: " + esc(data.name) + "</h2>",
        '  <p class="opt-hint">Estado atual: ' + esc(data.state_label) + " · " + riskBadge(data.risk) + "</p>",
        (data.warnings && data.warnings.length
          ? '<ul class="opt-warnings">' + data.warnings.map((w) => "<li>" + esc(w) + "</li>").join("") + "</ul>"
          : ""),
        '  <div class="opt-table-wrap"><table class="opt-table"><thead><tr><th>Item</th><th>Agora</th><th></th><th>Depois</th></tr></thead><tbody>' +
          (rows || '<tr><td colspan="4">Nada a alterar.</td></tr>') + "</tbody></table></div>",
        '  <p class="opt-hint">' + (data.undoable
          ? "Esta ação poderá ser desfeita depois de aplicada."
          : "Esta ação NÃO poderá ser desfeita automaticamente.") + "</p>",
        '  <footer><button class="opt-btn" data-close>Fechar</button></footer>',
        "</div>",
      ].join("\n");
      const close = dialog.querySelector("[data-close]");
      if (close) close.addEventListener("click", () => dialog.close());
      if (dialog.open) dialog.close();
      dialog.showModal();
    } catch (error) {
      toast("Falha na prévia: " + errorText(error), "error");
    }
  }

  // ---------------------------------------------------------- ações HTTP
  async function withBusy(actionId, kind, task) {
    state.busy.set(actionId, kind);
    renderActions();
    try {
      return await task();
    } finally {
      state.busy.delete(actionId);
      renderActions();
    }
  }

  async function applyAction(action) {
    let confirm = false;
    if (action.risk === "high") {
      confirm = await confirmDialog({
        title: "Aplicar ação de risco alto?",
        message: action.name + ": pode alterar o funcionamento do Windows. " +
          (action.undoable ? "Será possível desfazer nesta sessão." : "Não será possível desfazer."),
        confirmLabel: "Aplicar mesmo assim",
        danger: true,
      });
      if (!confirm) return;
    }
    await withBusy(action.id, "apply", async () => {
      const result = await call("/apply", { id: action.id, confirm });
      toast(result.message || (result.ok ? "Aplicado." : "Falhou."), result.ok ? "ok" : "error");
      await loadActions();
    });
  }

  async function undoAction(action) {
    await withBusy(action.id, "undo", async () => {
      const result = await call("/undo", { id: action.id });
      toast(result.message || (result.ok ? "Desfeito." : "Falhou."), result.ok ? "ok" : "error");
      await loadActions();
      if (state.selectedProfile) await loadProfilePreview(state.selectedProfile);
    });
  }

  async function undoAll() {
    const ok = await confirmDialog({
      title: "Desfazer tudo?",
      message: "Todas as otimizações aplicadas nesta sessão serão restauradas ao estado original.",
      confirmLabel: "Desfazer tudo",
    });
    if (!ok) return;
    const button = $("#opt-undo-all");
    if (button) {
      button.disabled = true;
      button.setAttribute("aria-busy", "true");
    }
    try {
      const result = await call("/undo-all", {});
      toast(result.message || "Concluído.", result.ok ? "ok" : "error");
      await loadActions();
      if (state.selectedProfile) await loadProfilePreview(state.selectedProfile);
    } catch (error) {
      toast("Falha ao desfazer: " + errorText(error), "error");
    } finally {
      if (button) {
        button.disabled = false;
        button.removeAttribute("aria-busy");
      }
    }
  }

  async function refreshActions() {
    const button = $("#opt-refresh");
    if (button) {
      button.disabled = true;
      button.setAttribute("aria-busy", "true");
    }
    try {
      await loadActions();
    } catch (error) {
      toast("Falha ao atualizar: " + errorText(error), "error");
    } finally {
      if (button) {
        button.disabled = false;
        button.removeAttribute("aria-busy");
      }
    }
  }

  async function applyProfile() {
    const profile = state.profiles.find((item) => item.id === state.selectedProfile);
    const preview = state.profilePreview;
    if (!profile || !preview || !preview.can_apply || state.profileBusy) return;
    const risky = (preview.risk_summary && preview.risk_summary.high > 0) || preview.admin_required;
    let confirm = false;
    if (risky) {
      confirm = await confirmDialog({
        title: "Aplicar perfil " + profile.name + "?",
        message: (preview.count || 0) + " ação(ões) serão aplicadas" +
          (preview.risk_summary && preview.risk_summary.high
            ? ", incluindo " + preview.risk_summary.high + " de risco alto"
            : "") +
          (preview.admin_required ? ". Algumas exigem administrador." : "."),
        confirmLabel: "Aplicar perfil",
        danger: !!(preview.risk_summary && preview.risk_summary.high),
      });
      if (!confirm) return;
    }
    state.profileBusy = true;
    renderProfileDetail();
    try {
      const payload = { id: profile.id, confirm };
      if (profile.id === "personalizado") payload.ids = Array.from(state.customIds);
      const result = await call("/profile-apply", payload);
      toast(result.message || "Perfil aplicado.", result.ok ? "ok" : "error");
      await loadActions();
      await loadProfilePreview(profile.id);
    } catch (error) {
      toast("Falha ao aplicar perfil: " + errorText(error), "error");
    } finally {
      state.profileBusy = false;
      renderProfileDetail();
    }
  }

  // ---------------------------------------------------------- eventos
  function actionFromEvent(event) {
    const card = event.target.closest("[data-id]");
    if (!card) return null;
    return state.actions.find((item) => item.id === card.getAttribute("data-id")) || null;
  }

  function onClick(event) {
    const tab = event.target.closest("[data-tab]");
    if (tab) {
      state.tab = tab.getAttribute("data-tab");
      state.root.querySelectorAll(".opt-tab").forEach((button) => {
        button.classList.toggle("active", button === tab);
      });
      state.root.querySelectorAll(".opt-panel").forEach((panel) => {
        panel.classList.toggle("hidden", panel.getAttribute("data-panel") !== state.tab);
      });
      if (state.tab === "profiles" && state.selectedProfile) {
        loadProfilePreview(state.selectedProfile);
      }
      if (state.tab === "reapply" && !state.reapplyBusy.size) {
        loadReapply();
      }
      return;
    }
    if (event.target.closest("#opt-reapply-check")) {
      loadReapply();
      return;
    }
    if (event.target.closest("#opt-reapply-all")) {
      reapplyItems([]);
      return;
    }
    const reapplyButton = event.target.closest("[data-reapply]");
    if (reapplyButton) {
      reapplyItems([reapplyButton.getAttribute("data-reapply")]);
      return;
    }
    const profileButton = event.target.closest("[data-profile]");
    if (profileButton) {
      state.selectedProfile = profileButton.getAttribute("data-profile");
      renderProfiles();
      loadProfilePreview(state.selectedProfile);
      return;
    }
    const act = event.target.closest("[data-act]");
    if (act) {
      const name = act.getAttribute("data-act");
      if (name === "profile-apply") { applyProfile(); return; }
      if (name === "profile-refresh") { loadProfilePreview(state.selectedProfile); return; }
      const action = actionFromEvent(event);
      if (!action) return;
      if (name === "apply") applyAction(action);
      else if (name === "undo") undoAction(action);
      else if (name === "preview") openPreview(action);
      return;
    }
    if (event.target.closest("#opt-refresh")) {
      refreshActions();
      return;
    }
    if (event.target.closest("#opt-undo-all")) {
      undoAll();
      return;
    }
    if (event.target.closest("#opt-clear")) {
      state.query = "";
      state.category = "";
      const search = $("#opt-search");
      if (search) search.value = "";
      const select = $("#opt-category");
      if (select) select.value = "";
      renderActions();
    }
  }

  function onInput(event) {
    if (event.target.id !== "opt-search") return;
    state.query = event.target.value || "";
    renderActions();
  }

  function onChange(event) {
    if (event.target.id === "opt-category") {
      state.category = event.target.value || "";
      renderActions();
      return;
    }
    if (event.target.matches("[data-custom]")) {
      const id = event.target.getAttribute("data-custom");
      if (event.target.checked) state.customIds.add(id);
      else state.customIds.delete(id);
      loadProfilePreview("personalizado");
    }
  }

  // ---------------------------------------------------------- estilos
  function ensureStyles() {
    if (document.getElementById("optimizer-styles")) return;
    const style = document.createElement("style");
    style.id = "optimizer-styles";
    style.textContent = `
#optimizer-page {
  --opt-bg: var(--panel-solid, #101013);
  --opt-bg-2: var(--panel-strong, #151519);
  --opt-bg-3: var(--bg-soft, #08080a);
  --opt-border: var(--line, rgba(255, 255, 255, .085));
  --opt-border-strong: var(--line-strong, rgba(255, 255, 255, .16));
  --opt-accent: var(--cp-accent, var(--blood, #8c0f1d));
  --opt-accent-2: var(--cp-accent-2, var(--neon, #ff2740));
  --opt-accent-soft: var(--cp-accent-soft, rgba(255, 39, 64, .15));
  --opt-text: var(--text, #f4f4f6);
  --opt-muted: var(--muted, #9d9da7);
  --opt-metal: var(--metal, #b7bac2);
  --opt-ok: var(--cp-success, var(--ok, #39d98a));
  --opt-warn: var(--cp-warning, var(--warn, #ffb020));
  --opt-bad: var(--cp-danger, var(--danger, #ff4d5f));
  --opt-dur: var(--dur, 200ms);
  --opt-ease: var(--ease, cubic-bezier(.2, .7, .2, 1));
  display: flex; flex-direction: column; gap: 16px; min-height: 100%; padding: 18px;
  color: var(--opt-text);
  font-family: var(--font-ui, "Segoe UI", system-ui, sans-serif);
}
#optimizer-page *, #optimizer-page *::before, #optimizer-page *::after { box-sizing: border-box; }
#optimizer-page .opt-head { display: flex; align-items: flex-end; justify-content: space-between; gap: 16px; flex-wrap: wrap; }
#optimizer-page .opt-head h1 { margin: 0; font-family: var(--font-display, inherit); font-size: clamp(1.35rem, 2vw, 1.6rem); letter-spacing: .01em; }
#optimizer-page .opt-sub { margin: 4px 0 0; max-width: 70ch; color: var(--opt-muted); font-size: .875rem; line-height: 1.5; }
#optimizer-page .opt-tabs { display: flex; gap: 4px; padding: 4px; border: 1px solid var(--opt-border); border-radius: 12px; background: var(--opt-bg); flex-wrap: wrap; }
#optimizer-page .opt-tab { appearance: none; border: 0; background: transparent; color: var(--opt-muted); padding: 8px 14px; border-radius: 9px; font: inherit; font-size: .82rem; font-weight: 700; letter-spacing: .01em; cursor: pointer; transition: transform var(--opt-dur) var(--opt-ease), opacity var(--opt-dur) var(--opt-ease); }
#optimizer-page .opt-tab:hover { color: var(--opt-text); }
#optimizer-page .opt-tab:active { transform: scale(.97); }
#optimizer-page .opt-tab.active { background: linear-gradient(135deg, var(--opt-accent), var(--opt-accent-2)); color: #fff; }
#optimizer-page .opt-statusbar { display: flex; flex-wrap: wrap; gap: 8px; }
#optimizer-page .opt-chip { display: inline-flex; align-items: center; gap: 7px; border: 1px solid var(--opt-border); background: var(--opt-bg); border-radius: 999px; padding: 5px 11px; font-size: .76rem; font-weight: 600; color: var(--opt-muted); }
#optimizer-page .opt-chip-dot { width: 6px; height: 6px; border-radius: 50%; background: currentColor; opacity: .9; }
#optimizer-page .opt-chip.ok { color: var(--opt-ok); border-color: color-mix(in srgb, var(--opt-ok) 38%, var(--opt-border)); }
#optimizer-page .opt-chip.warn { color: var(--opt-warn); border-color: color-mix(in srgb, var(--opt-warn) 38%, var(--opt-border)); }
#optimizer-page .opt-chip.bad { color: var(--opt-bad); border-color: color-mix(in srgb, var(--opt-bad) 38%, var(--opt-border)); }
#optimizer-page .opt-panel { display: flex; flex-direction: column; animation: opt-in var(--opt-dur) var(--opt-ease) both; }
#optimizer-page .opt-panel.hidden { display: none !important; animation: none; }
#optimizer-page .opt-toolbar { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; padding: 10px; margin-bottom: 10px; border: 1px solid var(--opt-border); border-radius: 14px; background: linear-gradient(180deg, rgba(255, 255, 255, .03), transparent 55%), var(--opt-bg); }
#optimizer-page .opt-search { position: relative; flex: 1 1 240px; min-width: 190px; display: flex; align-items: center; }
#optimizer-page .opt-search svg { position: absolute; left: 12px; width: 15px; height: 15px; color: var(--opt-muted); pointer-events: none; }
#optimizer-page .opt-search input { width: 100%; padding-left: 35px; }
#optimizer-page .opt-select-wrap { position: relative; display: inline-flex; }
#optimizer-page .opt-select-wrap select { appearance: none; padding-right: 30px; cursor: pointer; }
#optimizer-page .opt-select-arrow { position: absolute; right: 11px; top: 50%; transform: translateY(-50%); pointer-events: none; color: var(--opt-muted); font-size: .65rem; }
#optimizer-page input, #optimizer-page select {
  background: var(--opt-bg-2); color: var(--opt-text); border: 1px solid var(--opt-border);
  border-radius: 9px; padding: 9px 11px; font: inherit; font-size: .85rem; outline: none;
}
#optimizer-page input::placeholder { color: var(--opt-muted); }
#optimizer-page input:focus, #optimizer-page select:focus { border-color: color-mix(in srgb, var(--opt-accent-2) 70%, var(--opt-border)); box-shadow: 0 0 0 3px var(--opt-accent-soft); }
#optimizer-page input[type="search"]::-webkit-search-cancel-button { filter: invert(.6); }
#optimizer-page .opt-filter-line { display: flex; align-items: center; justify-content: space-between; gap: 10px; min-height: 22px; margin: 0 2px 12px; }
#optimizer-page .opt-count { color: var(--opt-muted); font-size: .76rem; letter-spacing: .02em; }
#optimizer-page .opt-link { border: 0; background: none; padding: 2px 0; color: var(--opt-accent-2); font: inherit; font-size: .76rem; font-weight: 700; cursor: pointer; }
#optimizer-page .opt-link:hover { text-decoration: underline; }
#optimizer-page .opt-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(310px, 1fr)); gap: 12px; }
#optimizer-page .opt-card {
  position: relative; display: flex; flex-direction: column; gap: 11px; overflow: hidden;
  padding: 15px 15px 15px 18px; border: 1px solid var(--opt-border); border-radius: 14px;
  background: linear-gradient(180deg, rgba(255, 255, 255, .03), transparent 40%), var(--opt-bg);
  transition: transform var(--opt-dur) var(--opt-ease), opacity var(--opt-dur) var(--opt-ease);
}
#optimizer-page .opt-card::before { content: ""; position: absolute; inset: 12px auto 12px 0; width: 3px; border-radius: 0 999px 999px 0; background: var(--opt-risk, var(--opt-accent-2)); opacity: .9; }
#optimizer-page .opt-card.risk-low { --opt-risk: var(--opt-ok); }
#optimizer-page .opt-card.risk-medium { --opt-risk: var(--opt-warn); }
#optimizer-page .opt-card.risk-high { --opt-risk: var(--opt-bad); }
@media (hover: hover) {
  #optimizer-page .opt-card:hover { transform: translateY(-2px); border-color: color-mix(in srgb, var(--opt-accent-2) 38%, var(--opt-border)); }
}
#optimizer-page .opt-card-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 10px; }
#optimizer-page .opt-card-title { display: flex; align-items: center; gap: 10px; min-width: 0; }
#optimizer-page .opt-card-title h3 { margin: 0; font-size: .98rem; line-height: 1.3; }
#optimizer-page .opt-card-icon { flex: none; display: grid; place-items: center; width: 34px; height: 34px; border-radius: 10px; border: 1px solid var(--opt-border); background: linear-gradient(160deg, var(--opt-accent-soft), rgba(255, 255, 255, .02)); color: var(--opt-accent-2); font-weight: 800; font-size: .85rem; }
#optimizer-page .opt-cat { display: block; margin-top: 2px; color: var(--opt-muted); font-size: .68rem; text-transform: uppercase; letter-spacing: .09em; }
#optimizer-page .opt-desc { margin: 0; color: var(--opt-muted); font-size: .83rem; line-height: 1.45; min-height: 2.2em; }
#optimizer-page .opt-meta { display: grid; grid-template-columns: 1fr 1fr; gap: 8px 12px; margin: 0; }
#optimizer-page .opt-meta dt { color: var(--opt-muted); font-size: .66rem; text-transform: uppercase; letter-spacing: .07em; }
#optimizer-page .opt-meta dd { margin: 3px 0 0; font-size: .8rem; display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
#optimizer-page .opt-detail { color: var(--opt-muted); font-size: .7rem; width: 100%; }
#optimizer-page .opt-badge { display: inline-flex; align-items: center; gap: 6px; border-radius: 999px; padding: 3px 9px; font-size: .69rem; font-weight: 700; line-height: 1.35; border: 1px solid var(--opt-border); color: var(--opt-muted); background: rgba(255, 255, 255, .02); }
#optimizer-page .opt-badge .opt-dot { width: 6px; height: 6px; border-radius: 50%; background: currentColor; flex: none; }
#optimizer-page .opt-badge.ok { color: var(--opt-ok); border-color: color-mix(in srgb, var(--opt-ok) 42%, transparent); background: color-mix(in srgb, var(--opt-ok) 9%, transparent); }
#optimizer-page .opt-badge.warn { color: var(--opt-warn); border-color: color-mix(in srgb, var(--opt-warn) 42%, transparent); background: color-mix(in srgb, var(--opt-warn) 9%, transparent); }
#optimizer-page .opt-badge.bad { color: var(--opt-bad); border-color: color-mix(in srgb, var(--opt-bad) 42%, transparent); background: color-mix(in srgb, var(--opt-bad) 9%, transparent); }
#optimizer-page .opt-badge.risk-low { color: var(--opt-ok); border-color: color-mix(in srgb, var(--opt-ok) 42%, transparent); background: color-mix(in srgb, var(--opt-ok) 9%, transparent); }
#optimizer-page .opt-badge.risk-medium { color: var(--opt-warn); border-color: color-mix(in srgb, var(--opt-warn) 42%, transparent); background: color-mix(in srgb, var(--opt-warn) 9%, transparent); }
#optimizer-page .opt-badge.risk-high { color: var(--opt-bad); border-color: color-mix(in srgb, var(--opt-bad) 55%, transparent); background: color-mix(in srgb, var(--opt-bad) 12%, transparent); }
#optimizer-page .opt-risk-text { display: inline-flex; align-items: center; gap: 6px; font-weight: 700; }
#optimizer-page .opt-risk-text::before { content: ""; width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
#optimizer-page .opt-risk-text.risk-low { color: var(--opt-ok); }
#optimizer-page .opt-risk-text.risk-medium { color: var(--opt-warn); }
#optimizer-page .opt-risk-text.risk-high { color: var(--opt-bad); }
#optimizer-page .opt-state { display: inline-flex; align-items: center; gap: 6px; font-weight: 700; font-size: .78rem; }
#optimizer-page .opt-state::before { content: ""; width: 6px; height: 6px; border-radius: 50%; background: currentColor; flex: none; }
#optimizer-page .opt-state.ok { color: var(--opt-ok); }
#optimizer-page .opt-state.idle { color: var(--opt-muted); }
#optimizer-page .opt-state.warn { color: var(--opt-warn); }
#optimizer-page .opt-state.muted { color: var(--opt-muted); }
#optimizer-page .opt-card-actions { display: flex; gap: 8px; margin-top: auto; flex-wrap: wrap; }
#optimizer-page .opt-btn {
  appearance: none; display: inline-flex; align-items: center; justify-content: center; gap: 7px;
  background: var(--opt-bg-2); color: var(--opt-text); border: 1px solid var(--opt-border);
  border-radius: 9px; padding: 8px 13px; font: inherit; font-size: .82rem; font-weight: 700; cursor: pointer;
  transition: transform var(--opt-dur) var(--opt-ease), opacity var(--opt-dur) var(--opt-ease);
}
#optimizer-page .opt-btn:hover:not(:disabled) { transform: translateY(-1px); border-color: color-mix(in srgb, var(--opt-accent-2) 55%, var(--opt-border)); }
#optimizer-page .opt-btn:active:not(:disabled) { transform: translateY(0) scale(.98); }
#optimizer-page .opt-btn:disabled { opacity: .42; cursor: not-allowed; }
#optimizer-page .opt-btn.primary { background: linear-gradient(135deg, var(--opt-accent), var(--opt-accent-2)); border-color: transparent; color: #fff; }
#optimizer-page .opt-btn.danger { background: var(--opt-bad); border-color: var(--opt-bad); color: #fff; }
#optimizer-page .opt-btn.ghost { background: transparent; }
#optimizer-page .opt-btn.danger-ghost { background: transparent; color: var(--opt-bad); border-color: color-mix(in srgb, var(--opt-bad) 38%, var(--opt-border)); }
#optimizer-page .opt-btn[aria-busy="true"] { cursor: progress; }
#optimizer-page .opt-btn[aria-busy="true"]::before { content: ""; width: 12px; height: 12px; flex: none; border-radius: 50%; border: 2px solid currentColor; border-top-color: transparent; opacity: .85; animation: opt-spin .8s linear infinite; }
#optimizer-page .opt-empty { display: flex; flex-direction: column; align-items: center; gap: 4px; padding: 26px 18px; text-align: center; color: var(--opt-muted); border: 1px dashed var(--opt-border); border-radius: 14px; font-size: .84rem; }
#optimizer-page .opt-grid > .opt-empty { grid-column: 1 / -1; }
#optimizer-page .opt-empty strong { color: var(--opt-text); font-size: .95rem; }
#optimizer-page .opt-empty.ok { border-style: solid; border-color: color-mix(in srgb, var(--opt-ok) 42%, var(--opt-border)); }
#optimizer-page .opt-empty.ok strong { color: var(--opt-ok); }
#optimizer-page .hidden { display: none !important; }
#optimizer-page .opt-profiles { display: grid; grid-template-columns: minmax(230px, 310px) minmax(0, 1fr); gap: 14px; align-items: start; }
#optimizer-page .opt-profile-list { display: flex; flex-direction: column; gap: 7px; }
#optimizer-page .opt-profile { display: flex; align-items: center; gap: 10px; width: 100%; text-align: left; padding: 10px 12px; border: 1px solid var(--opt-border); border-radius: 12px; background: var(--opt-bg); color: var(--opt-text); cursor: pointer; transition: transform var(--opt-dur) var(--opt-ease), opacity var(--opt-dur) var(--opt-ease); }
#optimizer-page .opt-profile:hover { transform: translateX(2px); border-color: color-mix(in srgb, var(--opt-accent-2) 40%, var(--opt-border)); }
#optimizer-page .opt-profile:active { transform: translateX(0) scale(.99); }
#optimizer-page .opt-profile.active { border-color: color-mix(in srgb, var(--opt-accent-2) 60%, var(--opt-border)); background: linear-gradient(90deg, var(--opt-accent-soft), transparent 70%), var(--opt-bg); box-shadow: inset 3px 0 0 var(--opt-accent-2); }
#optimizer-page .opt-profile-icon { flex: none; display: grid; place-items: center; width: 34px; height: 34px; border-radius: 10px; border: 1px solid var(--opt-border); background: linear-gradient(160deg, var(--opt-accent-soft), rgba(255, 255, 255, .02)); color: var(--opt-accent-2); font-weight: 800; font-size: .9rem; }
#optimizer-page .opt-profile-icon.big { width: 42px; height: 42px; border-radius: 12px; font-size: 1.05rem; }
#optimizer-page .opt-profile-text { min-width: 0; display: flex; flex-direction: column; gap: 2px; }
#optimizer-page .opt-profile-text strong { font-size: .88rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
#optimizer-page .opt-profile-text small { color: var(--opt-muted); font-size: .72rem; line-height: 1.35; overflow: hidden; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; }
#optimizer-page .opt-profile-arrow { margin-left: auto; color: var(--opt-muted); transition: transform var(--opt-dur) var(--opt-ease), opacity var(--opt-dur) var(--opt-ease); }
#optimizer-page .opt-profile.active .opt-profile-arrow { color: var(--opt-accent-2); transform: translateX(2px); }
#optimizer-page .opt-profile-detail { display: flex; flex-direction: column; gap: 12px; min-width: 0; padding: 16px; border: 1px solid var(--opt-border); border-radius: 14px; background: linear-gradient(180deg, rgba(255, 255, 255, .025), transparent 45%), var(--opt-bg); }
#optimizer-page .opt-profile-head { display: flex; align-items: center; gap: 12px; }
#optimizer-page .opt-profile-head-text { min-width: 0; }
#optimizer-page .opt-profile-head h2 { margin: 0; font-family: var(--font-display, inherit); font-size: 1.15rem; letter-spacing: .01em; }
#optimizer-page .opt-profile-actions { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
#optimizer-page .opt-profile-actions li { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 9px 11px; border: 1px solid var(--opt-border); border-radius: 10px; background: var(--opt-bg-2); }
#optimizer-page .opt-profile-name { flex: 1 1 180px; min-width: 0; font-weight: 600; font-size: .85rem; }
#optimizer-page .opt-profile-footer { display: flex; gap: 8px; flex-wrap: wrap; }
#optimizer-page .opt-custom { display: flex; flex-direction: column; gap: 8px; }
#optimizer-page .opt-custom-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
#optimizer-page .opt-custom-head h3 { margin: 0; font-size: .95rem; }
#optimizer-page .opt-custom-list { display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); gap: 6px; max-height: 300px; overflow: auto; padding-right: 4px; }
#optimizer-page .opt-check { display: flex; align-items: center; gap: 8px; padding: 8px 10px; border: 1px solid var(--opt-border); border-radius: 9px; background: var(--opt-bg-2); font-size: .8rem; cursor: pointer; }
#optimizer-page .opt-check.checked { border-color: color-mix(in srgb, var(--opt-accent-2) 50%, var(--opt-border)); background: color-mix(in srgb, var(--opt-accent-2) 7%, var(--opt-bg-2)); }
#optimizer-page .opt-check input { width: 15px; height: 15px; flex: none; accent-color: var(--opt-accent-2); }
#optimizer-page .opt-check-name { flex: 1 1 140px; min-width: 0; overflow: hidden; text-overflow: ellipsis; }
#optimizer-page .opt-hint { margin: 0; color: var(--opt-muted); font-size: .78rem; line-height: 1.45; }
#optimizer-page .opt-warnings { margin: 0; padding: 10px 12px 10px 28px; border: 1px solid color-mix(in srgb, var(--opt-warn) 42%, transparent); background: color-mix(in srgb, var(--opt-warn) 8%, transparent); border-radius: 10px; color: var(--opt-warn); font-size: .8rem; }
#optimizer-page .opt-reapply { display: flex; flex-direction: column; gap: 14px; }
#optimizer-page .opt-reapply-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 14px; flex-wrap: wrap; }
#optimizer-page .opt-reapply-text { min-width: 0; }
#optimizer-page .opt-reapply-head h2 { margin: 0; font-family: var(--font-display, inherit); font-size: 1.15rem; }
#optimizer-page .opt-reapply-actions { display: flex; gap: 8px; flex-wrap: wrap; }
#optimizer-page .opt-reapply-body { display: flex; flex-direction: column; gap: 10px; }
#optimizer-page .opt-reapply-list { display: flex; flex-direction: column; gap: 8px; }
#optimizer-page .opt-reapply-item { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; padding: 12px 14px; border: 1px solid var(--opt-border); border-radius: 12px; background: linear-gradient(180deg, rgba(255, 255, 255, .03), transparent 45%), var(--opt-bg); transition: transform var(--opt-dur) var(--opt-ease), opacity var(--opt-dur) var(--opt-ease); }
@media (hover: hover) {
  #optimizer-page .opt-reapply-item:hover { transform: translateY(-1px); }
}
#optimizer-page .opt-reapply-info { flex: 1 1 280px; min-width: 0; display: flex; flex-direction: column; gap: 4px; }
#optimizer-page .opt-reapply-info h3 { margin: 0; font-size: .95rem; }
#optimizer-page .opt-reapply-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; }
#optimizer-page .opt-reapply-meta .opt-hint { font-size: .72rem; }
#optimizer-page .opt-alert { display: flex; flex-direction: column; gap: 3px; padding: 12px 14px; border: 1px solid var(--opt-border); border-left: 3px solid var(--opt-bad); border-radius: 12px; background: color-mix(in srgb, var(--opt-bad) 8%, var(--opt-bg)); font-size: .85rem; }
#optimizer-page .opt-alert strong { color: var(--opt-bad); }
#optimizer-page .opt-alert span { color: var(--opt-muted); overflow-wrap: anywhere; }
#optimizer-page .opt-unverified { padding: 10px 14px; border: 1px solid var(--opt-border); border-radius: 12px; background: var(--opt-bg); color: var(--opt-muted); font-size: .82rem; }
#optimizer-page .opt-unverified summary { cursor: pointer; color: var(--opt-text); font-weight: 600; }
#optimizer-page .opt-unverified ul { margin: 8px 0 0; padding-left: 18px; display: flex; flex-direction: column; gap: 4px; }
#optimizer-page .opt-loading { display: inline-flex; align-items: center; justify-content: center; gap: 8px; padding: 18px; border: 1px dashed var(--opt-border); border-radius: 12px; color: var(--opt-muted); font-size: .85rem; }
#optimizer-page .opt-spinner { width: 14px; height: 14px; flex: none; border-radius: 50%; border: 2px solid var(--opt-border-strong); border-top-color: var(--opt-accent-2); animation: opt-spin .8s linear infinite; }
#optimizer-page .opt-dialog { width: 100%; max-width: min(860px, 94vw); max-height: 86vh; padding: 0; border: 1px solid var(--opt-border); border-radius: 16px; background: var(--opt-bg); color: var(--opt-text); box-shadow: 0 30px 80px -30px rgba(0, 0, 0, .9); }
#optimizer-page .opt-dialog[open] { animation: opt-in var(--opt-dur) var(--opt-ease) both; }
#optimizer-page .opt-dialog::backdrop { background: rgba(0, 0, 0, .7); backdrop-filter: blur(2px); }
#optimizer-page .opt-dialog-body { display: flex; flex-direction: column; gap: 12px; max-height: 86vh; overflow: auto; padding: 18px; }
#optimizer-page .opt-dialog-body h2 { margin: 0; font-size: 1.1rem; }
#optimizer-page .opt-dialog-body footer { display: flex; justify-content: flex-end; gap: 8px; }
#optimizer-page .opt-dialog-text { color: var(--opt-muted); line-height: 1.5; }
#optimizer-page .opt-table-wrap { overflow: auto; border: 1px solid var(--opt-border); border-radius: 10px; }
#optimizer-page .opt-table { width: 100%; border-collapse: collapse; font-size: .78rem; }
#optimizer-page .opt-table th, #optimizer-page .opt-table td { border-bottom: 1px solid var(--opt-border); padding: 7px 8px; text-align: left; vertical-align: top; }
#optimizer-page .opt-table th { color: var(--opt-muted); font-size: .68rem; text-transform: uppercase; letter-spacing: .06em; }
#optimizer-page .opt-table code { word-break: break-all; }
#optimizer-page .opt-table small { color: var(--opt-muted); }
#optimizer-page .opt-toast { position: fixed; right: 18px; bottom: 18px; z-index: 90; max-width: min(460px, 90vw); padding: 10px 14px; border: 1px solid var(--opt-border); border-left: 4px solid var(--opt-accent-2); border-radius: 10px; background: var(--opt-bg-2); color: var(--opt-text); font-size: .82rem; box-shadow: 0 18px 40px -26px rgba(0, 0, 0, .85); opacity: 0; transform: translateY(8px); pointer-events: none; transition: opacity .18s var(--opt-ease), transform .18s var(--opt-ease); }
#optimizer-page .opt-toast.show { opacity: 1; transform: none; }
#optimizer-page .opt-toast.ok { border-left-color: var(--opt-ok); }
#optimizer-page .opt-toast.error { border-left-color: var(--opt-bad); }
#optimizer-page .opt-toast.warn { border-left-color: var(--opt-warn); }
@keyframes opt-in { from { opacity: 0; transform: translateY(5px); } to { opacity: 1; transform: none; } }
@keyframes opt-spin { to { transform: rotate(360deg); } }
body.motion-off #optimizer-page *,
body.motion-off #optimizer-page *::before,
body.motion-off #optimizer-page *::after { animation: none !important; transition: none !important; }
body.motion-off #optimizer-page .opt-btn[aria-busy="true"]::before { border-top-color: currentColor; opacity: .5; }
body.motion-reduced #optimizer-page .opt-panel,
body.motion-reduced #optimizer-page .opt-dialog[open] { animation: none; }
body.motion-reduced #optimizer-page .opt-btn[aria-busy="true"]::before,
body.motion-reduced #optimizer-page .opt-spinner { animation-duration: 1.6s; }
body.super-low-end #optimizer-page .opt-card,
body.super-low-end #optimizer-page .opt-toolbar,
body.super-low-end #optimizer-page .opt-profile,
body.super-low-end #optimizer-page .opt-profile-detail,
body.super-low-end #optimizer-page .opt-dialog,
body.super-low-end #optimizer-page .opt-toast { background: var(--opt-bg); box-shadow: none; }
body.super-low-end #optimizer-page .opt-btn { box-shadow: none; }
body.super-low-end #optimizer-page .opt-btn.primary { background: var(--opt-accent-2); border-color: var(--opt-accent-2); color: #fff; }
body.super-low-end #optimizer-page .opt-btn.danger { background: var(--opt-bad); border-color: var(--opt-bad); color: #fff; }
body.super-low-end #optimizer-page .opt-tab.active { background: var(--opt-accent-2); }
body.super-low-end #optimizer-page .opt-profile.active { background: var(--opt-bg-2); }
body.super-low-end #optimizer-page .opt-card-icon,
body.super-low-end #optimizer-page .opt-profile-icon { background: var(--opt-bg-2); }
body.super-low-end #optimizer-page .opt-card:hover,
body.super-low-end #optimizer-page .opt-profile:hover,
body.super-low-end #optimizer-page .opt-btn:hover:not(:disabled),
body.super-low-end #optimizer-page .opt-reapply-item:hover { transform: none; }
body.super-low-end #optimizer-page .opt-dialog::backdrop { backdrop-filter: none; }
@media (prefers-reduced-motion: reduce) {
  #optimizer-page .opt-panel, #optimizer-page .opt-dialog[open] { animation: none; }
  #optimizer-page .opt-btn[aria-busy="true"]::before, #optimizer-page .opt-spinner { animation: none; }
}
@media (max-width: 800px) {
  #optimizer-page .opt-profiles { grid-template-columns: 1fr; }
  #optimizer-page .opt-meta { grid-template-columns: 1fr; }
}
`;
    document.head.appendChild(style);
  }

  // ---------------------------------------------------------- ciclo de vida
  function resolveRoot(container) {
    if (container && container.nodeType === 1) return container;
    if (typeof container === "string") {
      const el = document.querySelector(container);
      if (el) return el;
    }
    const host = document.querySelector(
      "[data-page='optimizer'], #page-optimizer, #page-content, #content, main"
    );
    if (host) return host;
    const created = document.createElement("section");
    document.body.appendChild(created);
    return created;
  }

  async function render(container) {
    ensureStyles();
    const root = resolveRoot(container);
    state.root = root;
    root.innerHTML = shellHtml();
    root.addEventListener("click", onClick);
    root.addEventListener("input", onInput);
    root.addEventListener("change", onChange);
    renderReapply();
    const results = await Promise.allSettled([loadActions(), loadProfiles()]);
    results.forEach((result) => {
      if (result.status === "rejected") {
        toast("Falha ao carregar o otimizador: " + errorText(result.reason), "error");
      }
    });
    return { element: root, refresh: () => Promise.all([loadActions(), loadProfiles()]) };
  }

  function destroy() {
    if (state.root) {
      state.root.removeEventListener("click", onClick);
      state.root.removeEventListener("input", onInput);
      state.root.removeEventListener("change", onChange);
    }
    state.root = null;
    state.profilePreview = null;
    state.profileBusy = false;
    state.busy.clear();
    state.reapplyBusy.clear();
    state.reapply = null;
    state.reapplyLoading = false;
  }

  const page = {
    id: "optimizer",
    titulo: "Otimizador",
    title: "Otimizador",
    mount: render,
    render,
    unmount: destroy,
    destroy,
  };

  window.CarbonPages = window.CarbonPages || {};
  window.CarbonPages.optimizer = page;
  window.OptimizerPage = page;

  if (window.CP && typeof window.CP.registerPage === "function") {
    window.CP.registerPage({
      id: "optimizer",
      titulo: "Otimizador",
      tituloKey: "nav_optimizer",
      icone: "⚙",
      render,
      destroy,
    });
  }
})();
