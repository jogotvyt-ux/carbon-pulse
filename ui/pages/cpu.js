/* Carbon Pulse - Processador
 *
 * Página auto-contida. Integração pelo shell:
 *   CP.registerPage({ id: "cpu", titulo: "Processador", icone: "🧠", render })
 *
 * API local usada (somente 127.0.0.1):
 *   GET  /api/cpu_info       -> nome, núcleos, frequência, uso e temperatura
 *   GET  /api/cpu_turbo      -> estado atual do turbo do processador
 *   POST /api/cpu_turbo_set  -> {"enabled": true|false} (pode exigir administrador)
 *
 * Nada é inventado: campo ausente vira "Não disponível".
 */
(function () {
  "use strict";

  const STYLE_ID = "cp-cpu-style";
  const UNAVAILABLE = "Não disponível";

  const API = {
    info: "/api/cpu_info",
    turbo: "/api/cpu_turbo",
    turboSet: "/api/cpu_turbo_set"
  };

  const numberFormat = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 1 });

  /* ---------------------------------------------------------------- utilidades */

  function isMissing(value) {
    if (value === null || value === undefined || value === "") return true;
    if (typeof value === "number" && !Number.isFinite(value)) return true;
    return typeof value === "object" || typeof value === "function";
  }

  function pick(source, keys) {
    if (!source || typeof source !== "object") return null;
    for (const key of keys) {
      const value = source[key];
      if (!isMissing(value)) return { key: key, value: value };
    }
    return null;
  }

  function parseBoolean(value) {
    if (typeof value === "boolean") return value;
    if (typeof value === "number") return value !== 0;
    if (typeof value === "string") {
      const text = value.trim().toLowerCase();
      if (["on", "true", "1", "ligado", "enabled", "active", "ativo", "ativa", "habilitado", "sim", "yes"].indexOf(text) !== -1) return true;
      if (["off", "false", "0", "desligado", "disabled", "inactive", "inativo", "inativa", "desabilitado", "não", "nao", "no"].indexOf(text) !== -1) return false;
    }
    return null;
  }

  function textOf(field) {
    return field ? String(field.value) : UNAVAILABLE;
  }

  function asNumber(value) {
    const num = Number(value);
    return Number.isFinite(num) ? num : null;
  }

  function formatCores(field) {
    if (!field) return UNAVAILABLE;
    const num = asNumber(field.value);
    if (num === null) return textOf(field);
    return numberFormat.format(num) + (num === 1 ? " núcleo" : " núcleos");
  }

  function formatClock(field) {
    if (!field) return UNAVAILABLE;
    const num = asNumber(field.value);
    if (num === null) return textOf(field);
    const key = String(field.key).toLowerCase();
    if (key.indexOf("ghz") !== -1) return numberFormat.format(num) + " GHz";
    if (key.indexOf("mhz") !== -1 || num >= 100) {
      return num >= 1000 ? numberFormat.format(num / 1000) + " GHz" : numberFormat.format(num) + " MHz";
    }
    return numberFormat.format(num) + " GHz";
  }

  function formatPercent(field) {
    if (!field) return UNAVAILABLE;
    const num = asNumber(field.value);
    if (num === null) return textOf(field);
    return numberFormat.format(Math.round(num * 10) / 10) + "%";
  }

  function formatTemperature(field) {
    if (!field) return UNAVAILABLE;
    const num = asNumber(field.value);
    if (num === null) return textOf(field);
    return numberFormat.format(num) + " °C";
  }

  function firstObject(value) {
    if (Array.isArray(value)) return value[0] || null;
    return value && typeof value === "object" ? value : null;
  }

  function infoFrom(data) {
    let source = data;
    if (data && typeof data === "object") {
      source =
        firstObject(data.cpu) ||
        firstObject(data.info) ||
        firstObject(data.processador) ||
        firstObject(data.cpus) ||
        firstObject(data.dados) ||
        data;
    }
    source = firstObject(source) || {};
    return {
      name: pick(source, ["nome", "name", "modelo", "model", "processor", "processador", "brand", "descricao", "description", "cpu_name", "processor_name", "nome_cpu", "cpu"]),
      cores: pick(source, ["nucleos", "cores", "core_count", "cores_fisicos", "nucleos_fisicos", "physical_cores", "num_cores", "nucleos_logicos", "threads", "logical_processors"]),
      clock: pick(source, ["frequencia_mhz", "frequency_mhz", "clock_mhz", "mhz", "frequencia_ghz", "clock_ghz", "ghz", "frequencia", "frequency", "clock", "max_clock_mhz", "current_clock_mhz", "speed_mhz", "velocidade_mhz"]),
      load: pick(source, ["uso_pct", "uso", "usage_pct", "usage", "carga_pct", "carga", "load_pct", "load", "cpu_usage", "uso_cpu", "cpu_percent", "percent"]),
      temp: pick(source, ["temperatura_c", "temperatura", "temperature_c", "temperature", "temp_c", "temp", "cpu_temp", "temperatura_celsius"])
    };
  }

  function turboFrom(data) {
    let source = data || {};
    if (source && typeof source === "object" && source.turbo && typeof source.turbo === "object") {
      source = Object.assign({}, data, source.turbo);
    }
    const enabledField = pick(source, ["enabled", "turbo_enabled", "ativo", "ligado", "turbo", "state", "status"]);
    const supportedField = pick(source, ["supported", "suportado", "disponivel", "available"]);
    const adminField = pick(source, ["admin", "is_admin", "elevated", "administrador"]);
    const messageField = pick(source, ["message", "mensagem", "detail", "detalhe"]);
    const supported = parseBoolean(supportedField ? supportedField.value : null);
    return {
      enabled: parseBoolean(enabledField ? enabledField.value : null),
      supported: supported === false ? false : null,
      admin: parseBoolean(adminField ? adminField.value : null),
      message: messageField ? String(messageField.value) : ""
    };
  }

  /* ------------------------------------------------------------------- API */

  async function apiGet(path) {
    const CP = window.CP;
    if (CP && typeof CP.api === "function") return CP.api(path);
    const response = await fetch(path, { headers: { Accept: "application/json" }, cache: "no-store" });
    const text = await response.text();
    let data = null;
    if (text) {
      try {
        data = JSON.parse(text);
      } catch (error) {
        throw new Error("Resposta inválida da API (" + response.status + ").");
      }
    }
    if (!response.ok) {
      const failure = new Error((data && data.message) || "Falha na API (" + response.status + ").");
      failure.status = response.status;
      failure.data = data;
      throw failure;
    }
    return data;
  }

  async function apiPost(path, body) {
    const CP = window.CP;
    if (CP && typeof CP.api === "function") return CP.api(path, { method: "POST", body: body || {} });
    const response = await fetch(path, {
      method: "POST",
      headers: { Accept: "application/json", "Content-Type": "application/json", "X-Carbon": "1" },
      body: JSON.stringify(body || {}),
      cache: "no-store"
    });
    const text = await response.text();
    let data = null;
    if (text) {
      try {
        data = JSON.parse(text);
      } catch (error) {
        throw new Error("Resposta inválida da API (" + response.status + ").");
      }
    }
    if (!response.ok) {
      const failure = new Error((data && data.message) || "Falha na API (" + response.status + ").");
      failure.status = response.status;
      failure.data = data;
      throw failure;
    }
    return data;
  }

  /* ------------------------------------------------------------------- estilos */

  function injectStyles() {
    if (document.getElementById(STYLE_ID)) return;
    const style = document.createElement("style");
    style.id = STYLE_ID;
    style.textContent = `
.cpu-page {
  --cpu-bg: var(--cp-bg, var(--bg, #050505));
  --cpu-surface: var(--cp-surface, var(--panel-solid, #101013));
  --cpu-surface-2: var(--cp-surface-2, var(--cp-bg-elev, var(--panel-strong, #151519)));
  --cpu-border: var(--cp-border, var(--line-strong, rgba(255, 255, 255, .12)));
  --cpu-text: var(--cp-text, var(--text, #ececef));
  --cpu-muted: var(--cp-muted, var(--cp-text-muted, var(--muted, #9d9da7)));
  --cpu-accent: var(--cp-accent-2, var(--neon, #ff2740));
  --cpu-accent-strong: var(--cp-accent, var(--blood, #b3121b));
  --cpu-accent-soft: var(--cp-accent-soft, var(--neon-soft, rgba(255, 39, 64, .16)));
  --cpu-ok: var(--cp-success, var(--ok, #39d98a));
  --cpu-warn: var(--cp-warning, var(--warn, #ffb020));
  --cpu-danger: var(--cp-danger, var(--danger, #ff4d5f));
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-height: 100%;
  padding: 18px;
  box-sizing: border-box;
  background: var(--cpu-bg);
  color: var(--cpu-text);
  font-size: 14px;
}
.cpu-page *, .cpu-page *::before, .cpu-page *::after { box-sizing: border-box; }
.cpu-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 14px; flex-wrap: wrap; }
.cpu-head-text { min-width: 0; }
.cpu-title { margin: 0; font-family: var(--font-display, inherit); font-size: 22px; letter-spacing: .3px; line-height: 1.2; }
.cpu-sub { margin: 5px 0 0; color: var(--cpu-muted); font-size: 13px; max-width: 70ch; }
.cpu-head-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.cpu-updated { color: var(--cpu-muted); font-size: 11px; }
.cpu-btn {
  appearance: none; display: inline-flex; align-items: center; gap: 7px;
  background: var(--cpu-surface-2); color: inherit; border: 1px solid var(--cpu-border);
  border-radius: 9px; padding: 8px 14px; cursor: pointer; font: inherit; font-size: 13px; font-weight: 600;
  transition: transform var(--dur, 200ms) var(--ease, ease), opacity var(--dur, 200ms) var(--ease, ease);
}
.cpu-btn:hover:not(:disabled) { border-color: var(--cpu-accent); transform: translateY(-1px); }
.cpu-btn:active:not(:disabled) { transform: scale(.98); }
.cpu-btn:disabled { opacity: .55; cursor: not-allowed; }
.cpu-btn-primary {
  color: var(--cp-accent-contrast, #fff); border-color: transparent;
  background: linear-gradient(135deg, var(--cpu-accent), var(--cpu-accent-strong));
  box-shadow: 0 6px 18px -10px rgba(0, 0, 0, .8);
}
.cpu-btn-primary:hover:not(:disabled) { border-color: transparent; }
.cpu-btn-icon { font-size: 15px; line-height: 1; }
.cpu-card {
  position: relative; display: flex; flex-direction: column; gap: 14px;
  padding: 16px; border: 1px solid var(--cpu-border); border-radius: 14px;
  background:
    radial-gradient(130% 100% at 100% 0%, var(--cpu-accent-soft), transparent 55%),
    linear-gradient(160deg, var(--cpu-surface) 0%, var(--cpu-surface-2) 100%);
  overflow: hidden;
}
.cpu-card::before {
  content: ""; position: absolute; inset: 0 0 auto 0; height: 2px; pointer-events: none;
  background: linear-gradient(90deg, var(--cpu-accent), transparent 75%); opacity: .85;
}
.cpu-card-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.cpu-card-id { display: flex; align-items: center; gap: 12px; min-width: 0; }
.cpu-card-icon {
  display: grid; place-items: center; flex: none; width: 42px; height: 42px;
  border-radius: 12px; font-size: 20px;
  background: var(--cpu-accent-soft); border: 1px solid var(--cpu-border);
}
.cpu-card-title { margin: 0; font-size: 16px; line-height: 1.3; }
.cpu-card-sub { margin: 3px 0 0; color: var(--cpu-muted); font-size: 12px; }
.cpu-status { display: flex; align-items: center; gap: 7px; margin: 0; min-height: 1.2em; color: var(--cpu-muted); font-size: 12px; }
.cpu-status:empty { display: none; }
.cpu-status.is-error { color: var(--cpu-danger); }
.cpu-status.is-warn { color: var(--cpu-warn); }
.cpu-status.is-loading::before {
  content: ""; flex: none; width: 12px; height: 12px; border-radius: 50%;
  border: 2px solid var(--cpu-border); border-top-color: var(--cpu-accent);
  animation: cpu-spin .8s linear infinite;
}
.cpu-info-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; margin: 0; }
.cpu-info {
  min-width: 0; padding: 10px 12px; border-radius: 10px;
  border: 1px solid var(--cpu-border); background: rgba(255, 255, 255, .02);
}
.cpu-info-wide { grid-column: 1 / -1; }
.cpu-info dt { margin: 0 0 4px; font-size: 10px; font-weight: 600; letter-spacing: .08em; text-transform: uppercase; color: var(--cpu-muted); }
.cpu-info dd { margin: 0; font-size: 15px; font-weight: 600; overflow-wrap: anywhere; }
.cpu-info dd.is-loading { color: var(--cpu-muted); font-weight: 500; font-style: italic; animation: cpu-pulse 1.4s ease-in-out infinite; }
.cpu-info dd.is-missing { color: var(--cpu-muted); font-weight: 400; font-style: italic; }
.cpu-meter { height: 6px; margin-top: 8px; border-radius: 999px; background: rgba(255, 255, 255, .06); overflow: hidden; }
.cpu-meter > i {
  display: block; width: 100%; height: 100%; border-radius: inherit;
  background: linear-gradient(90deg, var(--cpu-accent-strong), var(--cpu-accent));
  transform: scaleX(0); transform-origin: left center;
  transition: transform var(--dur-slow, 320ms) var(--ease, ease);
}
.cpu-meter.is-empty > i { opacity: .35; }
.cpu-switch {
  display: flex; align-items: center; gap: 14px; width: 100%;
  padding: 14px 16px; border: 1px solid var(--cpu-border); border-radius: 12px;
  background: var(--cpu-surface-2); color: inherit; font: inherit; text-align: left; cursor: pointer;
  transition: transform var(--dur, 200ms) var(--ease, ease), opacity var(--dur, 200ms) var(--ease, ease);
}
.cpu-switch:hover:not(:disabled) { border-color: var(--cpu-accent); }
.cpu-switch:active:not(:disabled) { transform: scale(.995); }
.cpu-switch:disabled { cursor: not-allowed; opacity: .62; }
.cpu-switch:focus-visible { outline: 2px solid var(--cpu-accent); outline-offset: 2px; }
.cpu-switch-track {
  position: relative; flex: 0 0 auto; width: 64px; height: 34px; border-radius: 999px;
  background: var(--cpu-border);
  transition: transform var(--dur, 200ms) var(--ease, ease);
}
.cpu-switch:hover:not(:disabled) .cpu-switch-track { transform: scale(1.03); }
.cpu-switch-thumb {
  position: absolute; top: 4px; left: 4px; width: 26px; height: 26px; border-radius: 50%;
  background: #fff; box-shadow: 0 2px 6px rgba(0, 0, 0, .35);
  transition: transform var(--dur, 200ms) var(--ease, ease), opacity var(--dur, 200ms) var(--ease, ease);
}
.cpu-switch.is-on .cpu-switch-track { background: var(--cpu-ok); }
.cpu-switch.is-on .cpu-switch-thumb { transform: translateX(30px); }
.cpu-switch.is-unknown .cpu-switch-track {
  background: repeating-linear-gradient(45deg, var(--cpu-border), var(--cpu-border) 6px, var(--cpu-surface) 6px, var(--cpu-surface) 12px);
}
.cpu-switch.is-busy .cpu-switch-thumb { animation: cpu-pulse 1s ease-in-out infinite; }
.cpu-switch-text { display: flex; flex-direction: column; gap: 5px; min-width: 0; }
.cpu-switch-label { font-size: 15px; font-weight: 700; }
.cpu-switch-state {
  display: inline-flex; align-items: center; gap: 6px; align-self: flex-start;
  padding: 2px 9px; border: 1px solid var(--cpu-border); border-radius: 999px;
  color: var(--cpu-muted); font-size: 10.5px; font-weight: 700; letter-spacing: .06em; text-transform: uppercase;
}
.cpu-switch-state::before { content: ""; width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
.cpu-switch-state[data-state="on"] { color: var(--cpu-ok); border-color: rgba(57, 217, 138, .4); background: rgba(57, 217, 138, .1); }
.cpu-switch-state[data-state="blocked"] { color: var(--cpu-warn); border-color: rgba(255, 176, 32, .4); background: rgba(255, 176, 32, .08); }
.cpu-switch-state[data-state="busy"] { color: var(--cpu-warn); animation: cpu-pulse 1s ease-in-out infinite; }
.cpu-turbo-hint { margin: 0; min-height: 1em; color: var(--cpu-warn); font-size: 12px; }
.cpu-turbo-hint:empty { display: none; }
.cpu-explain-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 8px; }
.cpu-explain-item {
  padding: 10px 12px; border: 1px solid var(--cpu-border); border-radius: 10px;
  background: rgba(255, 255, 255, .02); color: var(--cpu-muted); font-size: 12.5px; line-height: 1.45;
}
.cpu-explain-item strong { color: var(--cpu-text); }
.cpu-explain-item.is-on { border-left: 3px solid var(--cpu-ok); }
.cpu-explain-item.is-off { border-left: 3px solid var(--cpu-accent); }
.cpu-note { margin: 0; color: var(--cpu-muted); font-size: 12px; }
.cpu-alert {
  display: flex; align-items: flex-start; gap: 8px;
  padding: 10px 12px; border: 1px solid var(--cpu-border); border-left-width: 3px;
  border-radius: 9px; background: var(--cpu-surface-2); font-size: 13px;
}
.cpu-alert.is-ok { border-left-color: var(--cpu-ok); background: rgba(57, 217, 138, .08); }
.cpu-alert.is-error { border-left-color: var(--cpu-danger); background: rgba(255, 77, 95, .08); }
.cpu-alert.is-warn { border-left-color: var(--cpu-warn); background: rgba(255, 176, 32, .08); }
@keyframes cpu-spin { to { transform: rotate(360deg); } }
@keyframes cpu-pulse { 0%, 100% { opacity: .45; } 50% { opacity: 1; } }
body.motion-off .cpu-status.is-loading::before,
body.motion-off .cpu-info dd.is-loading,
body.motion-off .cpu-switch.is-busy .cpu-switch-thumb,
body.motion-off .cpu-switch-state[data-state="busy"] { animation: none; }
@media (prefers-reduced-motion: reduce) {
  .cpu-status.is-loading::before,
  .cpu-info dd.is-loading,
  .cpu-switch.is-busy .cpu-switch-thumb,
  .cpu-switch-state[data-state="busy"] { animation: none; }
  .cpu-btn, .cpu-meter > i, .cpu-switch, .cpu-switch-track, .cpu-switch-thumb { transition: none; }
}
@media (max-width: 640px) {
  .cpu-page { padding: 12px; }
  .cpu-switch { align-items: flex-start; }
  .cpu-switch-label { font-size: 14px; }
}
`;
    document.head.appendChild(style);
  }

  /* ------------------------------------------------------------------- página */

  function render(host) {
    if (!host) throw new Error("CarbonPages.cpu.mount: elemento inválido.");
    injectStyles();

    host.innerHTML = `
<section class="cpu-page" aria-labelledby="cpu-title">
  <header class="cpu-head">
    <div class="cpu-head-text">
      <h1 class="cpu-title" id="cpu-title">Processador</h1>
      <p class="cpu-sub">Informações do processador e controle do turbo.</p>
    </div>
    <div class="cpu-head-actions">
      <span class="cpu-updated" data-role="updated" hidden></span>
      <button type="button" class="cpu-btn cpu-btn-primary" data-action="refresh">
        <span class="cpu-btn-icon" aria-hidden="true">↻</span>
        <span>Atualizar</span>
      </button>
    </div>
  </header>

  <article class="cpu-card" aria-labelledby="cpu-info-title">
    <header class="cpu-card-head">
      <div class="cpu-card-id">
        <span class="cpu-card-icon" aria-hidden="true">🧠</span>
        <div>
          <h2 class="cpu-card-title" id="cpu-info-title">Informações do processador</h2>
          <p class="cpu-card-sub">Lidas do Windows pelo servidor local.</p>
        </div>
      </div>
    </header>
    <p class="cpu-status" data-role="info-status" role="status" aria-live="polite"></p>
    <dl class="cpu-info-grid">
      <div class="cpu-info cpu-info-wide">
        <dt>Nome</dt>
        <dd data-field="name">Carregando…</dd>
      </div>
      <div class="cpu-info">
        <dt>Núcleos</dt>
        <dd data-field="cores">Carregando…</dd>
      </div>
      <div class="cpu-info">
        <dt>Frequência</dt>
        <dd data-field="clock">Carregando…</dd>
      </div>
      <div class="cpu-info">
        <dt>Uso</dt>
        <dd data-field="load">Carregando…</dd>
        <div class="cpu-meter" data-role="load-meter" role="progressbar" aria-label="Uso do processador" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0">
          <i data-role="load-fill"></i>
        </div>
      </div>
      <div class="cpu-info">
        <dt>Temperatura</dt>
        <dd data-field="temp">Carregando…</dd>
      </div>
    </dl>
  </article>

  <article class="cpu-card" aria-labelledby="cpu-turbo-title">
    <header class="cpu-card-head">
      <div class="cpu-card-id">
        <span class="cpu-card-icon" aria-hidden="true">⚡</span>
        <div>
          <h2 class="cpu-card-title" id="cpu-turbo-title">Turbo do processador</h2>
          <p class="cpu-card-sub">Acelera quando o PC precisa. O Carbon Pulse pergunta antes de mudar.</p>
        </div>
      </div>
    </header>
    <button type="button" class="cpu-switch" data-action="toggle-turbo" role="switch" aria-checked="false" disabled>
      <span class="cpu-switch-track" aria-hidden="true"><span class="cpu-switch-thumb"></span></span>
      <span class="cpu-switch-text">
        <span class="cpu-switch-label" data-role="turbo-label">Turbo do processador</span>
        <span class="cpu-switch-state" data-role="turbo-state" data-state="unknown">Verificando…</span>
      </span>
    </button>
    <p class="cpu-turbo-hint" data-role="turbo-hint"></p>
    <div class="cpu-explain-grid">
      <div class="cpu-explain-item is-on"><strong>Turbo ligado:</strong> o processador pode acelerar quando precisa. Fica mais rápido, mas esquenta mais e gasta mais energia.</div>
      <div class="cpu-explain-item is-off"><strong>Turbo desligado:</strong> o processador fica mais frio e gasta menos energia, mas pode ficar um pouco mais lento.</div>
    </div>
    <p class="cpu-note">O Carbon Pulse pergunta antes de mudar. Se o Windows pedir permissão de administrador, abra o Carbon Pulse como administrador.</p>
    <div class="cpu-alert" data-role="turbo-alert" role="status" aria-live="polite" hidden></div>
  </article>
</section>`;

    const state = { busy: false, turbo: null };

    const refs = {
      infoStatus: host.querySelector('[data-role="info-status"]'),
      turboLabel: host.querySelector('[data-role="turbo-label"]'),
      turboState: host.querySelector('[data-role="turbo-state"]'),
      turboHint: host.querySelector('[data-role="turbo-hint"]'),
      turboAlert: host.querySelector('[data-role="turbo-alert"]'),
      switchButton: host.querySelector('[data-action="toggle-turbo"]'),
      refresh: host.querySelector('[data-action="refresh"]'),
      loadMeter: host.querySelector('[data-role="load-meter"]'),
      loadFill: host.querySelector('[data-role="load-fill"]'),
      updated: host.querySelector('[data-role="updated"]')
    };

    function setField(name, value) {
      const node = host.querySelector('[data-field="' + name + '"]');
      if (!node) return;
      node.textContent = value;
      node.classList.toggle("is-loading", value === "Carregando…");
      node.classList.toggle("is-missing", value === UNAVAILABLE);
    }

    function setLoad(percent) {
      if (!refs.loadMeter || !refs.loadFill) return;
      const known = typeof percent === "number" && Number.isFinite(percent);
      const safe = known ? Math.min(100, Math.max(0, percent)) : 0;
      refs.loadFill.style.transform = "scaleX(" + safe / 100 + ")";
      refs.loadMeter.classList.toggle("is-empty", !known);
      refs.loadMeter.setAttribute("aria-valuenow", String(Math.round(safe)));
      refs.loadMeter.setAttribute("aria-valuetext", known ? numberFormat.format(Math.round(safe * 10) / 10) + "%" : UNAVAILABLE);
    }

    function setInfoStatus(message, tone) {
      if (!refs.infoStatus) return;
      refs.infoStatus.textContent = message || "";
      refs.infoStatus.className = "cpu-status" + (tone ? " is-" + tone : "");
    }

    function showTurboAlert(kind, message) {
      if (!refs.turboAlert) return;
      refs.turboAlert.hidden = false;
      refs.turboAlert.className = "cpu-alert is-" + kind;
      refs.turboAlert.textContent = message;
    }

    function hideTurboAlert() {
      if (!refs.turboAlert) return;
      refs.turboAlert.hidden = true;
      refs.turboAlert.textContent = "";
    }

    function renderTurbo() {
      const turbo = state.turbo || {};
      const known = typeof turbo.enabled === "boolean";
      const blocked = turbo.supported === false;
      if (refs.switchButton) {
        refs.switchButton.disabled = state.busy || !known || blocked;
        refs.switchButton.classList.toggle("is-on", known && turbo.enabled === true);
        refs.switchButton.classList.toggle("is-unknown", !known);
        refs.switchButton.classList.toggle("is-busy", state.busy);
        refs.switchButton.setAttribute("aria-checked", known && turbo.enabled ? "true" : "false");
        refs.switchButton.setAttribute("aria-busy", state.busy ? "true" : "false");
      }
      if (refs.turboLabel) refs.turboLabel.textContent = "Turbo do processador";
      if (refs.turboState) {
        const chip = state.busy
          ? { text: "Aplicando…", state: "busy" }
          : blocked
            ? { text: "Indisponível", state: "blocked" }
            : known
              ? { text: turbo.enabled ? "Ligado" : "Desligado", state: turbo.enabled ? "on" : "off" }
              : { text: UNAVAILABLE, state: "unknown" };
        refs.turboState.textContent = chip.text;
        refs.turboState.dataset.state = chip.state;
      }
      if (refs.turboHint) {
        let hint = "";
        if (blocked) hint = turbo.message || "Este processador não permite mudar o turbo por este caminho.";
        else if (turbo.message) hint = turbo.message;
        else if (turbo.admin === false) hint = "Se o Windows pedir permissão de administrador, abra o Carbon Pulse como administrador.";
        refs.turboHint.textContent = hint;
      }
      if (refs.refresh) refs.refresh.disabled = state.busy;
    }

    async function loadInfo() {
      setInfoStatus("Lendo informações do processador…", "loading");
      setLoad(null);
      ["name", "cores", "clock", "load", "temp"].forEach(function (name) {
        setField(name, "Carregando…");
      });
      try {
        const data = await apiGet(API.info);
        if (data && data.ok === false) throw new Error(data.message || "A API não devolveu os dados do processador.");
        const info = infoFrom(data);
        setField("name", textOf(info.name));
        setField("cores", formatCores(info.cores));
        setField("clock", formatClock(info.clock));
        setField("load", formatPercent(info.load));
        setField("temp", formatTemperature(info.temp));
        setLoad(info.load ? asNumber(info.load.value) : null);
        setInfoStatus("");
        if (refs.updated) {
          refs.updated.hidden = false;
          refs.updated.textContent = "Atualizado às " + new Date().toLocaleTimeString("pt-BR");
        }
      } catch (error) {
        ["name", "cores", "clock", "load", "temp"].forEach(function (name) {
          setField(name, UNAVAILABLE);
        });
        setLoad(null);
        if (refs.updated) refs.updated.hidden = true;
        setInfoStatus("Não foi possível ler o processador: " + (error.message || "erro desconhecido."), "error");
      }
    }

    async function loadTurbo(options) {
      const quiet = Boolean(options && options.quiet);
      try {
        const data = await apiGet(API.turbo);
        if (data && data.ok === false) throw new Error(data.message || "A API não devolveu o estado do turbo.");
        state.turbo = turboFrom(data);
      } catch (error) {
        if (!quiet) {
          state.turbo = { enabled: null, supported: null, admin: null, message: "" };
          showTurboAlert("error", "Não foi possível ler o turbo: " + (error.message || "erro desconhecido."));
        }
      }
      renderTurbo();
    }

    async function toggleTurbo() {
      if (state.busy) return;
      const turbo = state.turbo;
      if (!turbo || typeof turbo.enabled !== "boolean" || turbo.supported === false) return;
      const desired = !turbo.enabled;
      const question = desired
        ? "Ligar o turbo do processador?\n\nCom o turbo ligado, o processador pode acelerar quando precisa. Ele fica mais rápido, mas esquenta mais e gasta mais energia.\n\nContinuar?"
        : "Desligar o turbo do processador?\n\nSem turbo, o processador fica mais frio e gasta menos energia, mas pode ficar um pouco mais lento.\n\nContinuar?";
      if (!window.confirm(question)) return;

      state.busy = true;
      renderTurbo();
      hideTurboAlert();
      showTurboAlert("warn", desired ? "Ligando o turbo do processador…" : "Desligando o turbo do processador…");
      try {
        const result = await apiPost(API.turboSet, { enabled: desired });
        if (result && result.ok === false) {
          const failure = new Error(result.message || "Não foi possível mudar o turbo.");
          failure.data = result;
          throw failure;
        }
        const appliedField = pick(result, ["enabled", "turbo_enabled", "ativo", "ligado"]);
        const applied = parseBoolean(appliedField ? appliedField.value : null);
        state.turbo = Object.assign({}, state.turbo, { enabled: applied === null ? desired : applied });
        const message = result && result.message
          ? String(result.message)
          : (state.turbo.enabled ? "Turbo do processador ligado." : "Turbo do processador desligado.");
        showTurboAlert("ok", message);
        await loadTurbo({ quiet: true });
      } catch (error) {
        const data = (error && error.data) || {};
        const needsAdmin =
          (error && error.status === 403) ||
          data.requires_admin ||
          data.admin_required ||
          data.admin === false ||
          /admin|administrador|eleva/i.test(String(error && error.message ? error.message : ""));
        showTurboAlert(
          needsAdmin ? "warn" : "error",
          needsAdmin
            ? "Não foi possível mudar o turbo: precisa de administrador. Abra o Carbon Pulse como administrador e tente de novo."
            : "Não foi possível mudar o turbo: " + (error && error.message ? error.message : "erro desconhecido.")
        );
        await loadTurbo({ quiet: true });
      } finally {
        state.busy = false;
        renderTurbo();
      }
    }

    const onClick = function (event) {
      const target = event.target.closest("[data-action]");
      if (!target || !host.contains(target)) return;
      const action = target.getAttribute("data-action");
      if (action === "refresh") {
        hideTurboAlert();
        loadInfo();
        loadTurbo();
      } else if (action === "toggle-turbo") {
        toggleTurbo();
      }
    };

    host.addEventListener("click", onClick);

    loadInfo();
    loadTurbo();

    return function cleanup() {
      host.removeEventListener("click", onClick);
    };
  }

  /* ------------------------------------------------------------------- registro */

  const page = {
    id: "cpu",
    titulo: "Processador",
    icone: "🧠",
    render: render
  };

  const CP = window.CP;
  if (CP && typeof CP.registerPage === "function") CP.registerPage(page);

  // Compatibilidade com a convenção usada por outras páginas do projeto.
  let activeCleanup = null;
  window.CarbonPages = window.CarbonPages || {};
  window.CarbonPages.cpu = {
    id: "cpu",
    title: "Processador",
    mount: function (host) {
      if (activeCleanup) activeCleanup();
      activeCleanup = render(host);
      return activeCleanup;
    },
    unmount: function () {
      if (activeCleanup) {
        activeCleanup();
        activeCleanup = null;
      }
    }
  };
})();
