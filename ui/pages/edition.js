/* Carbon Pulse - página "Planos e Edições" (A-EDICOES)
 *
 * Interface esperada pelo shell:
 *   CP.registerPage({ id: "edition", titulo: "Planos e Edições", icone: "🔒", render })
 *
 * API local usada (somente 127.0.0.1):
 *   GET  /api/edition      -> edição atual, lista de edições e recursos de cada uma
 *   POST /api/edition_set  -> troca de edição ({"edition": "...", "key": "..."})
 *
 * Nenhum preço é inventado: os valores dos planos não são definidos nesta
 * versão; a compra e a ativação dos painéis pagos serão pela loja oficial.
 * Quando um dado não vem da API, o campo mostra "Não disponível" - nunca um
 * número chutado. A chave de ativação é conferida online (core.edition).
 *
 * Movimento: apenas transform/opacity são animados. body.motion-off,
 * body.motion-reduced e body.super-low-end desligam ou encurtam as animações.
 */
(function () {
  "use strict";

  const STYLE_ID = "cp-edition-style";

  const API = {
    edition: "/api/edition",
    set: "/api/edition_set",
  };

  const state = {
    root: null,
    data: null,
    loading: false,
    activating: false,
    message: null, // { kind: "ok" | "warn" | "error", text }
  };

  /* ---------------------------------------------------------------- utilidades */

  function esc(value) {
    return String(value === null || value === undefined ? "" : value).replace(
      /[&<>"']/g,
      function (char) {
        return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char];
      }
    );
  }

  function el(id) {
    return state.root ? state.root.querySelector("#" + id) : null;
  }

  async function apiGet(path) {
    const response = await fetch(path, { headers: { Accept: "application/json" } });
    let data = null;
    try {
      data = await response.json();
    } catch (error) {
      throw new Error("Resposta inválida da API (" + response.status + ").");
    }
    if (!response.ok || !data || data.ok === false) {
      throw new Error((data && data.message) || "Falha na API (" + response.status + ").");
    }
    return data;
  }

  async function apiPost(path, body) {
    const response = await fetch(path, {
      method: "POST",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
        "X-Carbon": "1",
      },
      body: JSON.stringify(body || {}),
    });
    let data = null;
    try {
      data = await response.json();
    } catch (error) {
      throw new Error("Resposta inválida da API (" + response.status + ").");
    }
    if (!response.ok || (data && data.ok === false)) {
      throw new Error((data && data.message) || "Falha na API (" + response.status + ").");
    }
    return data;
  }

  function editionName(id) {
    if (!state.data) return id || "Não disponível";
    const found = (state.data.editions || []).find(function (item) {
      return item.id === id;
    });
    return found ? found.name : id || "Não disponível";
  }

  function formatLimit(limits) {
    const raw = limits ? Number(limits.max_optimizations) : NaN;
    if (!isFinite(raw)) return "Limites: Não disponível";
    if (raw <= 0) return "Otimizador não incluído";
    return "Até " + raw + " otimizações";
  }

  function featureCountText(count) {
    const total = Number(count) || 0;
    return total === 1 ? "1 recurso disponível" : total + " recursos disponíveis";
  }

  function showMessage(kind, text) {
    state.message = text ? { kind: kind || "ok", text: text } : null;
    const box = el("edition-alert");
    if (!box) return;
    if (!state.message) {
      box.hidden = true;
      box.innerHTML = "";
      box.className = "edition-alert";
      return;
    }
    const icons = { ok: "✓", warn: "!", error: "✕" };
    box.hidden = false;
    box.className = "edition-alert is-" + state.message.kind;
    box.innerHTML =
      '<span class="edition-alert-icon" aria-hidden="true">' +
      (icons[state.message.kind] || "•") +
      "</span>" +
      '<span class="edition-alert-text">' +
      esc(state.message.text) +
      "</span>" +
      '<button type="button" class="edition-alert-close" data-action="dismiss-message" aria-label="Fechar aviso">✕</button>';
  }

  /* Catálogo único de recursos: união dos recursos de todas as edições,
     na ordem em que a API os apresenta (a mesma ordem em todos os planos). */
  function featureCatalog() {
    const order = [];
    const info = new Map();
    ((state.data && state.data.editions) || []).forEach(function (edition) {
      (edition.features || []).forEach(function (feature) {
        if (!info.has(feature.id)) {
          info.set(feature.id, {
            id: feature.id,
            label: feature.label,
            description: feature.description,
            editions: [],
          });
          order.push(feature.id);
        }
        info.get(feature.id).editions.push({ id: edition.id, name: edition.name });
      });
    });
    return order.map(function (id) {
      return info.get(id);
    });
  }

  function syncLoading() {
    if (!state.root) return;
    const button = state.root.querySelector('[data-action="reload"]');
    if (!button) return;
    button.disabled = state.loading;
    button.classList.toggle("is-busy", state.loading);
    button.setAttribute("aria-busy", state.loading ? "true" : "false");
    const label = button.querySelector(".edition-btn-label");
    if (label) label.textContent = state.loading ? "Atualizando…" : "Atualizar";
  }

  /* ------------------------------------------------------------------- estilos */

  function injectStyles() {
    if (document.getElementById(STYLE_ID)) return;
    const style = document.createElement("style");
    style.id = STYLE_ID;
    style.textContent = `
.edition-page {
  --edition-bg: var(--cp-bg, #0a0a0b);
  --edition-surface: var(--cp-surface, #121214);
  --edition-surface-2: var(--cp-surface-2, #1a1a1e);
  --edition-border: var(--cp-border, #2a2a31);
  --edition-text: var(--cp-text, #ececef);
  --edition-muted: var(--cp-muted, #9b9ba4);
  --edition-red: var(--cp-red, #d21f2b);
  --edition-red-bright: var(--neon, #ff2740);
  --edition-ok: var(--ok, #3fb950);
  --edition-warn: var(--warn, #d29922);
  --edition-danger: var(--danger, #ff4d5f);
  display: flex;
  flex-direction: column;
  gap: 18px;
  min-height: 100%;
  padding: 18px clamp(14px, 2.4vw, 28px) 30px;
  box-sizing: border-box;
  color: var(--edition-text);
  font-size: 14px;
  animation: edition-page-in var(--dur-slow, 320ms) var(--ease, ease) both;
}
.edition-page *,
.edition-page *::before,
.edition-page *::after { box-sizing: border-box; }
.edition-page .edition-sr {
  position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px;
  overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; border: 0;
}

/* cabeçalho */
.edition-head { display: flex; justify-content: space-between; align-items: flex-end; gap: 14px; flex-wrap: wrap; }
.edition-head-text { min-width: 0; }
.edition-title {
  margin: 0; font-family: var(--font-display, "Segoe UI", system-ui, sans-serif);
  font-size: clamp(21px, 2.2vw, 28px); font-weight: 650; letter-spacing: -.015em; line-height: 1.15;
}
.edition-sub { margin: 6px 0 0; max-width: 75ch; color: var(--edition-muted); font-size: 13px; line-height: 1.55; }
.edition-actions { display: flex; gap: 8px; flex-wrap: wrap; }

/* botões */
.edition-btn {
  display: inline-flex; align-items: center; justify-content: center; gap: 8px;
  min-height: 36px; padding: 8px 14px;
  border: 1px solid var(--edition-border); border-radius: 10px;
  background: linear-gradient(180deg, rgba(255, 255, 255, .055), rgba(255, 255, 255, .02));
  color: inherit; font: inherit; font-size: 13px; font-weight: 600; letter-spacing: .01em;
  cursor: pointer;
  transition: transform var(--dur, 200ms) var(--ease, ease), opacity var(--dur, 200ms) var(--ease, ease);
}
.edition-btn:hover:not(:disabled) { border-color: rgba(255, 39, 64, .5); transform: translateY(-1px); }
.edition-btn:active:not(:disabled) { transform: scale(.98); }
.edition-btn:disabled { opacity: .5; cursor: not-allowed; }
.edition-btn-primary { border-color: transparent; background: var(--edition-red); color: #fff; }
.edition-btn-primary:hover:not(:disabled) { background: var(--edition-red-bright); }
.edition-btn > .edition-spinner { display: none; }
.edition-btn.is-busy > .edition-spinner { display: inline-block; }
.edition-form .edition-btn.is-busy { cursor: progress; }

.edition-spinner {
  width: 13px; height: 13px; flex: 0 0 auto;
  border: 2px solid currentColor; border-right-color: transparent; border-radius: 50%;
  opacity: .85;
  animation: edition-spin .8s linear infinite;
}

/* aviso */
.edition-alert {
  display: flex; align-items: flex-start; gap: 10px;
  padding: 11px 13px; border: 1px solid var(--edition-border); border-radius: 11px;
  background: var(--edition-surface); font-size: 13px; line-height: 1.45;
  animation: edition-alert-in var(--dur, 200ms) var(--ease, ease) both;
}
.edition-alert[hidden] { display: none; }
.edition-alert.is-ok { border-color: rgba(63, 185, 80, .5); background: rgba(63, 185, 80, .09); }
.edition-alert.is-warn { border-color: rgba(210, 153, 34, .5); background: rgba(210, 153, 34, .09); }
.edition-alert.is-error { border-color: rgba(255, 77, 95, .5); background: rgba(255, 77, 95, .09); }
.edition-alert-icon {
  flex: 0 0 20px; display: grid; place-items: center; width: 20px; height: 20px;
  border-radius: 50%; background: rgba(255, 255, 255, .08); font-size: 11px; font-weight: 800;
}
.edition-alert.is-ok .edition-alert-icon { color: var(--edition-ok); background: rgba(63, 185, 80, .16); }
.edition-alert.is-warn .edition-alert-icon { color: var(--edition-warn); background: rgba(210, 153, 34, .16); }
.edition-alert.is-error .edition-alert-icon { color: var(--edition-danger); background: rgba(255, 77, 95, .16); }
.edition-alert-text { flex: 1 1 auto; min-width: 0; overflow-wrap: anywhere; }
.edition-alert-close {
  flex: 0 0 auto; padding: 2px 4px; border: 0; border-radius: 6px;
  background: transparent; color: var(--edition-muted); font: inherit; font-size: 12px; cursor: pointer;
}
.edition-alert-close:hover { color: var(--edition-text); }

/* destaque da edição atual */
.edition-hero {
  position: relative; overflow: hidden;
  display: grid; grid-template-columns: minmax(0, 1fr) minmax(190px, 280px);
  gap: 18px; align-items: center;
  padding: 20px; border: 1px solid rgba(255, 39, 64, .28); border-radius: 16px;
  background:
    radial-gradient(120% 150% at 100% 0%, rgba(255, 39, 64, .14), transparent 56%),
    linear-gradient(180deg, rgba(255, 255, 255, .03), transparent 55%),
    var(--edition-surface);
}
.edition-hero::after {
  content: ""; position: absolute; left: 0; right: 0; bottom: 0; height: 2px;
  background: linear-gradient(90deg, var(--edition-red), transparent 65%);
  opacity: .8; pointer-events: none;
}
.edition-hero-main { min-width: 0; }
.edition-eyebrow {
  display: block; margin-bottom: 6px; color: var(--edition-red-bright);
  font-size: 10px; font-weight: 800; letter-spacing: .14em; text-transform: uppercase;
}
.edition-current-name {
  margin: 0 0 6px; font-family: var(--font-display, inherit);
  font-size: clamp(24px, 3vw, 34px); font-weight: 700; letter-spacing: -.02em; line-height: 1.05;
}
.edition-current-limits { margin: 0; font-weight: 600; font-size: 13.5px; }
.edition-current-limits .edition-dot { margin: 0 5px; color: var(--edition-red-bright); }
.edition-hero .edition-muted { margin: 8px 0 0; }
.edition-hero-side { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
.edition-hero-score { display: flex; align-items: baseline; gap: 6px; font-family: var(--font-mono, monospace); }
.edition-hero-score strong { font-size: 32px; line-height: 1; letter-spacing: -.03em; }
.edition-hero-score span { color: var(--edition-muted); font-size: 12px; }
.edition-hero-hint { margin: 2px 0 0; color: var(--edition-muted); font-size: 11.5px; line-height: 1.45; }

.edition-meter { height: 6px; overflow: hidden; border-radius: 999px; background: rgba(255, 255, 255, .08); }
.edition-meter > i {
  display: block; height: 100%; border-radius: inherit;
  background: linear-gradient(90deg, var(--edition-red), var(--edition-red-bright));
  transform-origin: left center;
  animation: edition-grow var(--dur-slow, 320ms) var(--ease, ease) both;
}

/* painéis */
.edition-panel {
  min-width: 0; padding: clamp(14px, 2vw, 20px);
  border: 1px solid var(--edition-border); border-radius: 16px; background: var(--edition-surface);
}
.edition-panel h2 {
  display: flex; align-items: center; gap: 8px; margin: 0;
  font-family: var(--font-display, inherit); font-size: 17px; font-weight: 650; letter-spacing: -.01em;
}
.edition-panel h2::before {
  content: ""; flex: 0 0 4px; width: 4px; height: 16px; border-radius: 999px;
  background: linear-gradient(180deg, var(--edition-red-bright), var(--edition-red));
}
.edition-panel > h2 + .edition-muted { margin-top: 5px; }
.edition-panel-head {
  display: flex; justify-content: space-between; align-items: flex-start;
  gap: 12px; flex-wrap: wrap; margin-bottom: 14px;
}
.edition-panel-head .edition-muted { margin: 5px 0 0; }
.edition-muted { margin: 0 0 12px; color: var(--edition-muted); font-size: 12.5px; line-height: 1.5; }
.edition-legend {
  display: inline-flex; align-items: center; gap: 6px;
  color: var(--edition-muted); font-size: 11px; white-space: nowrap;
}
.edition-legend .edition-check { width: 14px; height: 14px; font-size: 9px; }

/* cartões comparativos */
.edition-grid {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(238px, 1fr));
  gap: 12px; align-items: stretch;
}
.edition-card {
  position: relative; display: flex; flex-direction: column; gap: 9px;
  min-width: 0; overflow: hidden; padding: 14px;
  border: 1px solid var(--edition-border); border-radius: 14px;
  background: linear-gradient(180deg, rgba(255, 255, 255, .035), transparent 42%), var(--edition-surface-2);
  transition: transform var(--dur, 200ms) var(--ease, ease), opacity var(--dur, 200ms) var(--ease, ease);
  animation: edition-card-in var(--dur-slow, 320ms) var(--ease, ease) both;
}
@media (hover: hover) {
  .edition-card:hover { transform: translateY(-2px); }
}
.edition-card.is-current {
  border-color: var(--edition-red-bright);
  background:
    radial-gradient(100% 70% at 50% 0%, rgba(255, 39, 64, .14), transparent 62%),
    var(--edition-surface-2);
  box-shadow: inset 0 0 0 1px rgba(255, 39, 64, .4), 0 18px 44px -32px rgba(255, 39, 64, .75);
}
.edition-card.is-current::before {
  content: ""; position: absolute; inset: 0 0 auto; height: 3px;
  background: linear-gradient(90deg, var(--edition-red), var(--edition-red-bright));
}
.edition-card-head { display: flex; flex-direction: column; gap: 6px; }
.edition-card-title-row {
  display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap;
}
.edition-card-head h3 {
  margin: 0; font-family: var(--font-display, inherit);
  font-size: 16.5px; font-weight: 650; letter-spacing: -.01em;
}
.edition-card-tags { display: flex; flex-wrap: wrap; gap: 5px; }
.edition-tag,
.edition-current-tag {
  display: inline-flex; align-items: center; gap: 4px; padding: 2px 8px;
  border-radius: 999px; font-size: 9.5px; font-weight: 700; letter-spacing: .07em;
  line-height: 1.6; text-transform: uppercase; white-space: nowrap;
}
.edition-tag { border: 1px solid var(--edition-border); color: var(--edition-muted); }
.edition-tag.is-paid { border-color: rgba(255, 39, 64, .45); color: var(--edition-red-bright); }
.edition-current-tag { background: var(--edition-red); color: #fff; }
.edition-card-limit {
  display: flex; align-items: center; gap: 6px; margin: 0; font-size: 12.5px; font-weight: 600;
}
.edition-card-limit::before {
  content: ""; flex: 0 0 6px; width: 6px; height: 6px;
  border-radius: 50%; background: var(--edition-red-bright);
}
.edition-card-summary { margin: 0; color: var(--edition-muted); font-size: 12px; line-height: 1.45; }
.edition-card-count { margin: 0; color: var(--edition-muted); font-size: 11px; }
.edition-card-meter.edition-meter { height: 4px; margin: 1px 0 2px; }
.edition-card-features {
  display: flex; flex-direction: column; gap: 3px; margin: 0; padding: 9px 0 0;
  border-top: 1px dashed var(--edition-border); list-style: none;
  font-size: 11.5px; line-height: 1.35;
}
.edition-card-features li { display: flex; align-items: flex-start; gap: 7px; min-width: 0; }
.edition-card-features li.is-out { opacity: .55; }
.edition-check {
  flex: 0 0 16px; display: inline-grid; place-items: center;
  width: 16px; height: 16px; border-radius: 50%; font-size: 10px; font-weight: 800; line-height: 1;
}
.edition-check.is-in { color: var(--edition-ok); background: rgba(63, 185, 80, .14); }
.edition-check.is-out { color: var(--edition-muted); background: rgba(255, 255, 255, .06); }

/* catálogo de recursos */
.edition-catalog { display: flex; flex-direction: column; gap: 8px; margin: 0; padding: 0; list-style: none; }
.edition-catalog > li {
  display: grid; grid-template-columns: 28px minmax(0, 1fr); gap: 10px; align-items: start;
  padding: 11px 12px; border: 1px solid var(--edition-border);
  border-radius: 12px; background: rgba(255, 255, 255, .015);
}
.edition-catalog > li.edition-catalog-note {
  display: flex; align-items: center; gap: 8px; color: var(--edition-muted); font-size: 12.5px;
}
.edition-feature-icon {
  display: grid; place-items: center; width: 28px; height: 28px;
  border-radius: 9px; background: rgba(255, 39, 64, .12);
  color: var(--edition-red-bright); font-size: 12px; font-weight: 800;
}
.edition-feature-body { min-width: 0; }
.edition-feature-head {
  display: flex; align-items: baseline; justify-content: space-between; gap: 8px; flex-wrap: wrap;
}
.edition-feature-head strong { font-size: 13px; }
.edition-feature-count { color: var(--edition-muted); font-size: 10.5px; white-space: nowrap; }
.edition-feature-body p { margin: 2px 0 0; color: var(--edition-muted); font-size: 12px; line-height: 1.45; }
.edition-catalog-editions { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 7px; }
.edition-catalog-chip {
  display: inline-flex; align-items: center; gap: 3px; padding: 1px 7px;
  border: 1px solid rgba(63, 185, 80, .3); border-radius: 999px;
  color: var(--edition-ok); font-size: 10px; font-weight: 600;
}

/* ativação */
.edition-form {
  display: grid; grid-template-columns: minmax(150px, 210px) minmax(200px, 1fr) auto;
  gap: 12px; align-items: end;
}
.edition-field {
  display: flex; flex-direction: column; gap: 5px; min-width: 0;
  color: var(--edition-muted); font-size: 11px; font-weight: 600; letter-spacing: .02em;
}
.edition-field > span:first-child { font-size: 10px; letter-spacing: .09em; text-transform: uppercase; }
.edition-field select,
.edition-field input {
  width: 100%; min-height: 38px; padding: 8px 10px;
  border: 1px solid var(--edition-border); border-radius: 9px;
  background: var(--edition-bg); color: var(--edition-text);
  font: inherit; font-size: 13px; font-weight: 400; letter-spacing: 0;
}
.edition-field select:focus-visible,
.edition-field input:focus-visible { outline: 2px solid var(--edition-red-bright); outline-offset: 1px; }
.edition-field select:disabled,
.edition-field input:disabled { opacity: .55; cursor: not-allowed; }
.edition-form .edition-btn { min-height: 38px; }
.edition-note { margin: 10px 0 0; color: var(--edition-muted); font-size: 11.5px; line-height: 1.5; }
.edition-loading { display: flex; align-items: center; gap: 8px; margin: 0 0 10px; }

/* por que limitar */
.edition-why {
  border-color: rgba(255, 39, 64, .22);
  background: linear-gradient(180deg, rgba(255, 39, 64, .05), transparent 60%), var(--edition-surface);
}
.edition-why p { margin: 6px 0 0; max-width: 85ch; color: var(--edition-muted); font-size: 13px; line-height: 1.6; }

/* carregando */
.edition-skeleton { display: flex; flex-direction: column; gap: 8px; }
.edition-skel-line {
  height: 12px; border-radius: 999px; background: rgba(255, 255, 255, .08);
  animation: edition-pulse 1.1s ease-in-out infinite alternate;
}
.edition-skel-line.is-title { height: 24px; width: min(240px, 70%); }
.edition-skel-line.is-short { width: 45%; }
.edition-skel-line.is-mid { width: 70%; }
.edition-skeleton-card {
  display: flex; flex-direction: column; gap: 9px; min-height: 180px; padding: 14px;
  border: 1px solid var(--edition-border); border-radius: 14px; background: var(--edition-surface-2);
}

/* animações (somente transform/opacity) */
@keyframes edition-page-in {
  from { opacity: 0; transform: translateY(6px); }
  to { opacity: 1; transform: none; }
}
@keyframes edition-card-in {
  from { opacity: 0; transform: translateY(6px); }
  to { opacity: 1; transform: none; }
}
@keyframes edition-alert-in {
  from { opacity: 0; transform: translateY(-3px); }
  to { opacity: 1; transform: none; }
}
@keyframes edition-grow {
  from { transform: scaleX(0); }
  to { transform: scaleX(1); }
}
@keyframes edition-spin {
  to { transform: rotate(360deg); }
}
@keyframes edition-pulse {
  from { opacity: .4; }
  to { opacity: .9; }
}

/* modos de movimento */
body.motion-reduced .edition-spinner,
body.motion-reduced .edition-skel-line { animation: none; }
body.motion-reduced .edition-skel-line { opacity: .62; }
body.motion-off .edition-page,
body.super-low-end .edition-page { animation: none; }
body.motion-off .edition-page *,
body.motion-off .edition-page *::before,
body.motion-off .edition-page *::after {
  animation: none !important;
  transition: none !important;
}
body.motion-off .edition-card:hover,
body.motion-off .edition-btn:hover { transform: none; }

/* super low-end: sem gradientes pesados, sombras ou animações */
body.super-low-end .edition-page .edition-hero,
body.super-low-end .edition-page .edition-panel,
body.super-low-end .edition-page .edition-why { background: var(--edition-surface); }
body.super-low-end .edition-page .edition-card { background: var(--edition-surface-2); }
body.super-low-end .edition-page * { animation: none !important; }
body.super-low-end .edition-page .edition-hero::after,
body.super-low-end .edition-page .edition-card.is-current::before { display: none; }
body.super-low-end .edition-page .edition-card.is-current,
body.super-low-end .edition-page .edition-btn,
body.super-low-end .edition-page .edition-alert { box-shadow: none; }
body.super-low-end .edition-page .edition-meter > i { background: var(--edition-red); }
body.super-low-end .edition-page .edition-panel h2::before { background: var(--edition-red); }
@media (hover: hover) {
  body.super-low-end .edition-page .edition-card:hover,
  body.super-low-end .edition-page .edition-btn:hover:not(:disabled) { transform: none; }
}

/* responsivo */
@media (max-width: 760px) {
  .edition-form { grid-template-columns: 1fr; }
}
@media (max-width: 700px) {
  .edition-hero { grid-template-columns: 1fr; }
  .edition-hero-side { max-width: 340px; }
}
@media (prefers-reduced-motion: reduce) {
  .edition-page,
  .edition-page * {
    animation-duration: .01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: .01ms !important;
  }
  .edition-page .edition-spinner,
  .edition-page .edition-skel-line { animation: none !important; }
}
`;
    document.head.appendChild(style);
  }

  /* ------------------------------------------------------------------ template */

  function pageTemplate() {
    return `
<section class="edition-page">
  <header class="edition-head">
    <div class="edition-head-text">
      <h1 class="edition-title" data-i18n="edition.title">Planos e Edições</h1>
      <p class="edition-sub" data-i18n="edition.subtitle">Veja o que cada edição inclui e qual está ativa neste computador. Nenhum preço é mostrado aqui: compra e ativação serão pela loja oficial.</p>
    </div>
    <div class="edition-actions">
      <button type="button" class="edition-btn" data-action="reload">
        <span class="edition-spinner" aria-hidden="true"></span>
        <span class="edition-btn-label">Atualizar</span>
      </button>
    </div>
  </header>

  <div class="edition-alert" id="edition-alert" role="status" aria-live="polite" hidden></div>

  <article class="edition-hero" id="edition-current" aria-label="Sua edição"></article>

  <article class="edition-panel" aria-labelledby="edition-compare-title">
    <div class="edition-panel-head">
      <div>
        <h2 id="edition-compare-title" data-i18n="edition.compare.title">Comparar edições</h2>
        <p class="edition-muted">Cada painel pago inclui os recursos do anterior. As contagens de otimizações são as divulgadas no site do projeto; os preços não são definidos nesta versão.</p>
      </div>
      <span class="edition-legend"><span class="edition-check is-in" aria-hidden="true">✓</span> incluído <span class="edition-check is-out" aria-hidden="true">✗</span> não incluído</span>
    </div>
    <div class="edition-grid" id="edition-grid"></div>
  </article>

  <article class="edition-panel" aria-labelledby="edition-features-title">
    <h2 id="edition-features-title">O que cada recurso permite</h2>
    <p class="edition-muted">Em palavras simples: o que cada ferramenta faz no seu computador e em quais edições ela aparece.</p>
    <ul class="edition-catalog" id="edition-features"></ul>
  </article>

  <article class="edition-panel" aria-labelledby="edition-activate-title">
    <h2 id="edition-activate-title" data-i18n="edition.activate.title">Ativar uma edição</h2>
    <p class="edition-muted">Escolha a edição e cole a chave. A verificação é feita pelo aplicativo local.</p>
    <div id="edition-activate-body"></div>
  </article>

  <article class="edition-panel edition-why" aria-labelledby="edition-why-title">
    <h2 id="edition-why-title">Por que limitar?</h2>
    <p>A versão grátis financia o desenvolvimento do Carbon Pulse: ela é a porta de entrada do projeto e mantém o aplicativo acessível a todos. Os limites separam o essencial do que exige mais trabalho, e os painéis pagos cobrem as ferramentas extras de quem precisa delas.</p>
  </article>
</section>`;
  }

  /* -------------------------------------------------------------- renderização */

  function renderCurrent() {
    const target = el("edition-current");
    if (!target) return;

    if (!state.data) {
      target.innerHTML = state.loading
        ? '<div class="edition-skeleton" aria-hidden="true">' +
          '<span class="edition-skel-line is-short"></span>' +
          '<span class="edition-skel-line is-title"></span>' +
          '<span class="edition-skel-line is-mid"></span>' +
          "</div>" +
          '<p class="edition-muted" role="status">Carregando sua edição…</p>'
        : '<span class="edition-eyebrow">Sua edição</span>' +
          '<h2 class="edition-current-name">Não disponível</h2>' +
          '<p class="edition-muted">Não foi possível falar com o aplicativo local. Tente atualizar.</p>';
      return;
    }

    const data = state.data;
    const current = (data.editions || []).find(function (item) {
      return item.id === data.edition;
    });
    const limits = data.limits || (current && current.limits) || {};
    const count = current && Array.isArray(current.features) ? current.features.length : 0;
    const total = featureCatalog().length || count;
    const percent = total > 0 ? Math.round((count / total) * 100) : 0;

    target.innerHTML =
      '<div class="edition-hero-main">' +
      '<span class="edition-eyebrow">Sua edição</span>' +
      '<h2 class="edition-current-name">' +
      esc(data.edition_name || editionName(data.edition)) +
      "</h2>" +
      '<p class="edition-current-limits">' +
      esc(formatLimit(limits)) +
      '<span class="edition-dot" aria-hidden="true">•</span>' +
      esc(featureCountText(count)) +
      "</p>" +
      (data.activation_note ? '<p class="edition-muted">' + esc(data.activation_note) + "</p>" : "") +
      "</div>" +
      '<div class="edition-hero-side">' +
      '<div class="edition-hero-score"><strong>' +
      count +
      "</strong><span>de " +
      total +
      " recursos</span></div>" +
      '<div class="edition-meter" role="img" aria-label="' +
      esc(count + " de " + total + " recursos disponíveis") +
      '"><i style="width:' +
      percent +
      '%"></i></div>' +
      '<p class="edition-hero-hint">' +
      (percent < 100
        ? "Ative um painel pago para desbloquear mais ferramentas."
        : "Você tem todos os recursos disponíveis.") +
      "</p></div>";
  }

  function renderGrid() {
    const target = el("edition-grid");
    if (!target) return;
    const editions = state.data && Array.isArray(state.data.editions) ? state.data.editions : [];
    if (!editions.length) {
      if (state.loading) {
        const skeleton =
          '<div class="edition-skeleton-card" aria-hidden="true">' +
          '<span class="edition-skel-line is-short"></span>' +
          '<span class="edition-skel-line is-title"></span>' +
          '<span class="edition-skel-line"></span>' +
          '<span class="edition-skel-line is-mid"></span>' +
          '<span class="edition-skel-line"></span>' +
          "</div>";
        target.innerHTML = skeleton + skeleton + skeleton;
      } else {
        target.innerHTML = '<p class="edition-muted">Não disponível.</p>';
      }
      return;
    }

    const catalog = featureCatalog();
    const total = catalog.length;
    target.innerHTML = editions
      .map(function (edition) {
        const features = Array.isArray(edition.features) ? edition.features : [];
        const included = new Set(
          features.map(function (feature) {
            return feature.id;
          })
        );
        const count = features.length;
        const percent = total > 0 ? Math.round((count / total) * 100) : 0;
        const featureItems = catalog.length
          ? catalog
              .map(function (feature) {
                const has = included.has(feature.id);
                return (
                  '<li class="' +
                  (has ? "is-in" : "is-out") +
                  '" title="' +
                  esc(feature.description || feature.label) +
                  '">' +
                  '<span class="edition-check ' +
                  (has ? "is-in" : "is-out") +
                  '" aria-hidden="true">' +
                  (has ? "✓" : "✗") +
                  "</span>" +
                  "<span>" +
                  esc(feature.label) +
                  "</span>" +
                  '<span class="edition-sr">' +
                  (has ? " incluído" : " não incluído") +
                  "</span></li>"
                );
              })
              .join("")
          : '<li class="is-out"><span class="edition-check is-out" aria-hidden="true">✗</span>Não disponível</li>';

        return (
          '<article class="edition-card' +
          (edition.current ? " is-current" : "") +
          '"' +
          (edition.current ? ' aria-current="true"' : "") +
          ' aria-labelledby="edition-card-' +
          esc(edition.id) +
          '">' +
          '<header class="edition-card-head">' +
          '<div class="edition-card-title-row"><h3 id="edition-card-' +
          esc(edition.id) +
          '">' +
          esc(edition.name) +
          "</h3>" +
          '<div class="edition-card-tags">' +
          (edition.free
            ? '<span class="edition-tag">Grátis</span>'
            : '<span class="edition-tag is-paid">Painel pago</span>') +
          (edition.current ? '<span class="edition-current-tag">Sua edição</span>' : "") +
          "</div></div>" +
          (edition.summary
            ? '<p class="edition-card-summary">' + esc(edition.summary) + "</p>"
            : "") +
          "</header>" +
          '<p class="edition-card-limit">' +
          esc(formatLimit(edition.limits)) +
          "</p>" +
          '<div class="edition-card-meter edition-meter" role="img" aria-label="' +
          esc(count + " de " + total + " recursos") +
          '"><i style="width:' +
          percent +
          '%"></i></div>' +
          '<p class="edition-card-count">' +
          count +
          " de " +
          total +
          " recursos</p>" +
          '<ul class="edition-card-features">' +
          featureItems +
          "</ul></article>"
        );
      })
      .join("");
  }

  function renderFeatures() {
    const target = el("edition-features");
    if (!target) return;
    if (!state.data) {
      target.innerHTML = state.loading
        ? '<li class="edition-catalog-note"><span class="edition-spinner" aria-hidden="true"></span>Carregando recursos…</li>'
        : '<li class="edition-catalog-note">Não disponível.</li>';
      return;
    }
    const catalog = featureCatalog();
    if (!catalog.length) {
      target.innerHTML = '<li class="edition-catalog-note">Não disponível.</li>';
      return;
    }
    const totalEditions = (state.data.editions || []).length;
    target.innerHTML = catalog
      .map(function (feature) {
        return (
          "<li>" +
          '<span class="edition-feature-icon" aria-hidden="true">✓</span>' +
          '<div class="edition-feature-body">' +
          '<div class="edition-feature-head"><strong>' +
          esc(feature.label) +
          "</strong>" +
          '<span class="edition-feature-count">' +
          feature.editions.length +
          " de " +
          totalEditions +
          " edições</span></div>" +
          (feature.description ? "<p>" + esc(feature.description) + "</p>" : "") +
          '<div class="edition-catalog-editions">' +
          feature.editions
            .map(function (item) {
              return '<span class="edition-catalog-chip">✓ ' + esc(item.name) + "</span>";
            })
            .join("") +
          "</div></div></li>"
        );
      })
      .join("");
  }

  function setActivating(busy) {
    state.activating = Boolean(busy);
    const button = el("edition-submit");
    const select = el("edition-select");
    const input = el("edition-key");
    const form = el("edition-form");
    const noEditions = !select || select.options.length === 0;

    if (select) select.disabled = state.activating || noEditions;
    if (input) input.disabled = state.activating || noEditions;
    if (form) form.setAttribute("aria-busy", state.activating ? "true" : "false");
    if (!button) return;

    button.disabled = state.activating || noEditions;
    button.classList.toggle("is-busy", state.activating);
    button.setAttribute("aria-busy", state.activating ? "true" : "false");
    button.innerHTML =
      (state.activating ? '<span class="edition-spinner" aria-hidden="true"></span>' : "") +
      "<span>" +
      (state.activating ? "Ativando…" : "Ativar edição") +
      "</span>";
  }

  function renderActivation() {
    const target = el("edition-activate-body");
    if (!target) return;

    const oldSelect = el("edition-select");
    const oldKey = el("edition-key");
    const selected = oldSelect ? oldSelect.value : "";
    const typedKey = oldKey ? oldKey.value : "";
    const editions = state.data && Array.isArray(state.data.editions) ? state.data.editions : [];
    const fallback = state.data ? state.data.edition : "";
    const active = selected || fallback;
    const disabled = editions.length ? "" : " disabled";

    const loadingNote =
      state.loading && !state.data
        ? '<p class="edition-note edition-loading" role="status"><span class="edition-spinner" aria-hidden="true"></span>Carregando edições…</p>'
        : "";
    const offlineNote =
      !state.loading && !state.data
        ? '<p class="edition-note">As edições não carregaram. Use <strong>Atualizar</strong> para tentar de novo.</p>'
        : "";

    target.innerHTML =
      loadingNote +
      '<form id="edition-form" class="edition-form" autocomplete="off" aria-busy="false">' +
      '<label class="edition-field"><span>Edição</span>' +
      '<select id="edition-select"' +
      disabled +
      ">" +
      editions
        .map(function (edition) {
          return (
            '<option value="' +
            esc(edition.id) +
            '"' +
            (edition.id === active ? " selected" : "") +
            ">" +
            esc(edition.name) +
            "</option>"
          );
        })
        .join("") +
      "</select></label>" +
      '<label class="edition-field"><span>Chave de ativação</span>' +
      '<input id="edition-key" type="text" placeholder="Cole a chave aqui" spellcheck="false" autocomplete="off" autocapitalize="off" aria-describedby="edition-key-hint"' +
      disabled +
      "></label>" +
      '<button type="submit" class="edition-btn edition-btn-primary" id="edition-submit"' +
      disabled +
      ">Ativar edição</button>" +
      "</form>" +
      '<div class="edition-alert" id="edition-alert" role="alert" hidden></div>' +
      '<p class="edition-note" id="edition-key-hint">A chave é conferida pela internet na lista oficial do Carbon Pulse. Cole a chave do seu painel (pode ser com ou sem hífen).</p>' +
      offlineNote;

    if (typedKey) {
      const input = el("edition-key");
      if (input) input.value = typedKey;
    }
    setActivating(state.activating);
  }

  function renderAll() {
    renderCurrent();
    renderGrid();
    renderFeatures();
    renderActivation();
  }

  /* -------------------------------------------------------------------- ações */

  async function load() {
    if (state.loading) return;
    state.loading = true;
    syncLoading();
    if (!state.data) renderAll();
    try {
      state.data = await apiGet(API.edition);
      if (state.message && state.message.kind !== "ok") showMessage(null);
    } catch (error) {
      state.data = null;
      showMessage("error", "Não foi possível carregar as edições: " + error.message);
    } finally {
      state.loading = false;
      syncLoading();
      renderAll();
    }
  }

  async function activate() {
    if (state.activating) return;
    const select = el("edition-select");
    const input = el("edition-key");
    const edition = select ? select.value : "";
    const key = input ? input.value.trim() : "";

    if (!edition) {
      showMessage("warn", "Escolha a edição desejada.");
      if (select) select.focus();
      return;
    }
    if (!key) {
      showMessage("warn", "Cole a chave de ativação.");
      if (input) input.focus();
      return;
    }

    setActivating(true);
    try {
      const result = await apiPost(API.set, { edition: edition, key: key });
      showMessage("ok", result.message || "Edição atualizada.");
      if (input) input.value = "";
      await load();
    } catch (error) {
      showMessage("error", error.message);
    } finally {
      setActivating(false);
    }
  }

  function handleClick(event) {
    const target = event.target.closest("[data-action]");
    if (!target || !state.root || !state.root.contains(target)) return;
    const action = target.getAttribute("data-action");
    if (action === "reload") load();
    else if (action === "dismiss-message") showMessage(null);
  }

  function handleSubmit(event) {
    const form = event.target.closest ? event.target.closest("#edition-form") : null;
    if (!form) return;
    event.preventDefault();
    activate();
  }

  /* --------------------------------------------------------------------- ciclo */

  function mount(root) {
    if (!root) throw new Error("CarbonPages.edition.mount: elemento inválido.");
    injectStyles();
    state.root = root;
    root.innerHTML = pageTemplate();
    root.onclick = handleClick;
    root.onsubmit = handleSubmit;
    if (state.data) renderAll();
    load();
  }

  function unmount() {
    if (state.root) {
      state.root.onclick = null;
      state.root.onsubmit = null;
      state.root.innerHTML = "";
    }
    state.root = null;
    state.data = null;
    state.loading = false;
    state.activating = false;
    state.message = null;
  }

  const page = {
    id: "edition",
    titulo: "Planos e Edições",
    icone: "🔒",
    mount: mount,
    render: mount,
    unmount: unmount,
    destroy: unmount,
  };

  window.CarbonPages = window.CarbonPages || {};
  window.CarbonPages.edition = page;

  if (window.CP && typeof window.CP.registerPage === "function") {
    window.CP.registerPage({
      id: "edition",
      titulo: "Planos e Edições",
      icone: "🔒",
      render: mount,
      destroy: unmount,
    });
  }

  // Auto-montagem quando o shell já criou o contêiner da página.
  function autoMount() {
    const container = document.getElementById("page-edition");
    if (container) mount(container);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", autoMount);
  } else {
    autoMount();
  }
})();
