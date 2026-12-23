/* Carbon Pulse - página "Rede e Internet" (A-UI-REDE)
 *
 * Interface esperada pelo shell:
 *   CP.registerPage({ id: "network", titulo: "Rede e Internet", icone: "🌐", render })
 *   window.CarbonPages.network = { id, titulo, icone, mount, render, unmount }
 *
 * API local usada (somente 127.0.0.1):
 *   GET  /api/network_status               -> estado real da conexão
 *   POST /api/network_fix                  -> reativa a janela TCP e reparos seguros
 *   POST /api/network_dns_flush            -> limpa o cache de DNS
 *   POST /api/network_speedtest {bytes}    -> teste de velocidade (download)
 *
 * Nenhum número é inventado: campo ausente/vazio vira "Não disponível".
 * Se a API falhar, a mensagem de erro real é mostrada na tela.
 */
(function () {
  "use strict";

  const STYLE_ID = "cp-network-style";
  const SPEEDTEST_BYTES = 2000000; // 2 MB de dados no teste de download

  const AUTOTUNING_ON = {
    tone: "on",
    label: "Ligado (normal)",
    hint: "O Windows está aumentando e diminuindo a \"porta de entrega\" dos dados sozinho. Isso ajuda a internet a ficar rápida.",
  };
  const AUTOTUNING_OFF = {
    tone: "off",
    label: "Desligado (pode deixar a internet lenta)",
    hint: "O ajuste automático está desligado. Clique em \"Consertar minha internet\" para ligar de novo.",
  };

  const state = {
    root: null,
    status: null,
    statusError: null,
    loading: false,
    busy: false,
    confirmFix: false,
    speed: { running: false, done: false, mbps: null, error: null, note: null },
  };

  /* ------------------------------------------------------------- utilidades */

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

  function asObject(value) {
    return value && typeof value === "object" && !Array.isArray(value) ? value : null;
  }

  function pick(object, keys) {
    if (!object || typeof object !== "object") return undefined;
    for (let i = 0; i < keys.length; i += 1) {
      const value = object[keys[i]];
      if (value !== undefined && value !== null && value !== "") return value;
    }
    return undefined;
  }

  function firstValue() {
    for (let i = 0; i < arguments.length; i += 1) {
      const value = arguments[i];
      if (value !== undefined && value !== null && value !== "") return value;
    }
    return null;
  }

  function formatNumber(value) {
    const number = Number(value);
    if (!isFinite(number)) return String(value);
    const rounded = Math.round(number * 10) / 10;
    return String(rounded).replace(".", ",");
  }

  function textOrUnavailable(value) {
    if (value === null || value === undefined) return "Não disponível";
    if (Array.isArray(value)) {
      const parts = value.map(textOrUnavailable).filter(function (part) {
        return part && part !== "Não disponível";
      });
      return parts.length ? parts.join(", ") : "Não disponível";
    }
    if (typeof value === "object") {
      const inner = pick(value, [
        "name", "address", "server", "servers", "ip", "value", "label", "text", "title",
      ]);
      if (inner !== undefined) return textOrUnavailable(inner);
      return "Não disponível";
    }
    const text = String(value).trim();
    return text ? text : "Não disponível";
  }

  function formatSpeed(value) {
    if (value === null || value === undefined) return "Não disponível";
    if (typeof value === "number" && isFinite(value)) return formatNumber(value) + " Mbps";
    const text = String(value).trim();
    if (!text) return "Não disponível";
    if (/^\d+([.,]\d+)?$/.test(text)) return text.replace(".", ",") + " Mbps";
    return text;
  }

  function autotuningInfo(raw) {
    let value = raw;
    if (value && typeof value === "object") {
      const enabled = pick(value, ["enabled", "ligado", "on", "is_enabled"]);
      if (enabled !== undefined) value = enabled;
      else value = pick(value, ["level", "state", "status", "value", "autotuning", "receive_window"]);
    }
    if (value === null || value === undefined || value === "") {
      return {
        tone: "unknown",
        label: "Não disponível",
        hint: "O Windows não informou como está o ajuste da janela TCP.",
      };
    }
    if (typeof value === "boolean") return value ? AUTOTUNING_ON : AUTOTUNING_OFF;
    const text = String(value).trim();
    const lower = text.toLowerCase();
    if (["normal", "on", "enabled", "ligado", "ativo", "true", "1"].indexOf(lower) !== -1) {
      return AUTOTUNING_ON;
    }
    if (["disabled", "off", "desligado", "inativo", "false", "0"].indexOf(lower) !== -1) {
      return AUTOTUNING_OFF;
    }
    if (lower.indexOf("restricted") !== -1 || lower.indexOf("limitad") !== -1) {
      return {
        tone: "warn",
        label: "Ligado, mas limitado",
        hint: "O Windows está com o ajuste no modo '" + text + "'. Isso pode deixar o download mais lento.",
      };
    }
    return {
      tone: "unknown",
      label: text,
      hint: "Valor informado pelo Windows: '" + text + "'.",
    };
  }

  function findAutotuning(raw) {
    let value = pick(raw, [
      "tcp_autotuning", "autotuning", "tcp_auto_tuning", "window_autotuning",
      "receive_window_autotuning", "tcp_window_autotuning", "tcp_receive_window",
      "auto_tuning",
    ]);
    if (value === undefined) {
      const tcp = asObject(pick(raw, ["tcp", "tcp_settings", "tcpip", "tcp_info"]));
      if (tcp) {
        value = pick(tcp, [
          "autotuning", "auto_tuning", "receive_window", "window_autotuning",
          "receive_window_autotuning", "level",
        ]);
      }
    }
    return value === undefined ? null : value;
  }

  function resultMessage(result, fallback) {
    const message = pick(result, ["message", "mensagem", "detail", "details"]);
    if (message !== undefined) return textOrUnavailable(message);
    const changed = pick(result, ["changed", "changes", "actions", "applied"]);
    if (Array.isArray(changed) && changed.length) {
      return changed
        .map(function (item) {
          return typeof item === "string" ? item : textOrUnavailable(item);
        })
        .join(" ");
    }
    return fallback;
  }

  /* ------------------------------------------------------------------- API */

  async function readJson(response) {
    try {
      return await response.json();
    } catch (error) {
      throw new Error("Resposta inválida da API (" + response.status + ").");
    }
  }

  async function apiGet(path) {
    const response = await fetch(path, { headers: { Accept: "application/json" } });
    const data = await readJson(response);
    if (!response.ok || !data || data.ok === false) {
      throw new Error((data && data.message) || "Falha na API (" + response.status + ").");
    }
    return data;
  }

  async function apiPost(path, body) {
    const response = await fetch(path, {
      method: "POST",
      headers: { Accept: "application/json", "Content-Type": "application/json", "X-Carbon": "1" },
      body: JSON.stringify(body || {}),
    });
    const data = await readJson(response);
    if (!response.ok || (data && data.ok === false)) {
      throw new Error((data && data.message) || "Falha na API (" + response.status + ").");
    }
    return data || {};
  }

  /* ---------------------------------------------------------------- estilos */

  function injectStyles() {
    if (document.getElementById(STYLE_ID)) return;
    const style = document.createElement("style");
    style.id = STYLE_ID;
    style.textContent = `
.net-page {
  --net-bg: var(--cp-bg, #0a0a0b);
  --net-surface: var(--cp-surface, #121214);
  --net-surface-2: var(--cp-surface-2, #1a1a1e);
  --net-border: var(--cp-border, #2a2a31);
  --net-text: var(--cp-text, #ececef);
  --net-muted: var(--cp-muted, #9b9ba4);
  --net-red: var(--cp-red, #d21f2b);
  --net-green: #3fb950;
  --net-amber: #d29922;
  --net-dur: var(--dur, 200ms);
  --net-ease: var(--ease, cubic-bezier(.2, .7, .2, 1));
  background: var(--net-bg);
  color: var(--net-text);
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 18px;
  min-height: 100%;
  box-sizing: border-box;
  font-size: 14px;
}
.net-page *, .net-page *::before, .net-page *::after { box-sizing: border-box; }
.net-page [hidden] { display: none !important; }
.net-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 14px; flex-wrap: wrap; }
.net-title { margin: 0; font-size: 22px; letter-spacing: .3px; }
.net-sub { margin: 5px 0 0; color: var(--net-muted); font-size: 13px; max-width: 70ch; }
.net-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.net-btn {
  display: inline-flex; align-items: center; justify-content: center; gap: 8px;
  background: var(--net-surface-2); color: inherit; border: 1px solid var(--net-border);
  border-radius: 10px; padding: 10px 14px; cursor: pointer; font: inherit; font-size: 13px;
  font-weight: 600; min-height: 38px;
  transition: transform var(--net-dur) var(--net-ease), opacity var(--net-dur) var(--net-ease);
}
.net-btn:hover:not(:disabled) { transform: translateY(-1px); border-color: var(--net-red); }
.net-btn:active:not(:disabled) { transform: translateY(0) scale(.985); }
.net-btn:focus-visible { outline: 2px solid var(--net-red); outline-offset: 2px; }
.net-btn:disabled { opacity: .45; cursor: not-allowed; }
.net-btn-icon { font-size: 14px; line-height: 1; flex: none; }
.net-btn-primary { background: linear-gradient(180deg, #e02a38 0%, #b51824 100%); border-color: transparent; color: #fff; }
.net-btn-primary:hover:not(:disabled) { border-color: transparent; }
.net-btn-primary.is-confirming { background: linear-gradient(180deg, #e5ac2e 0%, #c8901a 100%); color: #241a02; }
.net-alert {
  display: flex; align-items: center; gap: 10px;
  padding: 11px 13px; border-radius: 10px; border: 1px solid var(--net-border);
  background: var(--net-surface); font-size: 13px;
}
.net-alert::before {
  flex: none; width: 18px; height: 18px; border-radius: 50%;
  display: inline-flex; align-items: center; justify-content: center;
  border: 1px solid currentColor; font-size: 11px; font-weight: 800;
}
.net-alert-text { flex: 1 1 auto; min-width: 0; }
.net-alert.is-ok { border-color: rgba(63, 185, 80, .5); background: rgba(63, 185, 80, .08); }
.net-alert.is-ok::before { content: "✓"; color: var(--net-green); }
.net-alert.is-error { border-color: rgba(210, 31, 43, .55); background: rgba(210, 31, 43, .1); }
.net-alert.is-error::before { content: "!"; color: #ff7b84; }
.net-alert.is-warn { border-color: rgba(210, 153, 34, .5); background: rgba(210, 153, 34, .08); }
.net-alert.is-warn::before { content: "!"; color: var(--net-amber); }
.net-alert-close {
  margin-left: auto; flex: none; background: none; border: 0; color: inherit;
  font-size: 18px; cursor: pointer; line-height: 1; padding: 2px 5px; border-radius: 6px;
  transition: transform var(--net-dur) var(--net-ease), opacity var(--net-dur) var(--net-ease);
}
.net-alert-close:hover { transform: scale(1.12); }
.net-alert-close:focus-visible { outline: 2px solid var(--net-red); outline-offset: 1px; }
.net-status {
  position: relative; overflow: hidden;
  background: linear-gradient(140deg, var(--net-surface-2) 0%, var(--net-surface) 62%);
  border: 1px solid var(--net-border); border-radius: 14px; padding: 18px;
}
.net-status::before {
  content: ""; position: absolute; inset: 0 0 auto 0; height: 2px;
  background: linear-gradient(90deg, var(--net-red), rgba(210, 31, 43, 0) 65%);
}
.net-status-top { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.net-eyebrow {
  display: inline-flex; align-items: center; gap: 8px;
  text-transform: uppercase; letter-spacing: .12em; font-size: 10px;
  color: var(--net-red); font-weight: 700;
}
.net-status-dot { width: 10px; height: 10px; border-radius: 50%; flex: none; background: var(--net-muted); }
.net-status-dot.is-on { background: var(--net-green); box-shadow: 0 0 10px rgba(63, 185, 80, .55); }
.net-status-dot.is-off { background: #ff7b84; box-shadow: 0 0 10px rgba(255, 123, 132, .55); }
.net-status-dot.is-warn { background: var(--net-amber); box-shadow: 0 0 10px rgba(210, 153, 34, .55); }
.net-status-dot.is-unknown { background: var(--net-muted); }
.net-status-title { margin: 6px 0 14px; font-size: 21px; line-height: 1.25; word-break: break-word; }
.net-status-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 10px; }
.net-field {
  background: rgba(255, 255, 255, .03); border: 1px solid rgba(255, 255, 255, .055);
  border-radius: 10px; padding: 10px 12px; min-width: 0;
}
.net-label { display: block; font-size: 10px; text-transform: uppercase; letter-spacing: .08em; color: var(--net-muted); margin-bottom: 4px; }
.net-field strong { display: block; font-size: 13.5px; line-height: 1.4; word-break: break-word; }
.net-field.is-tone-on { border-color: rgba(63, 185, 80, .35); background: rgba(63, 185, 80, .07); }
.net-field.is-tone-off { border-color: rgba(210, 31, 43, .4); background: rgba(210, 31, 43, .08); }
.net-field.is-tone-warn { border-color: rgba(210, 153, 34, .4); background: rgba(210, 153, 34, .07); }
.net-tone-on { color: var(--net-green); }
.net-tone-off { color: #ff7b84; }
.net-tone-warn { color: var(--net-amber); }
.net-tone-unknown { color: var(--net-muted); }
.net-hint { margin: 12px 0 0; color: var(--net-muted); font-size: 12.5px; line-height: 1.55; }
.net-hint.is-warn { color: var(--net-amber); }
.net-hint.is-error { color: #ff7b84; }
.net-muted { color: var(--net-muted); }
.net-loading { display: flex; align-items: center; gap: 10px; margin-top: 12px; color: var(--net-muted); font-size: 13px; }
.net-loading-dot { width: 8px; height: 8px; border-radius: 50%; flex: none; background: var(--net-red); animation: net-blink 1.1s ease-in-out infinite; }
@keyframes net-blink { 0%, 100% { opacity: .25; } 50% { opacity: 1; } }
.net-action-card {
  border: 1px solid var(--net-border); border-radius: 14px; background: var(--net-surface);
  padding: 16px; display: flex; flex-direction: column; gap: 12px; align-items: stretch;
}
.net-action-card h2 { margin: 0; font-size: 15.5px; letter-spacing: .2px; }
.net-action-card p { margin: 0; color: var(--net-muted); font-size: 13px; line-height: 1.55; }
.net-action-card .net-btn { width: 100%; }
p.net-btn-hint {
  margin: -2px 0 0; color: var(--net-muted); font-size: 12px; line-height: 1.5;
  display: flex; align-items: flex-start; gap: 7px;
}
.net-btn-hint::before {
  content: "i"; flex: none; width: 14px; height: 14px; margin-top: 1px;
  border: 1px solid var(--net-border); border-radius: 50%;
  display: inline-flex; align-items: center; justify-content: center;
  font-size: 9px; font-weight: 700; color: var(--net-muted);
}
.net-fix-card { border-color: rgba(210, 31, 43, .35); background: linear-gradient(160deg, rgba(210, 31, 43, .07), var(--net-surface) 55%); }
.net-confirm {
  width: 100%; border: 1px solid rgba(210, 153, 34, .45); background: rgba(210, 153, 34, .07);
  border-radius: 10px; padding: 12px; font-size: 13px;
  display: flex; flex-direction: column; gap: 8px; align-items: flex-start;
}
.net-confirm strong { margin: 0; color: var(--net-amber); }
.net-confirm p { margin: 0; color: var(--net-text); line-height: 1.5; }
.net-confirm .net-btn { width: auto; }
.net-action-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 12px; }
.net-progress { width: 100%; display: flex; flex-direction: column; gap: 8px; }
.net-progress-track {
  position: relative; height: 8px; border-radius: 999px;
  background: rgba(255, 255, 255, .055); border: 1px solid var(--net-border); overflow: hidden;
}
.net-progress-fill {
  height: 100%; width: 100%; border-radius: 999px;
  background: linear-gradient(90deg, #7d0d18, var(--net-red));
  transform: scaleX(0); transform-origin: left center;
  transition: transform calc(var(--net-dur) * 2) var(--net-ease);
}
.net-progress-track.is-running .net-progress-fill {
  width: 38%; transform: none;
  background: linear-gradient(90deg, rgba(210, 31, 43, 0), var(--net-red));
  animation: net-slide 1.4s var(--net-ease) infinite;
}
.net-progress-track.is-done .net-progress-fill { transform: scaleX(1); background: linear-gradient(90deg, #1f7a37, var(--net-green)); }
.net-progress-track.is-error .net-progress-fill { transform: scaleX(1); background: linear-gradient(90deg, #8a6414, var(--net-amber)); }
.net-progress-track.is-empty .net-progress-fill { transform: scaleX(1); background: linear-gradient(90deg, #4a4a52, var(--net-muted)); }
.net-progress-label { font-size: 12px; color: var(--net-muted); }
@keyframes net-slide { 0% { transform: translateX(-110%); } 100% { transform: translateX(290%); } }
.net-speed-result { width: 100%; }
.net-speed-result p { margin: 0; }
.net-speed-big { display: flex; align-items: baseline; gap: 8px; animation: net-pop 320ms var(--net-ease) both; }
.net-speed-value { font-size: 46px; line-height: 1; font-weight: 800; letter-spacing: -.03em; font-variant-numeric: tabular-nums; }
.net-speed-unit { font-size: 12px; font-weight: 700; letter-spacing: .1em; text-transform: uppercase; color: var(--net-muted); }
p.net-speed-caption { margin: 6px 0 0; color: var(--net-muted); font-size: 12px; line-height: 1.5; }
.net-speed-result .net-hint { margin-top: 6px; }
@keyframes net-pop { from { transform: translateY(4px) scale(.98); opacity: 0; } to { transform: none; opacity: 1; } }
.net-explain { border: 1px solid var(--net-border); border-radius: 14px; background: var(--net-surface); padding: 18px; }
.net-explain h2 { margin: 0 0 12px; font-size: 16.5px; }
.net-explain p { margin: 0 0 10px; line-height: 1.65; font-size: 13.5px; color: var(--net-muted); }
.net-explain p:last-child { margin-bottom: 0; }
.net-explain strong { color: var(--net-text); }
@media (max-width: 720px) {
  .net-page { padding: 12px; }
  .net-status { padding: 14px; }
  .net-status-title { font-size: 18px; }
  .net-speed-value { font-size: 38px; }
}
@media (prefers-reduced-motion: reduce) {
  .net-page *, .net-page *::before, .net-page *::after { animation: none !important; transition: none !important; }
  .net-progress-track.is-running .net-progress-fill { width: 100%; transform: none; opacity: .55; }
}
body.motion-off .net-page *,
body.motion-off .net-page *::before,
body.motion-off .net-page *::after { animation: none !important; transition: none !important; }
body.motion-off .net-progress-track.is-running .net-progress-fill { width: 100%; transform: none; opacity: .55; }
body.motion-reduced .net-progress-track.is-running .net-progress-fill { animation: none; width: 100%; transform: none; opacity: .55; }
body.motion-reduced .net-loading-dot { animation: none; opacity: .7; }
body.motion-reduced .net-speed-big { animation: none; }
body.super-low-end .net-status,
body.super-low-end .net-fix-card { background: var(--net-surface); }
body.super-low-end .net-status::before { display: none; }
body.super-low-end .net-status-dot { box-shadow: none; }
body.super-low-end .net-btn-primary { background: var(--net-red); }
body.super-low-end .net-progress-fill { background: var(--net-red); }
body.super-low-end .net-progress-track.is-running .net-progress-fill { animation: none; width: 100%; transform: none; opacity: .55; }
`;
    document.head.appendChild(style);
  }

  /* --------------------------------------------------------------- template */

  function pageTemplate() {
    return `
<section class="net-page">
  <header class="net-head">
    <div>
      <h1 class="net-title">Rede e Internet</h1>
      <p class="net-sub">Veja como está a sua conexão e conserte problemas comuns. Você confirma antes de qualquer mudança.</p>
    </div>
    <div class="net-actions">
      <button type="button" class="net-btn" id="net-refresh" data-action="refresh"><span class="net-btn-icon" aria-hidden="true">⟳</span><span>Ver de novo</span></button>
    </div>
  </header>

  <div class="net-alert" id="net-alert" role="status" hidden></div>

  <div id="net-status"></div>

  <article class="net-action-card net-fix-card">
    <div>
      <h2>Consertar minha internet</h2>
      <p>Liga de novo o ajuste automático da janela do TCP (a "porta de entrega" dos dados) e faz reparos seguros de rede. Isso não apaga os seus arquivos.</p>
    </div>
    <div class="net-confirm" id="net-fix-confirm" hidden>
      <strong>Confirma o conserto?</strong>
      <p>O Carbon Pulse vai reativar o ajuste automático da janela de recebimento do Windows. O que for mudado fica registrado no histórico.</p>
      <button type="button" class="net-btn" data-action="fix-cancel">Cancelar</button>
    </div>
    <button type="button" class="net-btn net-btn-primary" id="net-fix" data-action="fix"><span class="net-btn-icon" aria-hidden="true">🛠️</span><span class="net-btn-label">Consertar minha internet</span></button>
    <p class="net-btn-hint">Reativa o ajuste da janela TCP. Você confirma antes de qualquer mudança.</p>
  </article>

  <div class="net-action-grid">
    <article class="net-action-card">
      <h2>Limpar cache de DNS</h2>
      <p>O Windows guarda o "endereço" dos sites para abrir mais rápido. Se um site mudou de lugar, ele pode não abrir. Este botão apaga essa lista guardada.</p>
      <button type="button" class="net-btn" id="net-dns" data-action="dns"><span class="net-btn-icon" aria-hidden="true">🧹</span><span class="net-btn-label">Limpar cache de DNS</span></button>
      <p class="net-btn-hint">Apaga só a lista de endereços guardados. Não apaga os seus arquivos.</p>
    </article>

    <article class="net-action-card">
      <h2>Medir velocidade</h2>
      <p>Faz um teste de download e mostra quantos Mbps chegam até você. Quanto maior o número, mais rápido para baixar.</p>
      <button type="button" class="net-btn" id="net-speedtest" data-action="speedtest"><span class="net-btn-icon" aria-hidden="true">⚡</span><span class="net-btn-label">Medir velocidade</span></button>
      <p class="net-btn-hint">Baixa 2 MB de teste e mostra a velocidade medida na hora.</p>
      <div class="net-progress" id="net-progress" hidden>
        <div class="net-progress-track" id="net-progress-track">
          <div class="net-progress-fill" id="net-progress-fill"></div>
        </div>
        <span class="net-progress-label" id="net-progress-label"></span>
      </div>
      <div class="net-speed-result" id="net-speed-result" aria-live="polite"></div>
    </article>
  </div>

  <section class="net-explain" aria-labelledby="net-explain-title">
    <h2 id="net-explain-title">Por que minha internet fica lenta?</h2>
    <p>Pense na internet como água passando por um cano. Se o cano é largo, passa muita água de uma vez. Se alguma coisa aperta o cano, passa pouca água, mesmo que o reservatório esteja cheio.</p>
    <p>No computador é parecido: quando você baixa alguma coisa, os dados chegam como caixinhas de uma entrega. A <strong>janela de recebimento</strong> é o tamanho da porta onde as caixinhas entram. O Windows sabe aumentar e diminuir essa porta sozinho, conforme a entrega vai indo bem. Esse é o <strong>Ajuste Automático da Janela de Recebimento</strong> do TCP.</p>
    <p>Às vezes esse ajuste automático é desligado (por um programa, por um "otimizador" ou por uma configuração do sistema). Aí a porta fica pequena: as caixinhas entram uma de cada vez e o download fica lento, mesmo que a sua conexão seja rápida. É como uma entrega em que o entregador só pode deixar um pacote por vez na porta.</p>
    <p>O cartão lá em cima mostra se o ajuste está <strong>ligado</strong> ou <strong>desligado</strong>. O botão <strong>"Consertar minha internet"</strong> liga o ajuste de volta e registra no histórico o que foi feito.</p>
    <p>Também vale conferir outras coisas: o <strong>sinal do Wi-Fi</strong> (quanto mais longe do roteador, mais fraco e mais lento) e a <strong>economia de energia do adaptador de rede</strong> (quando o Windows desliga o adaptador para economizar bateria, a internet pode cair ou ficar lenta).</p>
  </section>
</section>`;
  }

  /* ------------------------------------------------------------ renderização */

  function showAlert(kind, message) {
    const alert = el("net-alert");
    if (!alert) return;
    alert.hidden = false;
    alert.className = "net-alert is-" + kind;
    alert.innerHTML =
      '<span class="net-alert-text">' + esc(message) + "</span>" +
      '<button type="button" class="net-alert-close" aria-label="Fechar" data-action="dismiss-alert">&times;</button>';
  }

  function hideAlert() {
    const alert = el("net-alert");
    if (alert) {
      alert.hidden = true;
      alert.innerHTML = "";
    }
  }

  function field(label, value, tone) {
    return (
      '<div class="net-field' + (tone ? " is-tone-" + esc(tone) : "") + '">' +
      '<span class="net-label">' + esc(label) + "</span>" +
      '<strong class="' + (tone ? "net-tone-" + esc(tone) : "") + '">' + esc(value) + "</strong>" +
      "</div>"
    );
  }

  function renderStatus() {
    const target = el("net-status");
    if (!target) return;
    if (!state.status) {
      target.innerHTML =
        '<article class="net-status">' +
        '<div class="net-status-top">' +
        '<span class="net-eyebrow">Sua conexão agora</span>' +
        '<span class="net-status-dot is-unknown" aria-hidden="true"></span>' +
        "</div>" +
        (state.statusError
          ? '<p class="net-hint is-error">Não foi possível ver a conexão: ' + esc(state.statusError) + "</p>"
          : '<p class="net-hint">Olhando como está a sua internet…</p>' +
            '<div class="net-loading"><span class="net-loading-dot" aria-hidden="true"></span><span>Buscando o estado da conexão…</span></div>') +
        "</article>";
      return;
    }

    const raw = state.status;
    const wifiObject = asObject(pick(raw, ["wifi", "wi_fi", "wlan"]));
    const linkRaw = firstValue(
      pick(raw, ["link", "conexao", "connection", "link_name", "interface", "adapter", "connection_name"]),
      wifiObject ? pick(wifiObject, ["name", "ssid", "adapter", "interface"]) : undefined
    );
    const linkObject = asObject(linkRaw);
    const speedRaw = firstValue(
      pick(raw, ["link_speed_mbps", "speed_mbps", "link_speed", "speed"]),
      linkObject ? pick(linkObject, ["speed_mbps", "speed", "mbps", "link_speed"]) : undefined,
      wifiObject ? pick(wifiObject, ["link_speed", "speed_mbps", "speed"]) : undefined
    );
    const dnsRaw = firstValue(
      pick(raw, ["dns", "dns_servers", "dns_server", "dns_addresses", "dns_servers_ipv4"]),
      asObject(raw.dns_client) ? pick(raw.dns_client, ["servers", "server_addresses", "addresses"]) : undefined
    );
    const auto = autotuningInfo(findAutotuning(raw));
    const admin = raw.admin;

    target.innerHTML =
      '<article class="net-status">' +
      '<div class="net-status-top">' +
      '<span class="net-eyebrow">Sua conexão agora</span>' +
      '<span class="net-status-dot is-' + esc(auto.tone) + '" aria-hidden="true"></span>' +
      "</div>" +
      '<h2 class="net-status-title">' + esc(textOrUnavailable(linkRaw)) + "</h2>" +
      '<div class="net-status-grid">' +
      field("Velocidade do link", formatSpeed(speedRaw)) +
      field("DNS (quem traduz os nomes dos sites)", textOrUnavailable(dnsRaw)) +
      field("Ajuste da janela TCP", auto.label, auto.tone) +
      "</div>" +
      '<p class="net-hint">' + esc(auto.hint) + "</p>" +
      (admin === false
        ? '<p class="net-hint is-warn">Para consertar a rede, o Carbon Pulse precisa estar aberto como administrador.</p>'
        : "") +
      "</article>";
  }

  function renderFix() {
    const block = el("net-fix-confirm");
    if (block) block.hidden = !state.confirmFix;
    updateButtons();
  }

  function renderSpeed() {
    const progress = el("net-progress");
    const track = el("net-progress-track");
    const label = el("net-progress-label");
    const resultBox = el("net-speed-result");
    const speed = state.speed;
    const visible = speed.running || speed.done || Boolean(speed.error);

    if (progress) progress.hidden = !visible;

    if (track) {
      let className = "net-progress-track";
      if (speed.running) className += " is-running";
      else if (speed.error) className += " is-error";
      else if (speed.done && speed.mbps !== null) className += " is-done";
      else if (speed.done) className += " is-empty";
      track.className = className;
    }

    if (label) {
      if (speed.running) label.textContent = "Testando a velocidade... pode levar alguns segundos.";
      else if (speed.error) label.textContent = "O teste falhou.";
      else if (speed.done && speed.mbps !== null) label.textContent = "Teste concluído.";
      else if (speed.done) label.textContent = "Teste concluído sem número de velocidade.";
      else label.textContent = "";
    }

    if (resultBox) {
      if (speed.error) {
        resultBox.innerHTML = '<p class="net-hint is-error">' + esc(speed.error) + "</p>";
      } else if (speed.done) {
        const hasNumber = speed.mbps !== null;
        resultBox.innerHTML =
          '<div class="net-speed-big">' +
          '<span class="net-speed-value">' + (hasNumber ? esc(formatNumber(speed.mbps)) : "–") + "</span>" +
          '<span class="net-speed-unit">Mbps</span>' +
          "</div>" +
          '<p class="net-speed-caption">' +
          (hasNumber
            ? "Velocidade de download medida agora."
            : "Não foi possível ler a velocidade na resposta do teste.") +
          "</p>" +
          (speed.note ? '<p class="net-hint">' + esc(speed.note) + "</p>" : "");
      } else {
        resultBox.innerHTML = "";
      }
    }
  }

  function isBusy() {
    return state.busy || state.speed.running;
  }

  function updateButtons() {
    const refresh = el("net-refresh");
    if (refresh) refresh.disabled = state.loading || isBusy();

    const fix = el("net-fix");
    if (fix) {
      fix.disabled = isBusy();
      fix.classList.toggle("is-confirming", state.confirmFix);
      const fixLabel = fix.querySelector(".net-btn-label");
      if (fixLabel) fixLabel.textContent = state.confirmFix ? "Confirmar" : "Consertar minha internet";
      const fixIcon = fix.querySelector(".net-btn-icon");
      if (fixIcon) fixIcon.textContent = state.confirmFix ? "✔️" : "🛠️";
    }

    const cancel = state.root ? state.root.querySelector('[data-action="fix-cancel"]') : null;
    if (cancel) cancel.disabled = isBusy();

    const dns = el("net-dns");
    if (dns) dns.disabled = isBusy();

    const speed = el("net-speedtest");
    if (speed) {
      speed.disabled = isBusy();
      const speedLabel = speed.querySelector(".net-btn-label");
      if (speedLabel) speedLabel.textContent = state.speed.running ? "Medindo..." : "Medir velocidade";
    }
  }

  /* ----------------------------------------------------------------- ações */

  async function refreshStatus() {
    if (state.loading) return;
    state.loading = true;
    updateButtons();
    try {
      const data = await apiGet("/api/network_status");
      state.status = asObject(data.status) || asObject(data.data) || data;
      state.statusError = null;
      renderStatus();
    } catch (error) {
      state.statusError = error.message;
      renderStatus();
      showAlert("error", "Não foi possível ver a conexão: " + error.message);
    } finally {
      state.loading = false;
      updateButtons();
    }
  }

  function handleFix() {
    if (isBusy()) return;
    if (!state.confirmFix) {
      state.confirmFix = true;
      renderFix();
      return;
    }
    runFix();
  }

  function cancelFix() {
    if (state.busy) return;
    state.confirmFix = false;
    renderFix();
  }

  async function runFix() {
    if (state.busy) return;
    state.busy = true;
    state.confirmFix = false;
    renderFix();
    showAlert("warn", "Consertando a internet... aguarde.");
    try {
      const result = await apiPost("/api/network_fix", { confirm: true });
      showAlert("ok", resultMessage(result, "Pronto! O conserto terminou."));
      await refreshStatus();
    } catch (error) {
      showAlert("error", "Não foi possível consertar: " + error.message);
    } finally {
      state.busy = false;
      updateButtons();
    }
  }

  async function runDnsFlush() {
    if (isBusy()) return;
    state.busy = true;
    updateButtons();
    try {
      const result = await apiPost("/api/network_dns_flush", {});
      showAlert("ok", resultMessage(result, "Cache de DNS limpo."));
    } catch (error) {
      showAlert("error", "Não foi possível limpar o DNS: " + error.message);
    } finally {
      state.busy = false;
      updateButtons();
    }
  }

  function extractMbps(data) {
    const sources = [data, asObject(data.result), asObject(data.speedtest), asObject(data.test)].filter(Boolean);
    for (let i = 0; i < sources.length; i += 1) {
      const source = sources[i];
      const direct = pick(source, [
        "mbps", "download_mbps", "speed_mbps", "mbps_download", "download_speed_mbps", "speed",
      ]);
      if (direct !== undefined) {
        const number = typeof direct === "number" ? direct : parseFloat(String(direct).replace(",", "."));
        if (isFinite(number)) return number;
      }
      const download = asObject(pick(source, ["download", "down"]));
      if (download) {
        const nested = pick(download, ["mbps", "speed_mbps", "mbps_avg"]);
        const number = typeof nested === "number" ? nested : parseFloat(String(nested).replace(",", "."));
        if (isFinite(number)) return number;
      }
      const bytes = Number(pick(source, ["bytes", "downloaded_bytes", "bytes_downloaded", "total_bytes"]));
      const seconds = Number(pick(source, ["seconds", "elapsed", "duration", "elapsed_seconds", "time", "seconds_total"]));
      if (isFinite(bytes) && bytes > 0 && isFinite(seconds) && seconds > 0) {
        return (bytes * 8) / seconds / 1000000;
      }
    }
    return null;
  }

  function extractPing(data) {
    const sources = [data, asObject(data.result), asObject(data.speedtest)].filter(Boolean);
    for (let i = 0; i < sources.length; i += 1) {
      const ping = pick(sources[i], ["ping_ms", "latency_ms", "ping"]);
      if (ping !== undefined) {
        const number = typeof ping === "number" ? ping : parseFloat(String(ping).replace(",", "."));
        if (isFinite(number)) return number;
      }
    }
    return null;
  }

  async function runSpeedtest() {
    if (isBusy()) return;
    state.speed = { running: true, done: false, mbps: null, error: null, note: null };
    renderSpeed();
    updateButtons();
    try {
      const result = await apiPost("/api/network_speedtest", { bytes: SPEEDTEST_BYTES });
      const mbps = extractMbps(result);
      const ping = extractPing(result);
      const message = pick(result, ["message", "mensagem"]);
      const note = [
        message !== undefined ? textOrUnavailable(message) : null,
        ping !== null ? "Ping: " + formatNumber(ping) + " ms." : null,
      ].filter(Boolean).join(" ");
      state.speed = { running: false, done: true, mbps: mbps, error: null, note: note || null };
    } catch (error) {
      state.speed = { running: false, done: false, mbps: null, error: error.message, note: null };
      showAlert("error", "O teste de velocidade falhou: " + error.message);
    } finally {
      renderSpeed();
      updateButtons();
    }
  }

  /* --------------------------------------------------------------- eventos */

  function handleClick(event) {
    const target = event.target.closest("[data-action]");
    if (!target || !state.root || !state.root.contains(target)) return;
    const action = target.getAttribute("data-action");
    if (action === "refresh") refreshStatus();
    else if (action === "fix") handleFix();
    else if (action === "fix-cancel") cancelFix();
    else if (action === "dns") runDnsFlush();
    else if (action === "speedtest") runSpeedtest();
    else if (action === "dismiss-alert") hideAlert();
  }

  /* ----------------------------------------------------------------- ciclo */

  function mount(root) {
    if (!root) throw new Error("CarbonPages.network.mount: elemento inválido.");
    injectStyles();
    state.root = root;
    state.status = null;
    state.statusError = null;
    state.confirmFix = false;
    state.speed = { running: false, done: false, mbps: null, error: null, note: null };
    root.innerHTML = pageTemplate();
    root.onclick = handleClick;
    renderStatus();
    renderFix();
    renderSpeed();
    refreshStatus();
  }

  function unmount() {
    if (state.root) {
      state.root.onclick = null;
      state.root.innerHTML = "";
    }
    state.root = null;
    state.status = null;
    state.statusError = null;
    state.confirmFix = false;
    state.speed = { running: false, done: false, mbps: null, error: null, note: null };
  }

  const page = {
    id: "network",
    titulo: "Rede e Internet",
    icone: "🌐",
    mount: mount,
    render: mount,
    unmount: unmount,
    destroy: unmount,
  };

  window.CarbonPages = window.CarbonPages || {};
  window.CarbonPages.network = page;

  if (window.CP && typeof window.CP.registerPage === "function") {
    window.CP.registerPage({
      id: "network",
      titulo: "Rede e Internet",
      icone: "🌐",
      render: mount,
      destroy: unmount,
    });
  }
})();
