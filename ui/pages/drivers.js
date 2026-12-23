/* Carbon Pulse - Central de Drivers (AGENTE 10)
 *
 * Página auto-contida. Integração pelo shell:
 *   CarbonPages.drivers.mount(elemento)   // renderiza dentro do elemento
 *   CarbonPages.drivers.unmount()         // limpa a página
 *
 * API local usada (somente 127.0.0.1):
 *   GET  /api/drivers               -> inventário + PC + fontes + backups + admin
 *   GET  /api/drivers/sources       -> fontes oficiais por fabricante + links do PC
 *   GET  /api/drivers/backups       -> lista de backups
 *   GET  /api/drivers/history       -> histórico do Centro de Drivers
 *   GET  /api/drivers/bios          -> orientação manual de BIOS/UEFI
 *   GET  /api/drivers/report        -> relatório (quando a API oferecer)
 *   POST /api/drivers/backup        -> pnputil /export-driver (admin)
 *   POST /api/drivers/restore       -> pnputil /add-driver /install (admin + confirmação)
 *   POST /api/drivers/restore_point -> ponto de restauração do Windows (quando a API oferecer)
 *
 * NENHUM botão baixa ou instala driver sozinho. Tudo vem de dados reais da API.
 * Toda ação que muda o sistema pede confirmação explícita dentro da página.
 */
(function () {
  "use strict";

  const STYLE_ID = "cp-drivers-style";

  const state = {
    root: null,
    data: null,
    loading: false,
    busy: false,
    filters: { text: "", category: "all", className: "all", signature: "all" },
    backupsOpen: false,
    backupsLoading: false,
    historyOpen: false,
    history: null,
    biosOpen: false,
    bios: null,
    confirm: null,
    sources: null,
    taskResult: null,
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

  function formatBytes(bytes) {
    const value = Number(bytes) || 0;
    if (value < 1024) return value + " B";
    if (value < 1024 * 1024) return (value / 1024).toFixed(1) + " KB";
    return (value / (1024 * 1024)).toFixed(1) + " MB";
  }

  function dots() {
    return '<span class="drv-dots" aria-hidden="true"><i></i><i></i><i></i></span>';
  }

  async function readApiResponse(response, strict) {
    const text = await response.text();
    let data = null;
    if (text) {
      try {
        data = JSON.parse(text);
      } catch (error) {
        data = null;
      }
    }
    if (!response.ok || (strict && data && data.ok === false)) {
      const detail =
        (data && data.message) ||
        (text ? text.replace(/\s+/g, " ").trim().slice(0, 180) : "") ||
        "A API respondeu com erro (" + response.status + ").";
      throw new Error(detail);
    }
    if (!data) throw new Error("Resposta inválida da API (" + response.status + ").");
    return data;
  }

  async function apiGet(path) {
    const response = await fetch(path, { headers: { Accept: "application/json" } });
    return readApiResponse(response, true);
  }

  async function apiPost(path, body) {
    const response = await fetch(path, {
      method: "POST",
      headers: { Accept: "application/json", "Content-Type": "application/json", "X-Carbon": "1" },
      body: JSON.stringify(body || {}),
    });
    return readApiResponse(response, false);
  }

  function showAlert(kind, message) {
    const alert = el("drv-alert");
    if (!alert) return;
    alert.hidden = false;
    alert.className = "drv-alert is-" + kind;
    alert.innerHTML =
      '<span class="drv-alert-text">' + esc(message) + "</span>" +
      '<button type="button" class="drv-alert-close" aria-label="Fechar aviso" data-action="dismiss-alert">&times;</button>';
  }

  function hideAlert() {
    const alert = el("drv-alert");
    if (alert) {
      alert.hidden = true;
      alert.innerHTML = "";
    }
  }

  /* --------------------------------------------------------------- botões/estado */

  function setBusy(busy) {
    ["drv-refresh", "drv-backup", "drv-restore-toggle", "drv-history", "drv-report", "drv-restore-point"].forEach(function (id) {
      const button = el(id);
      if (!button) return;
      button.disabled = busy;
      if (!busy) button.removeAttribute("title");
    });
    const restoreButtons = state.root ? state.root.querySelectorAll('[data-action="restore"]') : [];
    restoreButtons.forEach(function (button) {
      button.disabled = busy || !(state.data && state.data.admin);
    });
    const accept = el("drv-confirm-accept");
    if (accept) accept.disabled = busy;
    const retry = el("drv-sources-retry");
    if (retry) retry.disabled = busy;
    if (!busy && state.data && state.data.admin === false) {
      ["drv-backup", "drv-restore-toggle", "drv-restore-point"].forEach(function (id) {
        const button = el(id);
        if (!button) return;
        button.disabled = true;
        button.title = "Precisa abrir o Carbon Pulse como administrador.";
      });
    }
  }

  function findRestoreButton(name) {
    if (!state.root) return null;
    const buttons = state.root.querySelectorAll('[data-action="restore"]');
    for (let index = 0; index < buttons.length; index += 1) {
      if (buttons[index].getAttribute("data-backup") === name) return buttons[index];
    }
    return null;
  }

  async function runTask(button, busyLabel, task) {
    if (state.busy) return;
    state.busy = true;
    setBusy(true);
    let idleLabel = null;
    if (button && button.isConnected) {
      idleLabel = button.textContent;
      if (busyLabel) button.textContent = busyLabel;
      button.setAttribute("aria-busy", "true");
      button.disabled = true;
    }
    try {
      await task();
    } catch (error) {
      showAlert("error", "Não foi possível concluir a ação. " + (error && error.message ? error.message : String(error)));
    } finally {
      state.busy = false;
      setBusy(false);
      if (button && button.isConnected) {
        button.removeAttribute("aria-busy");
        if (idleLabel !== null) button.textContent = idleLabel;
      }
    }
  }

  /* ------------------------------------------------------------------- estilos */

  function injectStyles() {
    if (document.getElementById(STYLE_ID)) return;
    const style = document.createElement("style");
    style.id = STYLE_ID;
    style.textContent = `
.drv-page {
  --drv-bg: var(--cp-bg, var(--bg, #08080a));
  --drv-surface: var(--cp-surface, var(--panel-solid, #101013));
  --drv-surface-2: var(--cp-surface-2, var(--panel-strong, #151519));
  --drv-border: var(--cp-border, var(--line, rgba(255, 255, 255, .085)));
  --drv-text: var(--cp-text, var(--text, #f4f4f6));
  --drv-muted: var(--cp-muted, var(--muted, #9d9da7));
  --drv-red: var(--cp-accent-2, var(--neon, #ff2740));
  --drv-blood: var(--cp-accent, var(--blood, #8c0f1d));
  --drv-blood-deep: var(--blood-deep, #48060e);
  --drv-red-soft: var(--cp-accent-soft, var(--neon-soft, rgba(255, 39, 64, .16)));
  --drv-green: var(--ok, #39d98a);
  --drv-amber: var(--warn, #ffb020);
  --drv-danger: var(--danger, #ff4d5f);
  --drv-purple: #a371f7;
  --drv-radius: var(--radius, 14px);
  --drv-ease: var(--ease, cubic-bezier(.2, .7, .2, 1));
  --drv-fast: var(--dur-fast, 120ms);
  --drv-dur: var(--dur, 200ms);
  --drv-slow: var(--dur-slow, 320ms);
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-height: 100%;
  padding: 2px 2px 24px;
  box-sizing: border-box;
  color: var(--drv-text);
  font-size: 14px;
}
.drv-page *, .drv-page *::before, .drv-page *::after { box-sizing: border-box; }
.drv-page [hidden] { display: none !important; }
.drv-page h2, .drv-page h3 { font-family: var(--font-display, inherit); }
.drv-head { display: flex; justify-content: space-between; align-items: flex-end; gap: 14px; flex-wrap: wrap; }
.drv-head-text { min-width: 0; }
.drv-title { margin: 0; font-family: var(--font-display, inherit); font-size: clamp(20px, 2.2vw, 26px); font-weight: 650; letter-spacing: -.015em; line-height: 1.15; }
.drv-sub { margin: 6px 0 0; color: var(--drv-muted); font-size: 13px; line-height: 1.55; max-width: 72ch; }
.drv-actions { display: flex; gap: 8px; flex-wrap: wrap; }

/* Botões */
.drv-btn {
  display: inline-flex; align-items: center; justify-content: center; gap: 7px;
  min-height: 34px; padding: 7px 13px; border: 1px solid var(--drv-border); border-radius: 10px;
  background: linear-gradient(180deg, rgba(255, 255, 255, .055), rgba(255, 255, 255, .015));
  color: var(--drv-text); font: inherit; font-size: 12.5px; font-weight: 600; letter-spacing: .01em;
  text-decoration: none; cursor: pointer;
  transition: transform var(--drv-dur) var(--drv-ease), opacity var(--drv-dur) var(--drv-ease);
}
.drv-btn:hover:not(:disabled) { border-color: rgba(255, 39, 64, .45); transform: translateY(-1px); }
.drv-btn:active:not(:disabled) { transform: translateY(0) scale(.985); }
.drv-btn:disabled { opacity: .45; cursor: not-allowed; }
.drv-btn:focus-visible { outline: 2px solid var(--drv-red); outline-offset: 2px; }
.drv-btn-ghost { background: transparent; }
.drv-btn-primary { border-color: transparent; background: linear-gradient(180deg, var(--drv-red), var(--drv-blood)); color: #fff; box-shadow: 0 12px 28px -16px rgba(255, 39, 64, .75); }
.drv-btn-danger { border-color: rgba(255, 77, 95, .5); background: linear-gradient(180deg, rgba(255, 77, 95, .3), rgba(140, 15, 29, .34)); color: #fff; }
.drv-btn-mini { min-height: 28px; padding: 4px 9px; border-radius: 8px; font-size: 11.5px; }
.drv-btn[aria-busy="true"] { cursor: progress; }
.drv-btn[aria-busy="true"]::before {
  content: ""; flex: 0 0 auto; width: 11px; height: 11px; border-radius: 50%;
  border: 2px solid rgba(255, 255, 255, .28); border-top-color: currentColor;
  animation: drv-spin .7s linear infinite;
}
@keyframes drv-spin { to { transform: rotate(360deg); } }

/* Dots e barra de progresso (só transform/opacity) */
.drv-dots { display: inline-flex; align-items: center; gap: 4px; margin-left: 4px; vertical-align: middle; }
.drv-dots i { width: 5px; height: 5px; border-radius: 50%; background: var(--drv-red); opacity: .3; animation: drv-dot 1s ease-in-out infinite; }
.drv-dots i:nth-child(2) { animation-delay: .16s; }
.drv-dots i:nth-child(3) { animation-delay: .32s; }
@keyframes drv-dot { 0%, 100% { opacity: .25; transform: scale(.75); } 50% { opacity: 1; transform: scale(1); } }
.drv-progress { position: relative; height: 3px; border-radius: 999px; overflow: hidden; background: rgba(255, 255, 255, .06); }
.drv-progress i { position: absolute; top: 0; bottom: 0; left: 0; width: 38%; border-radius: inherit; background: linear-gradient(90deg, transparent, var(--drv-red), transparent); transform: translateX(-110%); animation: drv-progress 1.15s var(--drv-ease) infinite; }
@keyframes drv-progress { to { transform: translateX(360%); } }

/* Avisos */
.drv-alert {
  display: flex; justify-content: space-between; align-items: flex-start; gap: 10px;
  padding: 10px 12px; border-radius: 10px; border: 1px solid var(--drv-border);
  background: var(--drv-surface); font-size: 13px; line-height: 1.5; overflow-wrap: anywhere;
}
.drv-alert[hidden] { display: none; }
.drv-alert.is-ok { border-color: rgba(57, 217, 138, .4); background: linear-gradient(180deg, rgba(57, 217, 138, .1), rgba(57, 217, 138, .03)); }
.drv-alert.is-error { border-color: rgba(255, 77, 95, .45); background: linear-gradient(180deg, rgba(255, 77, 95, .12), rgba(140, 15, 29, .05)); }
.drv-alert.is-warn { border-color: rgba(255, 176, 32, .4); background: linear-gradient(180deg, rgba(255, 176, 32, .1), rgba(255, 176, 32, .03)); }
.drv-alert:not([hidden]) { animation: drv-fade-down var(--drv-dur) var(--drv-ease) both; }
@keyframes drv-fade-down { from { opacity: 0; transform: translateY(-5px); } to { opacity: 1; transform: none; } }
.drv-alert-text { flex: 1 1 auto; }
.drv-alert-close { flex: 0 0 auto; background: none; border: 0; color: inherit; font-size: 18px; line-height: 1; cursor: pointer; opacity: .7; padding: 0 2px; }
.drv-alert-close:hover { opacity: 1; }

/* Resultado de tarefa (relatório / ponto de restauração) */
.drv-task-result { display: flex; justify-content: space-between; align-items: flex-start; gap: 10px; padding: 10px 12px; border-radius: 10px; border: 1px solid var(--drv-border); background: var(--drv-surface); font-size: 12.5px; animation: drv-fade-down var(--drv-dur) var(--drv-ease) both; }
.drv-task-result.is-ok { border-color: rgba(57, 217, 138, .4); }
.drv-task-result.is-error { border-color: rgba(255, 77, 95, .45); }
.drv-task-result-body { min-width: 0; overflow-wrap: anywhere; }
.drv-task-result strong { display: block; margin-bottom: 2px; font-size: 13px; }

/* Confirmação inline antes de mudar o sistema */
.drv-confirm-wrap[hidden] { display: none; }
.drv-confirm {
  display: flex; align-items: flex-start; gap: 14px; flex-wrap: wrap;
  padding: 16px 18px; border-radius: var(--drv-radius);
  border: 1px solid rgba(255, 77, 95, .45);
  background:
    radial-gradient(120% 160% at 0% 0%, rgba(255, 39, 64, .14), transparent 55%),
    linear-gradient(180deg, rgba(30, 8, 12, .92), rgba(13, 6, 8, .94));
  box-shadow: 0 24px 60px -40px rgba(0, 0, 0, .9), inset 0 1px 0 rgba(255, 255, 255, .05);
  animation: drv-confirm-in var(--drv-slow) var(--drv-ease) both;
}
@keyframes drv-confirm-in { from { opacity: 0; transform: translateY(-6px) scale(.995); } to { opacity: 1; transform: none; } }
.drv-confirm.is-warn { border-color: rgba(255, 176, 32, .42); background:
    radial-gradient(120% 160% at 0% 0%, rgba(255, 176, 32, .1), transparent 55%),
    linear-gradient(180deg, rgba(24, 18, 8, .92), rgba(12, 10, 6, .94)); }
.drv-confirm-icon { flex: 0 0 auto; display: grid; place-items: center; width: 38px; height: 38px; border-radius: 11px; border: 1px solid rgba(255, 39, 64, .35); background: rgba(255, 39, 64, .14); font-size: 18px; }
.drv-confirm.is-warn .drv-confirm-icon { border-color: rgba(255, 176, 32, .35); background: rgba(255, 176, 32, .12); }
.drv-confirm-body { flex: 1 1 320px; min-width: 0; }
.drv-confirm h3 { margin: 0 0 4px; font-size: 15px; }
.drv-confirm p { margin: 0; color: var(--drv-muted); font-size: 13px; line-height: 1.55; }
.drv-confirm-list { margin: 8px 0 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 5px; font-size: 12.5px; }
.drv-confirm-list li { display: flex; gap: 8px; align-items: flex-start; color: var(--drv-text); }
.drv-confirm-list li::before { content: ""; flex: 0 0 auto; width: 5px; height: 5px; margin-top: 6px; border-radius: 50%; background: var(--drv-red); }
.drv-confirm.is-warn .drv-confirm-list li::before { background: var(--drv-amber); }
.drv-confirm-note { margin-top: 8px; font-size: 11.5px; color: var(--drv-muted); }
.drv-confirm-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; align-self: center; }

/* Cartão do PC */
.drv-pc-card {
  position: relative; overflow: hidden;
  display: grid; grid-template-columns: minmax(0, 1.4fr) minmax(0, 1fr); gap: 18px;
  padding: 18px; border: 1px solid var(--drv-border); border-radius: var(--drv-radius);
  background:
    radial-gradient(120% 150% at 100% 0%, rgba(255, 39, 64, .12), transparent 52%),
    radial-gradient(90% 120% at 0% 100%, rgba(72, 6, 14, .35), transparent 60%),
    linear-gradient(160deg, var(--drv-surface) 0%, #0a0a0c 100%);
  box-shadow: 0 22px 50px -36px rgba(0, 0, 0, .95), inset 0 1px 0 rgba(255, 255, 255, .05);
}
.drv-pc-card::before {
  content: ""; position: absolute; left: 0; top: 18px; bottom: 18px; width: 3px; border-radius: 0 4px 4px 0;
  background: linear-gradient(180deg, var(--drv-red), var(--drv-blood-deep));
  opacity: .75; transform: scaleY(.45); transform-origin: center top;
  transition: transform var(--drv-slow) var(--drv-ease), opacity var(--drv-slow) var(--drv-ease);
}
.drv-pc-card:hover::before { opacity: 1; transform: scaleY(1); }
.drv-pc-card h2 { margin: 3px 0 6px; font-size: 20px; line-height: 1.2; }
.drv-eyebrow { text-transform: uppercase; letter-spacing: .12em; font-size: 10px; color: var(--drv-red); font-weight: 700; }
.drv-label { display: block; font-size: 10px; text-transform: uppercase; letter-spacing: .08em; color: var(--drv-muted); margin-bottom: 2px; }
.drv-pc-side { display: flex; flex-direction: column; gap: 10px; min-width: 0; padding-left: 16px; border-left: 1px solid rgba(255, 255, 255, .06); font-size: 13px; }
.drv-pc-meta { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }
.drv-meta-chip { display: inline-flex; align-items: center; gap: 6px; padding: 3px 9px; border-radius: 999px; border: 1px solid var(--drv-border); background: rgba(255, 255, 255, .03); color: var(--drv-muted); font-size: 11px; white-space: nowrap; }
.drv-pill { display: inline-flex; align-items: center; gap: 6px; padding: 3px 9px; border-radius: 999px; border: 1px solid var(--drv-border); font-size: 11px; font-weight: 600; }
.drv-pill::before { content: ""; width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
.drv-pill.is-ok { color: var(--drv-green); border-color: rgba(57, 217, 138, .4); background: rgba(57, 217, 138, .08); }
.drv-pill.is-warn { color: var(--drv-amber); border-color: rgba(255, 176, 32, .4); background: rgba(255, 176, 32, .08); }

/* Links */
.drv-links { display: flex; flex-wrap: wrap; gap: 8px; }
.drv-link { color: var(--drv-red); text-decoration: none; border-bottom: 1px dotted rgba(255, 39, 64, .45); }
.drv-link:hover { color: var(--drv-text); }
.drv-link-pill { display: inline-flex; align-items: center; gap: 6px; padding: 5px 10px; border-radius: 999px; border: 1px solid var(--drv-border); background: rgba(255, 255, 255, .03); color: var(--drv-text); font-size: 12px; text-decoration: none; transition: transform var(--drv-dur) var(--drv-ease); }
.drv-link-pill:hover { transform: translateY(-1px); border-color: rgba(255, 39, 64, .4); }

/* Texto auxiliar */
.drv-muted { color: var(--drv-muted); }
.drv-small { font-size: 11px; }
.drv-mono { font-family: var(--font-mono, Consolas, "Cascadia Mono", monospace); font-size: 12px; }
.drv-nowrap { white-space: nowrap; }

/* Estatísticas */
.drv-stats { display: flex; flex-wrap: wrap; gap: 8px; }
.drv-stat {
  display: inline-flex; align-items: center; gap: 8px; padding: 7px 12px 7px 10px;
  border-radius: 999px; border: 1px solid var(--drv-border);
  background: linear-gradient(180deg, rgba(255, 255, 255, .04), rgba(255, 255, 255, .01));
  font-size: 12px; color: var(--drv-muted); white-space: nowrap;
}
.drv-stat::before { content: ""; width: 6px; height: 6px; border-radius: 50%; background: currentColor; opacity: .9; }
.drv-stat strong { font-size: 13px; color: var(--drv-text); font-variant-numeric: tabular-nums; }
.drv-stat.is-atualizados::before { background: var(--drv-green); }
.drv-stat.is-desatualizados::before { background: var(--drv-amber); }
.drv-stat.is-ausentes::before { background: var(--drv-muted); }
.drv-stat.is-com_erro::before { background: var(--drv-danger); }
.drv-stat.is-incompativeis::before { background: var(--drv-purple); }
.drv-stat.is-nao_verificado::before { background: var(--drv-muted); }
.drv-stat.is-atualizacoes_disponiveis::before { background: var(--drv-red); }

/* Esqueletos */
.drv-skel { position: relative; display: block; overflow: hidden; height: 10px; border-radius: 6px; background: rgba(255, 255, 255, .065); }
.drv-skel::after { content: ""; position: absolute; inset: 0; background: linear-gradient(90deg, transparent, rgba(255, 255, 255, .1), transparent); transform: translateX(-100%); animation: drv-shimmer 1.5s ease-in-out infinite; }
@keyframes drv-shimmer { to { transform: translateX(100%); } }
.drv-skel.is-eyebrow { width: 70px; height: 8px; }
.drv-skel.is-title { width: min(320px, 72%); height: 20px; margin-top: 10px; }
.drv-skel.is-line { width: 100%; }
.drv-skel.is-line-short { width: 55%; }
.drv-skel.is-chip { width: 84px; }
.drv-skel.is-badge { width: 64px; height: 16px; border-radius: 999px; }
.drv-skel.is-btn { width: 72px; height: 24px; border-radius: 8px; }
.drv-skeleton-card { pointer-events: none; }
.drv-skeleton-stack { display: flex; flex-direction: column; gap: 10px; }
.drv-skeleton-side { display: flex; flex-direction: column; gap: 12px; padding-top: 6px; }
.drv-skeleton-chip { min-width: 104px; height: 30px; }
.drv-skeleton-chip::before { display: none; }
.drv-skeleton-chip .drv-skel { width: 60px; }
.drv-skeleton-row td { padding: 12px; }

/* Barra de filtros */
.drv-toolbar { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.drv-input {
  background: var(--drv-surface); color: inherit; border: 1px solid var(--drv-border);
  border-radius: 9px; padding: 8px 10px; font: inherit; font-size: 12.5px; min-width: 140px;
  transition: opacity var(--drv-dur) var(--drv-ease);
}
.drv-input:focus { outline: none; border-color: var(--drv-red); box-shadow: 0 0 0 3px rgba(255, 39, 64, .12); }
#drv-filter-text { flex: 1 1 260px; }
.drv-counter { color: var(--drv-muted); font-size: 11.5px; margin-left: auto; font-variant-numeric: tabular-nums; }

/* Tabela */
.drv-table-wrap { border: 1px solid var(--drv-border); border-radius: var(--drv-radius); overflow: auto; max-height: 58vh; background: var(--drv-surface); box-shadow: inset 0 1px 0 rgba(255, 255, 255, .03); }
.drv-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.drv-table th {
  position: sticky; top: 0; z-index: 1; text-align: left; padding: 10px 12px;
  background: var(--drv-surface-2); color: var(--drv-muted); font-weight: 600; font-size: 11px;
  text-transform: uppercase; letter-spacing: .07em; border-bottom: 1px solid var(--drv-border); white-space: nowrap;
}
.drv-table td { padding: 10px 12px; border-bottom: 1px solid rgba(255, 255, 255, .045); vertical-align: top; }
.drv-table tbody tr:hover { background: rgba(255, 255, 255, .025); }
.drv-device { font-weight: 600; }
.drv-empty { text-align: center; color: var(--drv-muted); padding: 30px 12px; }
.drv-empty strong { display: block; color: var(--drv-text); margin-bottom: 4px; font-size: 13px; }

/* Selos */
.drv-badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; border: 1px solid transparent; white-space: nowrap; }
.drv-badge.is-atualizados { color: var(--drv-green); background: rgba(57, 217, 138, .12); border-color: rgba(57, 217, 138, .35); }
.drv-badge.is-desatualizados { color: var(--drv-amber); background: rgba(255, 176, 32, .12); border-color: rgba(255, 176, 32, .35); }
.drv-badge.is-ausentes { color: var(--drv-muted); background: rgba(157, 157, 167, .12); border-color: rgba(157, 157, 167, .35); }
.drv-badge.is-com_erro { color: #ff7b84; background: rgba(255, 77, 95, .14); border-color: rgba(255, 77, 95, .45); }
.drv-badge.is-incompativeis { color: var(--drv-purple); background: rgba(163, 113, 247, .12); border-color: rgba(163, 113, 247, .35); }
.drv-badge.is-nao_verificado { color: var(--drv-muted); background: rgba(157, 157, 167, .08); border-color: rgba(157, 157, 167, .3); }
.drv-badge.is-signature-ok { color: var(--drv-green); background: rgba(57, 217, 138, .1); border-color: rgba(57, 217, 138, .3); }
.drv-badge.is-signature-bad { color: #ff7b84; background: rgba(255, 77, 95, .12); border-color: rgba(255, 77, 95, .4); }
.drv-badge.is-signature-neutral { color: var(--drv-muted); background: rgba(157, 157, 167, .08); border-color: rgba(157, 157, 167, .3); }
.drv-code {
  display: inline-block; min-width: 22px; text-align: center; padding: 1px 6px; margin-left: 4px;
  border-radius: 6px; font-size: 11px; font-family: var(--font-mono, Consolas, monospace);
  color: #ff9aa1; background: rgba(255, 77, 95, .16); border: 1px solid rgba(255, 77, 95, .4);
}

/* Painéis */
.drv-panel {
  position: relative; border: 1px solid var(--drv-border); border-radius: var(--drv-radius);
  background: linear-gradient(180deg, rgba(255, 255, 255, .025), rgba(255, 255, 255, 0)), var(--drv-surface);
  padding: 16px 18px;
}
.drv-panel h3 { margin: 0 0 12px; font-size: 14px; letter-spacing: .01em; }
.drv-panel-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 10px; }
.drv-panel-head h3 { margin: 0; }

/* Fontes oficiais */
.drv-sources-panel { display: flex; flex-direction: column; gap: 10px; }
.drv-source-hero {
  display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap;
  padding: 12px; border-radius: 12px; border: 1px solid rgba(255, 39, 64, .22);
  background: linear-gradient(90deg, rgba(255, 39, 64, .1), rgba(140, 15, 29, .04) 60%, transparent);
}
.drv-source-hero strong { font-size: 15px; }
.drv-source-group { display: flex; flex-direction: column; gap: 7px; }
.drv-source-group-label { color: var(--drv-muted); font-size: 10px; font-weight: 700; letter-spacing: .12em; text-transform: uppercase; }
.drv-source-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 8px; }
.drv-source-card {
  display: flex; flex-direction: column; gap: 3px; padding: 10px 12px;
  border: 1px solid var(--drv-border); border-radius: 10px; background: rgba(255, 255, 255, .02);
  color: inherit; text-decoration: none;
  transition: transform var(--drv-dur) var(--drv-ease);
}
.drv-source-card:hover { transform: translateY(-2px); border-color: rgba(255, 39, 64, .4); }
.drv-source-card.is-current { border-color: rgba(255, 39, 64, .45); background: linear-gradient(180deg, rgba(255, 39, 64, .1), rgba(255, 39, 64, .02)); }
.drv-source-brand { display: flex; align-items: center; gap: 7px; font-weight: 650; font-size: 13px; }
.drv-source-current { padding: 1px 7px; border-radius: 999px; background: var(--drv-red-soft); color: var(--drv-red); font-size: 10px; font-weight: 700; letter-spacing: .04em; text-transform: uppercase; }
.drv-source-tools { color: var(--drv-muted); font-size: 11px; overflow-wrap: anywhere; }

/* Erros */
.drv-error-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.drv-error-list li { display: flex; gap: 10px; align-items: flex-start; padding: 10px; border-radius: 10px; background: rgba(255, 255, 255, .03); border: 1px solid rgba(255, 255, 255, .04); }
.drv-error-list strong { display: block; font-size: 13px; }
.drv-error-list .drv-muted { display: block; font-size: 12px; margin-top: 2px; }

/* Backups e histórico */
.drv-backup-list { display: flex; flex-direction: column; gap: 8px; }
.drv-backup-item { display: flex; justify-content: space-between; align-items: center; gap: 10px; padding: 10px 12px; border-radius: 10px; background: rgba(255, 255, 255, .03); border: 1px solid rgba(255, 255, 255, .04); flex-wrap: wrap; }
.drv-history-list { display: flex; flex-direction: column; gap: 6px; max-height: 320px; overflow: auto; }
.drv-history-item { display: flex; gap: 10px; align-items: baseline; padding: 7px 9px; border-radius: 8px; background: rgba(255, 255, 255, .03); font-size: 12px; }
.drv-history-item time { color: var(--drv-muted); white-space: nowrap; font-variant-numeric: tabular-nums; }
.drv-history-item.is-error { border-left: 3px solid var(--drv-danger); }
.drv-history-item.is-ok { border-left: 3px solid var(--drv-green); }

/* BIOS */
.drv-bios-steps { margin: 10px 0 0; padding-left: 20px; display: flex; flex-direction: column; gap: 5px; font-size: 13px; }
.drv-bios-warn { margin-top: 10px; padding: 9px 10px; border-radius: 8px; background: rgba(255, 77, 95, .08); border: 1px solid rgba(255, 77, 95, .35); font-size: 12px; line-height: 1.5; }

@media (max-width: 980px) {
  .drv-pc-card { grid-template-columns: 1fr; }
  .drv-pc-side { padding-left: 0; border-left: 0; }
  .drv-table-wrap { max-height: none; }
}

/* Movimento: só transform/opacity. Respeita as preferências do shell. */
body.motion-off .drv-page *,
body.motion-off .drv-page *::before,
body.motion-off .drv-page *::after { animation: none !important; transition: none !important; }
body.motion-reduced .drv-skel::after,
body.motion-reduced .drv-dots i,
body.motion-reduced .drv-progress i { animation: none; }
body.motion-reduced .drv-skel::after { display: none; }
body.motion-reduced .drv-dots i { opacity: .6; }
body.motion-reduced .drv-progress i { width: 100%; opacity: .4; transform: none; }
body.motion-reduced .drv-pc-card::before { transition: none; }
body.motion-reduced .drv-btn,
body.motion-reduced .drv-source-card,
body.motion-reduced .drv-link-pill { transition: none; }

/* Super Low-End: sem gradientes pesados, brilhos ou desfoque. */
body.super-low-end .drv-page .drv-pc-card,
body.super-low-end .drv-page .drv-panel,
body.super-low-end .drv-page .drv-btn,
body.super-low-end .drv-page .drv-btn-primary,
body.super-low-end .drv-page .drv-btn-danger,
body.super-low-end .drv-page .drv-confirm {
  background: var(--drv-surface);
  box-shadow: none;
}
body.super-low-end .drv-page .drv-pc-card::before,
body.super-low-end .drv-page .drv-skel::after { display: none; }
body.super-low-end .drv-page .drv-btn:hover:not(:disabled),
body.super-low-end .drv-page .drv-source-card:hover,
body.super-low-end .drv-page .drv-link-pill:hover { transform: none; }

@media (prefers-reduced-motion: reduce) {
  .drv-skel::after,
  .drv-dots i,
  .drv-progress i,
  .drv-btn[aria-busy="true"]::before { animation: none; }
  .drv-skel::after { display: none; }
}
`;
    document.head.appendChild(style);
  }

  /* ------------------------------------------------------------------ template */

  function pageTemplate() {
    return `
<section class="drv-page" data-i18n="drivers.page">
  <header class="drv-head">
    <div class="drv-head-text">
      <h1 class="drv-title" data-i18n="drivers.title">Central de Drivers</h1>
      <p class="drv-sub" data-i18n="drivers.subtitle">Inventário real do Windows, dispositivos com erro e fontes oficiais. Nada é baixado ou instalado automaticamente.</p>
    </div>
    <div class="drv-actions">
      <button type="button" class="drv-btn drv-btn-ghost" id="drv-refresh" data-action="refresh" data-i18n="drivers.refresh">Atualizar</button>
      <button type="button" class="drv-btn drv-btn-ghost" id="drv-history" data-action="history" data-i18n="drivers.history">Histórico</button>
      <button type="button" class="drv-btn drv-btn-ghost" id="drv-report" data-action="report">Gerar relatório</button>
      <button type="button" class="drv-btn drv-btn-ghost" id="drv-restore-point" data-action="restore-point">Criar ponto de restauração</button>
      <button type="button" class="drv-btn" id="drv-restore-toggle" data-action="restore-toggle" data-i18n="drivers.restore">Restaurar</button>
      <button type="button" class="drv-btn drv-btn-primary" id="drv-backup" data-action="backup" data-i18n="drivers.backup">Fazer backup</button>
    </div>
  </header>

  <div class="drv-progress" id="drv-progress" role="progressbar" aria-label="Carregando inventário" hidden><i></i></div>

  <div class="drv-alert" id="drv-alert" role="status" hidden></div>

  <div class="drv-confirm-wrap" id="drv-confirm" hidden></div>

  <div class="drv-task-result" id="drv-task-result" role="status" hidden></div>

  <div id="drv-pc"></div>

  <div class="drv-panel drv-sources-panel" id="drv-sources-panel"></div>

  <div id="drv-stats" class="drv-stats"></div>

  <div class="drv-toolbar">
    <input id="drv-filter-text" class="drv-input" type="search" placeholder="Filtrar por dispositivo, fabricante, INF, classe..." data-i18n-placeholder="drivers.filter" />
    <select id="drv-filter-category" class="drv-input" aria-label="Categoria"></select>
    <select id="drv-filter-class" class="drv-input" aria-label="Classe do dispositivo"></select>
    <select id="drv-filter-signature" class="drv-input" aria-label="Assinatura">
      <option value="all">Todas as assinaturas</option>
      <option value="Assinado">Assinado</option>
      <option value="Não assinado">Não assinado</option>
      <option value="Não disponível">Não disponível</option>
    </select>
    <span class="drv-counter" id="drv-counter"></span>
  </div>

  <div class="drv-table-wrap">
    <table class="drv-table">
      <thead>
        <tr>
          <th data-i18n="drivers.col.device">Dispositivo</th>
          <th data-i18n="drivers.col.manufacturer">Fabricante</th>
          <th data-i18n="drivers.col.version">Versão</th>
          <th data-i18n="drivers.col.date">Data</th>
          <th data-i18n="drivers.col.signature">Assinatura</th>
          <th data-i18n="drivers.col.category">Categoria</th>
          <th data-i18n="drivers.col.action">Ação</th>
        </tr>
      </thead>
      <tbody id="drv-rows">
        <tr><td colspan="7" class="drv-empty">Carregando inventário real do Windows...</td></tr>
      </tbody>
    </table>
  </div>

  <div class="drv-panel" id="drv-errors"></div>
  <div class="drv-panel" id="drv-backups" hidden></div>
  <div class="drv-panel" id="drv-history-panel" hidden></div>
  <div class="drv-panel" id="drv-bios-panel" hidden></div>
</section>`;
  }

  /* ------------------------------------------------------------------ renderização */

  function skeletonRows(count) {
    let html = "";
    for (let index = 0; index < count; index += 1) {
      html +=
        '<tr class="drv-skeleton-row" aria-hidden="true">' +
        '<td><span class="drv-skel is-line"></span></td>' +
        '<td><span class="drv-skel is-line-short"></span></td>' +
        '<td><span class="drv-skel is-chip"></span></td>' +
        '<td><span class="drv-skel is-chip"></span></td>' +
        '<td><span class="drv-skel is-badge"></span></td>' +
        '<td><span class="drv-skel is-badge"></span></td>' +
        '<td><span class="drv-skel is-btn"></span></td>' +
        "</tr>";
    }
    return html;
  }

  function renderSkeletons() {
    const pc = el("drv-pc");
    if (pc) {
      pc.innerHTML = `
<article class="drv-pc-card drv-skeleton-card" aria-hidden="true">
  <div class="drv-skeleton-stack">
    <span class="drv-skel is-eyebrow"></span>
    <span class="drv-skel is-title"></span>
    <span class="drv-skel is-line"></span>
    <span class="drv-skel is-line-short"></span>
  </div>
  <div class="drv-skeleton-side">
    <span class="drv-skel is-line"></span>
    <span class="drv-skel is-line-short"></span>
    <span class="drv-skel is-line"></span>
  </div>
</article>`;
    }
    const stats = el("drv-stats");
    if (stats) {
      stats.innerHTML = [0, 1, 2, 3, 4, 5]
        .map(function () {
          return '<span class="drv-stat drv-skeleton-chip" aria-hidden="true"><span class="drv-skel"></span></span>';
        })
        .join("");
    }
    const rows = el("drv-rows");
    if (rows) rows.innerHTML = skeletonRows(6);
  }

  function linkPill(link) {
    if (!link || !link.url) return "";
    return (
      '<a class="drv-link-pill" href="' + esc(link.url) + '" target="_blank" rel="noopener noreferrer">' +
      esc(link.label || link.url) + "</a>"
    );
  }

  function renderPc() {
    const target = el("drv-pc");
    if (!target || !state.data) return;
    const pc = state.data.pc || {};
    const os = pc.os || {};
    const bios = pc.bios || {};
    const source = pc.source && pc.source !== "Não disponível" ? pc.source : null;
    const links = (pc.search_links || []).map(linkPill).join("");
    const admin = Boolean(state.data.admin);
    target.innerHTML = `
<article class="drv-pc-card">
  <div>
    <span class="drv-eyebrow">Este PC</span>
    <h2>${esc(pc.manufacturer)} ${esc(pc.model)}</h2>
    <p class="drv-muted" style="margin:0">${esc(pc.family)} &bull; ${esc(os.caption)} (build ${esc(os.build)})</p>
    <div class="drv-pc-meta">
      <span class="drv-meta-chip">Windows ${esc(os.version)}</span>
      <span class="drv-meta-chip">BIOS ${esc(bios.version)}</span>
      <span class="drv-meta-chip">BIOS de ${esc(bios.release_date)}</span>
      <span class="drv-pill ${admin ? "is-ok" : "is-warn"}">${admin ? "Administrador" : "Modo padrão"}</span>
    </div>
  </div>
  <div class="drv-pc-side">
    <div><span class="drv-label">Fabricante detectado</span><strong>${esc(pc.brand_label)}</strong></div>
    ${source ? '<div><span class="drv-label">Fonte oficial</span><a class="drv-link" href="' + esc(source.official_url) + '" target="_blank" rel="noopener noreferrer">' + esc(source.brand) + "</a></div>" : ""}
    ${source ? '<div><span class="drv-label">Ferramenta oficial</span>' + esc((source.tools || []).join(" / ")) + "</div>" : ""}
    ${links ? '<div><span class="drv-label">Buscar drivers</span><div class="drv-links">' + links + "</div></div>" : ""}
    <div class="drv-links">
      <button type="button" class="drv-btn drv-btn-mini" data-action="bios" id="drv-bios-toggle">BIOS/UEFI: orientação manual</button>
    </div>
  </div>
</article>`;
  }

  function renderStats() {
    const target = el("drv-stats");
    if (!target || !state.data) return;
    const categories = state.data.categories || {};
    const labels = state.data.category_labels || {};
    const order = ["atualizados", "desatualizados", "ausentes", "com_erro", "incompativeis", "nao_verificado", "atualizacoes_disponiveis"];
    target.innerHTML = order
      .filter(function (key) {
        return Object.prototype.hasOwnProperty.call(categories, key);
      })
      .map(function (key) {
        const value = categories[key];
        const title = key === "atualizacoes_disponiveis" ? "Exige consulta à fonte oficial; o Carbon Pulse não baixa drivers." : "";
        return (
          '<span class="drv-stat is-' + esc(key) + '" title="' + esc(title) + '">' +
          esc(labels[key] || key) + " <strong>" + esc(value) + "</strong></span>"
        );
      })
      .join("");
  }

  function renderFilters() {
    if (!state.data) return;
    const categorySelect = el("drv-filter-category");
    const classSelect = el("drv-filter-class");
    const labels = state.data.category_labels || {};
    if (categorySelect) {
      const options = ["all"].concat(
        Object.keys(state.data.categories || {}).filter(function (key) {
          return key !== "atualizacoes_disponiveis";
        })
      );
      categorySelect.innerHTML = options
        .map(function (key) {
          const label = key === "all" ? "Todas as categorias" : labels[key] || key;
          return '<option value="' + esc(key) + '">' + esc(label) + "</option>";
        })
        .join("");
      categorySelect.value = state.filters.category;
    }
    if (classSelect) {
      const classes = Array.from(
        new Set((state.data.drivers || []).map(function (driver) { return driver.class; }))
      ).sort(function (a, b) { return String(a).localeCompare(String(b), "pt-BR"); });
      classSelect.innerHTML =
        '<option value="all">Todas as classes</option>' +
        classes.map(function (name) {
          return '<option value="' + esc(name) + '">' + esc(name) + "</option>";
        }).join("");
      classSelect.value = state.filters.className;
    }
  }

  function filteredDrivers() {
    const filters = state.filters;
    const query = filters.text.trim().toLowerCase();
    return ((state.data && state.data.drivers) || []).filter(function (driver) {
      if (filters.category !== "all" && driver.category !== filters.category) return false;
      if (filters.className !== "all" && driver.class !== filters.className) return false;
      if (filters.signature !== "all" && driver.signature !== filters.signature) return false;
      if (!query) return true;
      return [driver.device, driver.manufacturer, driver.provider, driver.version, driver.inf, driver.class, driver.signer]
        .join(" ")
        .toLowerCase()
        .indexOf(query) !== -1;
    });
  }

  function renderRows() {
    const body = el("drv-rows");
    if (!body || !state.data) return;
    const visible = filteredDrivers();
    const all = state.data.drivers || [];
    const counter = el("drv-counter");
    if (counter) counter.textContent = visible.length + " de " + all.length + " driver(s)";

    if (!visible.length) {
      body.innerHTML =
        '<tr><td colspan="7" class="drv-empty"><strong>Nenhum driver encontrado</strong>' +
        "Tente limpar os filtros ou buscar por outro nome.</td></tr>";
      return;
    }

    body.innerHTML = visible
      .map(function (driver) {
        const signatureClass =
          driver.signed === true ? "ok" : driver.signed === false ? "bad" : "neutral";
        const errorBadge = driver.error_code
          ? ' <span class="drv-code" title="ConfigManagerErrorCode">' + esc(driver.error_code) + "</span>"
          : "";
        const action = driver.official_url
          ? '<a class="drv-btn drv-btn-mini" href="' + esc(driver.official_url) + '" target="_blank" rel="noopener noreferrer" title="Abrir página oficial: ' +
            esc(driver.vendor_brand || "Microsoft Update Catalog") + '">Página oficial</a>'
          : '<span class="drv-muted drv-small">Não disponível</span>';
        return (
          "<tr>" +
          '<td><div class="drv-device">' + esc(driver.device) + errorBadge + "</div>" +
          '<div class="drv-muted drv-small">INF: ' + esc(driver.inf) + "</div></td>" +
          "<td>" + esc(driver.manufacturer) + '<div class="drv-muted drv-small">' + esc(driver.provider) + "</div></td>" +
          '<td class="drv-mono">' + esc(driver.version) + "</td>" +
          '<td class="drv-nowrap">' + esc(driver.date) + "</td>" +
          '<td><span class="drv-badge is-signature-' + signatureClass + '">' + esc(driver.signature) + "</span></td>" +
          '<td><span class="drv-badge is-' + esc(driver.category) + '" title="' + esc(driver.category_reason) + '">' + esc(driver.category_label) + "</span></td>" +
          "<td>" + action + "</td>" +
          "</tr>"
        );
      })
      .join("");
  }

  function renderErrors() {
    const target = el("drv-errors");
    if (!target || !state.data) return;
    const errors = state.data.errors || [];
    const list = errors
      .map(function (error) {
        return (
          "<li>" +
          '<span class="drv-code">' + esc(error.code) + "</span>" +
          "<div><strong>" + esc(error.device) + "</strong>" +
          '<span class="drv-muted">' + esc(error.description) + "</span>" +
          '<span class="drv-muted">Status: ' + esc(error.status) + " &bull; Classe: " + esc(error.class) + "</span></div>" +
          "</li>"
        );
      })
      .join("");
    target.innerHTML =
      "<h3>Dispositivos com erro (" + errors.length + ")</h3>" +
      (errors.length
        ? '<ul class="drv-error-list">' + list + "</ul>"
        : '<p class="drv-muted" style="margin:0">Tudo certo: nenhum dispositivo com ConfigManagerErrorCode diferente de zero.</p>');
  }

  function renderBackups() {
    const target = el("drv-backups");
    if (!target || !state.data) return;
    target.hidden = !state.backupsOpen;
    if (!state.backupsOpen) return;
    if (state.backupsLoading) {
      target.innerHTML =
        "<h3>Backups de drivers " + dots() + "</h3>" +
        '<div class="drv-skeleton-stack"><span class="drv-skel is-line"></span><span class="drv-skel is-line-short"></span></div>';
      return;
    }
    const backups = state.data.backups || [];
    const admin = Boolean(state.data.admin);
    const items = backups
      .map(function (backup) {
        return (
          '<div class="drv-backup-item">' +
          "<div><strong>" + esc(backup.name) + "</strong>" +
          (backup.pre_restore ? ' <span class="drv-badge is-nao_verificado">pré-restauração</span>' : "") +
          '<div class="drv-muted drv-small">' + esc(backup.inf_count) + " INF &bull; " + esc(formatBytes(backup.size_bytes)) +
          (backup.created ? " &bull; " + esc(backup.created.replace("T", " ")) : "") + "</div></div>" +
          '<button type="button" class="drv-btn drv-btn-mini" data-action="restore" data-backup="' + esc(backup.name) + '"' +
          (admin && backup.usable
            ? ""
            : ' disabled title="' + (admin ? "Backup sem arquivos INF" : "Precisa de administrador") + '"') + ">Restaurar</button>" +
          "</div>"
        );
      })
      .join("");
    target.innerHTML =
      "<h3>Backups de drivers</h3>" +
      '<p class="drv-muted drv-small" style="margin:0 0 10px">Pasta: ' + esc(state.data.backup_directory || "data/driver-backups") +
      (admin ? "" : " &bull; <strong>Precisa de administrador</strong>") + "</p>" +
      (backups.length
        ? '<div class="drv-backup-list">' + items + "</div>"
        : '<p class="drv-muted" style="margin:0">Nenhum backup encontrado. Use "Fazer backup" para criar o primeiro.</p>');
    setBusy(state.busy);
  }

  function renderHistory() {
    const target = el("drv-history-panel");
    if (!target) return;
    target.hidden = !state.historyOpen;
    if (!state.historyOpen) return;
    if (!state.history) {
      target.innerHTML = "<h3>Histórico " + dots() + "</h3><p class=\"drv-muted\" style=\"margin:0\">Carregando histórico...</p>";
      return;
    }
    if (state.history.error) {
      target.innerHTML = "<h3>Histórico</h3><p class=\"drv-muted\" style=\"margin:0\">" + esc(state.history.error) + "</p>";
      return;
    }
    const entries = state.history.entries || [];
    target.innerHTML =
      "<h3>Histórico (" + entries.length + ")</h3>" +
      (entries.length
        ? '<div class="drv-history-list">' +
          entries
            .map(function (entry) {
              return (
                '<div class="drv-history-item is-' + esc(entry.status || "ok") + '">' +
                "<time>" + esc(String(entry.ts || "").replace("T", " ")) + "</time>" +
                "<div><strong>" + esc(entry.action || "") + "</strong> " + esc(entry.detail || "") + "</div>" +
                "</div>"
              );
            })
            .join("") +
          "</div>"
        : '<p class="drv-muted" style="margin:0">Nenhuma ação registrada ainda.</p>');
  }

  function renderBios() {
    const target = el("drv-bios-panel");
    if (!target) return;
    target.hidden = !state.biosOpen;
    if (!state.biosOpen) return;
    if (!state.bios || state.bios.loading) {
      target.innerHTML = "<h3>BIOS/UEFI " + dots() + "</h3><p class=\"drv-muted\" style=\"margin:0\">Carregando orientação...</p>";
      return;
    }
    if (state.bios.error) {
      target.innerHTML = "<h3>BIOS/UEFI</h3><p class=\"drv-muted\" style=\"margin:0\">" + esc(state.bios.error) + "</p>";
      return;
    }
    const guide = state.bios;
    const steps = (guide.steps || []).map(function (step) { return "<li>" + esc(step) + "</li>"; }).join("");
    const warnings = (guide.warnings || []).map(esc).join(" ");
    target.innerHTML =
      "<h3>BIOS/UEFI &mdash; apenas orientação manual</h3>" +
      '<p class="drv-muted" style="margin:0 0 6px">' + esc(guide.message || "") + "</p>" +
      "<div><strong>Versão atual:</strong> " + esc(guide.current ? guide.current.version : "Não disponível") +
      " &bull; <strong>Data:</strong> " + esc(guide.current ? guide.current.release_date : "Não disponível") +
      " &bull; <strong>Setup:</strong> " + esc(guide.setup_key) + " &bull; <strong>Boot:</strong> " + esc(guide.boot_key) + "</div>" +
      "<div><strong>Ferramenta oficial:</strong> " + esc(guide.tool) + "</div>" +
      (guide.official_url
        ? '<div style="margin-top:6px"><a class="drv-link" href="' + esc(guide.official_url) + '" target="_blank" rel="noopener noreferrer">Abrir página oficial</a></div>'
        : "") +
      '<ol class="drv-bios-steps">' + steps + "</ol>" +
      (warnings ? '<div class="drv-bios-warn">' + warnings + "</div>" : "");
  }

  /* --------------------------------------------------------- fontes oficiais */

  function sortBrandKeys(keys, brands) {
    return keys.slice().sort(function (a, b) {
      return String((brands[a] || {}).brand || a).localeCompare(
        String((brands[b] || {}).brand || b),
        "pt-BR"
      );
    });
  }

  function sourceCards(keys, brands, currentKey) {
    return keys
      .map(function (key) {
        const item = brands[key] || {};
        const tools = (item.tools || []).join(" / ");
        return (
          '<a class="drv-source-card' + (key === currentKey ? " is-current" : "") + '" href="' +
          esc(item.official_url) + '" target="_blank" rel="noopener noreferrer">' +
          '<span class="drv-source-brand">' + esc(item.brand || key) +
          (key === currentKey ? '<span class="drv-source-current">seu PC</span>' : "") + "</span>" +
          '<span class="drv-source-tools">' + esc(tools || "Site oficial") + "</span>" +
          "</a>"
        );
      })
      .join("");
  }

  function renderSources() {
    const target = el("drv-sources-panel");
    if (!target) return;
    const current = state.sources;
    if (!current || current.loading) {
      target.innerHTML =
        '<div class="drv-panel-head"><h3>Fontes oficiais</h3>' + dots() + "</div>" +
        '<p class="drv-muted drv-small" style="margin:0 0 10px">Procurando os sites oficiais do fabricante do seu PC...</p>' +
        '<div class="drv-skeleton-stack"><span class="drv-skel is-line"></span><span class="drv-skel is-line-short"></span></div>';
      return;
    }
    if (current.error) {
      target.innerHTML =
        '<div class="drv-panel-head"><h3>Fontes oficiais</h3>' +
        '<button type="button" class="drv-btn drv-btn-mini" id="drv-sources-retry" data-action="sources-refresh">Tentar de novo</button></div>' +
        '<p class="drv-muted" style="margin:0">Não foi possível carregar as fontes oficiais: ' + esc(current.error) + "</p>";
      return;
    }
    const data = current.data || {};
    const pc = data.pc || {};
    const brands = data.brands || {};
    const searchLinks = data.search_links || pc.search_links || [];
    const brandKey = pc.brand && brands[pc.brand] ? pc.brand : null;
    const currentSource = brandKey ? brands[brandKey] : null;
    const allKeys = Object.keys(brands);
    const pcKeys = sortBrandKeys(allKeys.filter(function (key) { return (brands[key] || {}).kind === "pc"; }), brands);
    const componentKeys = sortBrandKeys(allKeys.filter(function (key) { return (brands[key] || {}).kind !== "pc"; }), brands);
    target.innerHTML =
      '<div class="drv-panel-head"><h3>Fontes oficiais</h3>' +
      '<button type="button" class="drv-btn drv-btn-mini drv-btn-ghost" data-action="sources-refresh">Atualizar</button></div>' +
      '<p class="drv-muted drv-small" style="margin:0">Links oficiais dos fabricantes. O Carbon Pulse não baixa nem instala drivers.</p>' +
      '<div class="drv-source-hero">' +
        "<div>" +
          '<span class="drv-label">Seu PC</span>' +
          "<strong>" + esc(pc.manufacturer) + " " + esc(pc.model) + "</strong>" +
          '<div class="drv-muted drv-small">Fabricante detectado: ' + esc(pc.brand_label || "Não disponível") + "</div>" +
        "</div>" +
        (currentSource
          ? '<a class="drv-btn drv-btn-mini drv-btn-primary" href="' + esc(currentSource.official_url) +
            '" target="_blank" rel="noopener noreferrer">Site oficial da ' + esc(currentSource.brand) + "</a>"
          : '<span class="drv-muted drv-small">Fabricante não mapeado. Procure o site oficial de quem fez seu PC.</span>') +
      "</div>" +
      (searchLinks.length ? '<div class="drv-links">' + searchLinks.map(linkPill).join("") + "</div>" : "") +
      (pcKeys.length
        ? '<div class="drv-source-group"><span class="drv-source-group-label">Fabricantes de PC</span><div class="drv-source-grid">' +
          sourceCards(pcKeys, brands, brandKey) + "</div></div>"
        : "") +
      (componentKeys.length
        ? '<div class="drv-source-group"><span class="drv-source-group-label">Componentes e Windows</span><div class="drv-source-grid">' +
          sourceCards(componentKeys, brands, brandKey) + "</div></div>"
        : "");
  }

  async function loadSources() {
    state.sources = { loading: true };
    renderSources();
    try {
      state.sources = { data: await apiGet("/api/drivers/sources") };
    } catch (error) {
      state.sources = { error: error.message };
    }
    renderSources();
  }

  /* --------------------------------------------------------------- confirmação */

  function confirmContent(item) {
    if (item.kind === "backup") {
      return {
        tone: "warn",
        icon: "💾",
        title: "Fazer backup dos drivers?",
        lead: "O Carbon Pulse vai copiar os drivers instalados neste PC para uma pasta local.",
        items: [
          "Precisa de permissão de administrador.",
          "Nada é enviado para a internet: o backup fica no seu computador.",
          "Pode demorar alguns minutos. Não feche o aplicativo.",
        ],
        accept: "Sim, fazer backup",
      };
    }
    if (item.kind === "restore") {
      const backup = ((state.data && state.data.backups) || []).filter(function (entry) {
        return entry.name === item.backup;
      })[0];
      return {
        tone: "danger",
        icon: "♻️",
        title: 'Restaurar drivers do backup "' + item.backup + '"?',
        lead:
          "O Carbon Pulse vai instalar de novo os drivers guardados nesse backup" +
          (backup && backup.inf_count != null ? " (" + backup.inf_count + " arquivos INF)" : "") + ".",
        items: [
          "Antes, ele tenta criar um ponto de restauração do Windows.",
          "Ele também salva uma cópia do estado atual dos drivers.",
          "A instalação pode pedir reinicialização do PC.",
          "Precisa de permissão de administrador.",
        ],
        accept: "Sim, restaurar",
      };
    }
    return {
      tone: "danger",
      icon: "🛡️",
      title: "Criar ponto de restauração?",
      lead: "O Windows vai registrar o estado atual do sistema para você poder voltar depois.",
      items: [
        "Isso pode demorar alguns minutos.",
        "Precisa de permissão de administrador.",
        "O ponto de restauração é do Windows, não do Carbon Pulse.",
      ],
      accept: "Sim, criar ponto",
    };
  }

  function renderConfirm() {
    const target = el("drv-confirm");
    if (!target) return;
    const item = state.confirm;
    if (!item) {
      target.hidden = true;
      target.innerHTML = "";
      return;
    }
    const content = confirmContent(item);
    target.hidden = false;
    target.innerHTML =
      '<div class="drv-confirm is-' + esc(content.tone) + '" role="alertdialog" aria-labelledby="drv-confirm-title" aria-describedby="drv-confirm-desc">' +
        '<div class="drv-confirm-icon" aria-hidden="true">' + content.icon + "</div>" +
        '<div class="drv-confirm-body">' +
          '<h3 id="drv-confirm-title">' + esc(content.title) + "</h3>" +
          '<p id="drv-confirm-desc">' + esc(content.lead) + "</p>" +
          '<ul class="drv-confirm-list">' +
            content.items.map(function (text) { return "<li>" + esc(text) + "</li>"; }).join("") +
          "</ul>" +
          '<p class="drv-confirm-note">Nada será feito até você confirmar. Cancelar não muda nada.</p>' +
        "</div>" +
        '<div class="drv-confirm-actions">' +
          '<button type="button" class="drv-btn" data-action="confirm-cancel">Cancelar</button>' +
          '<button type="button" class="drv-btn ' + (content.tone === "danger" ? "drv-btn-danger" : "drv-btn-primary") + '" id="drv-confirm-accept" data-action="confirm-accept">' +
            esc(content.accept) + "</button>" +
        "</div>" +
      "</div>";
    const accept = el("drv-confirm-accept");
    if (accept) accept.focus();
  }

  function renderTaskResult() {
    const target = el("drv-task-result");
    if (!target) return;
    const result = state.taskResult;
    if (!result) {
      target.hidden = true;
      target.innerHTML = "";
      return;
    }
    target.hidden = false;
    target.className = "drv-task-result is-" + (result.ok ? "ok" : "error");
    target.innerHTML =
      '<div class="drv-task-result-body"><strong>' + esc(result.title) + "</strong>" +
      '<span class="drv-mono">' + esc(result.detail) + "</span></div>" +
      '<button type="button" class="drv-alert-close" data-action="dismiss-task-result" aria-label="Fechar resultado">&times;</button>';
  }

  /* -------------------------------------------------------------------- ações */

  async function refresh() {
    if (state.loading) return;
    state.loading = true;
    setBusy(true);
    const progress = el("drv-progress");
    if (progress) progress.hidden = false;
    const refreshButton = el("drv-refresh");
    if (refreshButton) refreshButton.setAttribute("aria-busy", "true");
    if (!state.data) renderSkeletons();
    try {
      const data = await apiGet("/api/drivers");
      state.data = data;
      renderAll();
    } catch (error) {
      showAlert("error", "Não foi possível carregar os drivers: " + error.message);
      if (!state.data) {
        const body = el("drv-rows");
        if (body) {
          body.innerHTML =
            '<tr><td colspan="7" class="drv-empty"><strong>Não foi possível carregar o inventário</strong>' +
            "A API local respondeu com erro. Use Atualizar para tentar de novo.</td></tr>";
        }
        const pc = el("drv-pc");
        if (pc) pc.innerHTML = "";
        const stats = el("drv-stats");
        if (stats) stats.innerHTML = "";
      }
    } finally {
      state.loading = false;
      setBusy(state.busy);
      if (progress) progress.hidden = true;
      if (refreshButton) refreshButton.removeAttribute("aria-busy");
    }
  }

  function askBackup() {
    if (state.busy) return;
    if (state.data && state.data.admin === false) {
      showAlert("warn", "O backup precisa de administrador. Abra o Carbon Pulse como administrador e tente de novo.");
      return;
    }
    state.confirm = { kind: "backup" };
    renderConfirm();
  }

  function askRestore(name) {
    if (state.busy || !name) return;
    if (state.data && state.data.admin === false) {
      showAlert("warn", "A restauração precisa de administrador. Abra o Carbon Pulse como administrador e tente de novo.");
      return;
    }
    state.confirm = { kind: "restore", backup: name };
    renderConfirm();
  }

  function askRestorePoint() {
    if (state.busy) return;
    if (state.data && state.data.admin === false) {
      showAlert("warn", "Criar ponto de restauração precisa de administrador. Abra o Carbon Pulse como administrador e tente de novo.");
      return;
    }
    state.confirm = { kind: "restore_point" };
    renderConfirm();
  }

  function cancelConfirm() {
    if (state.busy) return;
    state.confirm = null;
    renderConfirm();
  }

  function acceptConfirm() {
    const item = state.confirm;
    if (!item || state.busy) return;
    state.confirm = null;
    renderConfirm();
    if (item.kind === "backup") doBackup();
    else if (item.kind === "restore") doRestore(item.backup);
    else if (item.kind === "restore_point") doRestorePoint();
  }

  async function doBackup() {
    if (state.busy) return;
    if (state.data && state.data.admin === false) {
      showAlert("warn", "O backup precisa de administrador. Abra o Carbon Pulse como administrador e tente de novo.");
      return;
    }
    await runTask(el("drv-backup"), "Fazendo backup...", async function () {
      showAlert("warn", "Exportando os drivers com o pnputil. Isso pode demorar alguns minutos.");
      try {
        const result = await apiPost("/api/drivers/backup", {});
        if (result.ok) {
          showAlert("ok", "Backup concluído: " + (result.inf_count || 0) + " arquivo(s) INF copiados. " + (result.message || ""));
        } else {
          showAlert("error", result.message || "O backup não foi concluído.");
        }
        await refresh();
        if (state.historyOpen) await loadHistory();
      } catch (error) {
        showAlert("error", "Não foi possível fazer o backup. " + error.message);
      }
    });
  }

  async function doRestore(name) {
    if (state.busy || !name) return;
    if (state.data && state.data.admin === false) {
      showAlert("warn", "A restauração precisa de administrador. Abra o Carbon Pulse como administrador e tente de novo.");
      return;
    }
    await runTask(findRestoreButton(name), "Restaurando...", async function () {
      showAlert("warn", 'Restaurando os drivers do backup "' + name + '". Não feche o aplicativo.');
      try {
        const result = await apiPost("/api/drivers/restore", { backup: name, confirm: true });
        if (result.ok) {
          const point = result.restore_point && result.restore_point.ok
            ? "Ponto de restauração criado."
            : (result.restore_point && result.restore_point.message) || "Ponto de restauração: não disponível.";
          showAlert("ok", "Restauração concluída. " + point + " Cópia do estado anterior: " + result.snapshot + ".");
        } else {
          showAlert("error", result.message || "A restauração não foi concluída.");
        }
        await refresh();
        if (state.historyOpen) await loadHistory();
      } catch (error) {
        showAlert("error", "Não foi possível restaurar os drivers. " + error.message);
      }
    });
  }

  async function doRestorePoint() {
    if (state.busy) return;
    if (state.data && state.data.admin === false) {
      showAlert("warn", "Criar ponto de restauração precisa de administrador. Abra o Carbon Pulse como administrador e tente de novo.");
      return;
    }
    await runTask(el("drv-restore-point"), "Criando ponto...", async function () {
      try {
        const result = await apiPost("/api/drivers/restore_point", {});
        const message = result.message || (result.ok ? "Ponto de restauração criado." : "O Windows não criou o ponto de restauração.");
        state.taskResult = {
          ok: Boolean(result.ok),
          title: result.ok ? "Ponto de restauração" : "Ponto de restauração não criado",
          detail: message,
        };
        showAlert(result.ok ? "ok" : "error", message);
      } catch (error) {
        state.taskResult = { ok: false, title: "Ponto de restauração não criado", detail: error.message };
        showAlert("error", "Não foi possível criar o ponto de restauração. " + error.message);
      }
      renderTaskResult();
    });
  }

  async function generateReport() {
    if (state.busy) return;
    await runTask(el("drv-report"), "Gerando...", async function () {
      try {
        const result = await apiGet("/api/drivers/report");
        const path = result.path || result.file || result.output || result.report_path || (result.report && result.report.path) || "";
        const message = result.message || "Relatório gerado.";
        state.taskResult = {
          ok: true,
          title: "Relatório de drivers gerado",
          detail: path || message,
        };
        showAlert("ok", path ? "Relatório salvo em: " + path : message);
      } catch (error) {
        state.taskResult = { ok: false, title: "Relatório não disponível", detail: error.message };
        showAlert("error", "Não foi possível gerar o relatório. " + error.message);
      }
      renderTaskResult();
    });
  }

  async function loadHistory() {
    state.history = null;
    renderHistory();
    try {
      const data = await apiGet("/api/drivers/history");
      state.history = { entries: data.entries || [] };
    } catch (error) {
      state.history = { error: "Não foi possível carregar o histórico: " + error.message };
    }
    renderHistory();
  }

  async function toggleHistory() {
    state.historyOpen = !state.historyOpen;
    renderHistory();
    if (state.historyOpen) await loadHistory();
  }

  async function toggleBackups() {
    state.backupsOpen = !state.backupsOpen;
    if (!state.backupsOpen) {
      renderBackups();
      return;
    }
    state.backupsLoading = true;
    renderBackups();
    try {
      const data = await apiGet("/api/drivers/backups");
      if (state.data) {
        state.data.backups = data.backups || [];
        state.data.backup_directory = data.directory;
        state.data.admin = data.admin;
      }
    } catch (error) {
      showAlert("error", "Não foi possível listar os backups: " + error.message);
    } finally {
      state.backupsLoading = false;
    }
    renderBackups();
  }

  async function toggleBios() {
    if (state.biosOpen) {
      state.biosOpen = false;
      renderBios();
      return;
    }
    state.biosOpen = true;
    state.bios = { loading: true };
    renderBios();
    try {
      state.bios = await apiGet("/api/drivers/bios");
    } catch (error) {
      state.bios = { error: "Não foi possível carregar a orientação de BIOS: " + error.message };
    }
    renderBios();
  }

  function renderAll() {
    if (!state.data) return;
    renderPc();
    renderStats();
    renderFilters();
    renderRows();
    renderErrors();
    renderBackups();
    if (state.historyOpen) renderHistory();
    if (state.biosOpen) renderBios();
    setBusy(state.busy);
  }

  /* ------------------------------------------------------------------ eventos */

  function handleClick(event) {
    const target = event.target.closest("[data-action]");
    if (!target || !state.root || !state.root.contains(target)) return;
    const action = target.getAttribute("data-action");
    if (action === "refresh") refresh();
    else if (action === "backup") askBackup();
    else if (action === "history") toggleHistory();
    else if (action === "restore-toggle") toggleBackups();
    else if (action === "restore") askRestore(target.getAttribute("data-backup"));
    else if (action === "restore-point") askRestorePoint();
    else if (action === "report") generateReport();
    else if (action === "sources-refresh") loadSources();
    else if (action === "confirm-accept") acceptConfirm();
    else if (action === "confirm-cancel") cancelConfirm();
    else if (action === "dismiss-task-result") {
      state.taskResult = null;
      renderTaskResult();
    }
    else if (action === "bios") toggleBios();
    else if (action === "dismiss-alert") hideAlert();
  }

  function handleKeydown(event) {
    if (event.key === "Escape" && state.confirm && !state.busy) {
      cancelConfirm();
    }
  }

  function handleInput(event) {
    if (event.target && event.target.id === "drv-filter-text") {
      state.filters.text = event.target.value;
      renderRows();
    }
  }

  function handleChange(event) {
    const id = event.target && event.target.id;
    if (id === "drv-filter-category") state.filters.category = event.target.value;
    else if (id === "drv-filter-class") state.filters.className = event.target.value;
    else if (id === "drv-filter-signature") state.filters.signature = event.target.value;
    else return;
    renderRows();
  }

  /* --------------------------------------------------------------------- ciclo */

  function mount(root) {
    if (!root) throw new Error("CarbonPages.drivers.mount: elemento inválido.");
    injectStyles();
    state.root = root;
    root.innerHTML = pageTemplate();
    root.onclick = handleClick;
    root.oninput = handleInput;
    root.onchange = handleChange;
    root.onkeydown = handleKeydown;
    refresh();
    loadSources();
  }

  function unmount() {
    if (state.root) {
      state.root.onclick = null;
      state.root.oninput = null;
      state.root.onchange = null;
      state.root.onkeydown = null;
      state.root.innerHTML = "";
    }
    state.root = null;
    state.data = null;
    state.loading = false;
    state.busy = false;
    state.history = null;
    state.bios = null;
    state.confirm = null;
    state.sources = null;
    state.taskResult = null;
    state.backupsOpen = false;
    state.backupsLoading = false;
    state.historyOpen = false;
    state.biosOpen = false;
  }

  const page = {
    id: "drivers",
    titulo: "Drivers",
    mount: mount,
    render: mount,
    unmount: unmount,
    refresh: refresh,
  };
  window.CarbonPages = window.CarbonPages || {};
  window.CarbonPages.drivers = page;
  window.DriversPage = page;

  // Auto-montagem quando o shell já criou o contêiner da página.
  function autoMount() {
    const container = document.getElementById("page-drivers");
    if (container) mount(container);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", autoMount);
  } else {
    autoMount();
  }
})();
