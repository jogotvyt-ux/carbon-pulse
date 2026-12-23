/* Carbon Pulse - página "Placa de Vídeo" (GPU)
 *
 * Padrão do shell (A3): IIFE que registra a página com
 *   CP.registerPage({ id, titulo, tituloKey, icone, render })
 * e injeta o próprio CSS em um <style>.
 *
 * Consome as rotas locais:
 *   GET /api/gpu_info    -> informações da placa e do driver
 *   GET /api/gpu_status  -> estado atual da GPU
 *
 * Nenhum valor é inventado: campo ausente vira "Não disponível".
 * Nada é baixado ou instalado automaticamente.
 */
(function () {
  "use strict";

  const CP = window.CP;
  if (!CP || typeof CP.registerPage !== "function") {
    console.warn("Carbon Pulse: shell não carregado; página da GPU ignorada.");
    return;
  }

  const STYLE_ID = "cp-gpu-style";
  const API = { info: "/api/gpu_info", status: "/api/gpu_status" };
  const ONE_YEAR_MS = 365 * 24 * 60 * 60 * 1000;

  const STRINGS = {
    "gpu.title": "Placa de Vídeo",
    "gpu.subtitle": "Informações reais da placa de vídeo e do driver, lidas do Windows.",
    "gpu.refresh": "Atualizar dados",
    "gpu.retry": "Tentar de novo",
    "gpu.working": "Atualizando…",
    "gpu.updated": "Atualizado às {time}",
    "gpu.loading": "Carregando informações da placa de vídeo…",
    "gpu.error": "Não foi possível carregar os dados da placa de vídeo.",
    "gpu.partial": "Alguns dados não puderam ser carregados ({detail}). O que aparece veio do Windows.",
    "gpu.empty": "Nenhuma placa de vídeo foi encontrada pelo Windows.",
    "gpu.empty_hint": "Se o PC tem uma GPU, verifique se o driver está instalado.",
    "gpu.unavailable": "Não disponível",
    "gpu.card_fallback": "Placa de vídeo",
    "gpu.manufacturer_prefix": "Fabricante: {name}",
    "gpu.vram": "Memória de vídeo",
    "gpu.driver_version": "Versão do driver",
    "gpu.driver_date": "Data do driver",
    "gpu.resolution": "Resolução",
    "gpu.refresh_rate": "Taxa de atualização",
    "gpu.device_status": "Status no Gerenciador de Dispositivos",
    "gpu.usage": "Uso da GPU",
    "gpu.vram_used": "Memória em uso",
    "gpu.temperature": "Temperatura",
    "gpu.tip_title": "Quando atualizar o driver?",
    "gpu.tip.lead_problem": "Há um problema no Gerenciador de Dispositivos. Neste caso, sim: baixe o driver novo no site oficial do fabricante e reinstale.",
    "gpu.tip.lead_old": "O driver tem mais de um ano. Se você joga, usa programas pesados ou nota falhas de imagem, vale atualizar pelo site do fabricante.",
    "gpu.tip.lead_unknown": "Não foi possível ler a data do driver. Só atualize se houver problema ou se o fabricante indicar uma versão nova.",
    "gpu.tip.lead_recent": "Driver recente e placa aparentemente OK: na maioria dos casos, não precisa atualizar agora.",
    "gpu.tip_update": "Atualize pelo site oficial do fabricante se: o Gerenciador de Dispositivos mostra erro, jogos travam, a imagem falha ou falta suporte a jogos novos.",
    "gpu.tip_no_update": "Não precisa atualizar se está tudo funcionando. Atualizar sem motivo às vezes traz problemas novos.",
    "gpu.tip_source": "Baixe apenas do site oficial (NVIDIA, AMD, Intel). Evite sites de download desconhecidos.",
    "gpu.tip_windows": "O Windows Update também entrega drivers, mas a versão do fabricante costuma ser mais nova.",
    "gpu.note": "Os dados vêm do servidor local do Carbon Pulse. Nada é baixado ou instalado automaticamente."
  };

  /* ---------------------------------------------------------------- i18n */

  function t(key, vars) {
    let text;
    if (CP.i18n && typeof CP.i18n.lookup === "function") text = CP.i18n.lookup(key);
    if (text === undefined) text = STRINGS[key] !== undefined ? STRINGS[key] : key;
    if (vars) {
      for (const name of Object.keys(vars)) text = text.split("{" + name + "}").join(String(vars[name]));
    }
    return text;
  }

  function registerStrings() {
    if (CP.i18n && typeof CP.i18n.add === "function") CP.i18n.add("pt-BR", STRINGS);
  }

  function applyI18n(root) {
    if (!root || typeof root.querySelectorAll !== "function") return;
    root.querySelectorAll("[data-i18n]").forEach((node) => {
      if (node.children.length === 0) node.textContent = t(node.getAttribute("data-i18n"));
    });
  }

  /* ------------------------------------------------------------ utilidades */

  function esc(value) {
    return String(value === null || value === undefined ? "" : value).replace(
      /[&<>"']/g,
      (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char])
    );
  }

  function normalizeKey(key) {
    return String(key).toLowerCase().replace(/[^a-z0-9]/g, "");
  }

  function readField(source, names) {
    if (!source || typeof source !== "object") return undefined;
    const map = {};
    for (const key of Object.keys(source)) map[normalizeKey(key)] = source[key];
    for (const name of names) {
      const value = map[normalizeKey(name)];
      if (value !== undefined && value !== null && value !== "") return value;
    }
    return undefined;
  }

  function toNumber(value) {
    if (typeof value === "number") return Number.isFinite(value) ? value : null;
    if (typeof value === "string") {
      const text = value.trim().replace(",", ".");
      if (text === "") return null;
      const parsed = Number(text);
      return Number.isFinite(parsed) ? parsed : null;
    }
    return null;
  }

  function toText(value) {
    if (value === undefined || value === null) return null;
    const text = String(value).trim();
    return text === "" ? null : text;
  }

  function formatBytes(value) {
    const number = toNumber(value);
    if (number === null || number <= 0) return null;
    const units = ["B", "KB", "MB", "GB", "TB"];
    let size = number;
    let unit = 0;
    while (size >= 1024 && unit < units.length - 1) {
      size /= 1024;
      unit += 1;
    }
    const digits = unit >= 3 ? (size >= 100 ? 0 : 1) : 0;
    return size.toLocaleString("pt-BR", { maximumFractionDigits: digits }) + " " + units[unit];
  }

  function formatMemory(source) {
    const bytes = toNumber(
      readField(source, [
        "vram_bytes",
        "memory_bytes",
        "vram_total_bytes",
        "memory_total_bytes",
        "memory_dedicated_bytes",
        "dedicated_memory_bytes",
        "video_memory_bytes",
        "adapter_ram"
      ])
    );
    // 4294967295 é o estouro clássico do AdapterRAM (uint32) do Windows: não é memória real.
    if (bytes !== null && bytes > 0 && bytes !== 4294967295) {
      const text = formatBytes(bytes);
      if (text) return text;
    }
    const megabytes = toNumber(readField(source, ["vram_mb", "memory_mb", "vram_total_mb"]));
    if (megabytes !== null && megabytes > 0) {
      const text = formatBytes(megabytes * 1024 * 1024);
      if (text) return text;
    }
    const generic = readField(source, ["vram", "memory", "memoria", "video_memory", "dedicated_video_memory"]);
    if (generic === undefined) return null;
    const number = toNumber(generic);
    if (number === null) return toText(generic);
    if (number <= 0) return null;
    return number > 1000000 ? formatBytes(number) : formatBytes(number * 1024 * 1024);
  }

  function memoryUsedOf(source) {
    const bytes = toNumber(readField(source, ["vram_used_bytes", "memory_used_bytes", "gpu_memory_used_bytes"]));
    if (bytes !== null && bytes > 0) return formatBytes(bytes);
    const megabytes = toNumber(readField(source, ["vram_used_mb", "memory_used_mb"]));
    if (megabytes !== null && megabytes > 0) return formatBytes(megabytes * 1024 * 1024);
    return null;
  }

  function normalizeDate(value) {
    if (value === undefined || value === null) return null;
    if (typeof value === "object") return null;
    const text = String(value).trim();
    if (!text) return null;
    // Formato WMI (20240115000000.000000-000) ou compacto (20240115).
    const compact = text.match(/^(\d{4})(\d{2})(\d{2})/);
    if (compact) return compact[3] + "/" + compact[2] + "/" + compact[1];
    // ISO (2024-01-15) sem deslocamento de fuso.
    const iso = text.match(/^(\d{4})-(\d{2})-(\d{2})/);
    if (iso) return iso[3] + "/" + iso[2] + "/" + iso[1];
    const parsed = new Date(text);
    if (!Number.isNaN(parsed.getTime())) return parsed.toLocaleDateString("pt-BR");
    return text;
  }

  function dateToTimestamp(text) {
    const match = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(text || "");
    if (!match) return null;
    const timestamp = new Date(Number(match[3]), Number(match[2]) - 1, Number(match[1])).getTime();
    return Number.isFinite(timestamp) ? timestamp : null;
  }

  function resolutionOf(source) {
    const direct = readField(source, [
      "resolution",
      "current_resolution",
      "screen_resolution",
      "display_resolution",
      "resolucao"
    ]);
    if (direct !== undefined) {
      if (direct && typeof direct === "object") {
        const width = toNumber(readField(direct, ["width", "w"]));
        const height = toNumber(readField(direct, ["height", "h"]));
        if (width && height) return width + " × " + height;
      } else {
        const text = String(direct).trim();
        const match = text.replace(/\s+/g, "").match(/^(\d{3,5})[x×*](\d{3,5})$/i);
        if (match) return match[1] + " × " + match[2];
        if (text) return text;
      }
    }
    const width = toNumber(
      readField(source, ["width", "current_horizontal_resolution", "horizontal_resolution", "display_width", "screen_width"])
    );
    const height = toNumber(
      readField(source, ["height", "current_vertical_resolution", "vertical_resolution", "display_height", "screen_height"])
    );
    if (width && height) return width + " × " + height;
    return null;
  }

  function refreshRateOf(source) {
    const value = readField(source, [
      "refresh_rate",
      "current_refresh_rate",
      "display_refresh_rate",
      "refreshrate",
      "refresh_hz",
      "taxa_atualizacao",
      "hz"
    ]);
    if (value === undefined) return null;
    const number = toNumber(value);
    if (number !== null && number > 0) {
      return number.toLocaleString("pt-BR", { maximumFractionDigits: 2 }) + " Hz";
    }
    return toText(value);
  }

  const PROBLEM_CODES = {
    1: "configuração incorreta",
    3: "driver corrompido ou sem memória",
    10: "o dispositivo não pode iniciar",
    12: "recursos insuficientes",
    14: "precisa reiniciar o PC",
    18: "reinstale os drivers",
    22: "dispositivo desativado",
    28: "driver não instalado",
    31: "o Windows não conseguiu carregar o driver",
    43: "o Windows parou o dispositivo por relatar problemas"
  };

  function statusOf(source) {
    const flat = flattenEntry(source);
    const code = toNumber(
      readField(flat, ["config_manager_error_code", "error_code", "problem_code", "device_error_code", "problem"])
    );
    const textRaw = readField(flat, ["device_status", "device_manager_status", "status_gerenciador", "status"]);
    let text = null;
    if (typeof textRaw === "string") text = toText(textRaw);
    else if (typeof textRaw === "number" && textRaw === 0) text = "OK";

    if (code !== null && code !== 0) {
      return {
        tone: "bad",
        label: "Com problema",
        detail:
          "Código " + code + " no Gerenciador de Dispositivos" +
          (PROBLEM_CODES[code] ? " (" + PROBLEM_CODES[code] + ")." : "."),
        problem: true
      };
    }
    if (text !== null) {
      const okText = /^(ok|okay|working|funcionando|normal|enabled|ativo|healthy)$/i.test(text);
      return {
        tone: okText ? "ok" : "warn",
        label: text,
        detail: okText ? "Sem problemas relatados pelo Windows." : text,
        problem: !okText
      };
    }
    if (code === 0) {
      return { tone: "ok", label: "OK", detail: "Sem problemas no Gerenciador de Dispositivos.", problem: false };
    }
    return { tone: "neutral", label: t("gpu.unavailable"), detail: t("gpu.unavailable"), problem: false };
  }

  /* ------------------------------------------------- normalização da API */

  function flattenEntry(raw) {
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) return {};
    const flat = {};
    for (const key of Object.keys(raw)) {
      const value = raw[key];
      if (!value || typeof value !== "object" || Array.isArray(value)) flat[key] = value;
    }
    for (const key of Object.keys(raw)) {
      const value = raw[key];
      if (!value || typeof value !== "object" || Array.isArray(value)) continue;
      for (const inner of Object.keys(value)) {
        const combined = key + "_" + inner;
        if (flat[combined] === undefined) flat[combined] = value[inner];
        if (flat[inner] === undefined) flat[inner] = value[inner];
      }
    }
    return flat;
  }

  const NAME_KEYS = ["name", "gpu_name", "adapter_name", "device_name", "model", "description", "descricao"];
  const MAKER_KEYS = ["manufacturer", "fabricante", "vendor", "adapter_compatibility", "brand", "driver_provider"];
  const VERSION_KEYS = ["driver_version", "driverversion", "driver_ver", "version", "versao_driver"];
  const DATE_KEYS = ["driver_date", "driverdate", "driver_release_date", "release_date", "date", "data"];
  const UTIL_KEYS = ["utilization_percent", "gpu_utilization_percent", "usage_percent", "load_percent", "uso_percent"];
  const TEMP_KEYS = ["temperature_c", "temp_c", "gpu_temperature_c", "temperature"];

  function liveOf(source) {
    const flat = flattenEntry(source);
    return {
      utilization: toNumber(readField(flat, UTIL_KEYS)),
      vramUsed: memoryUsedOf(flat),
      temperature: toNumber(readField(flat, TEMP_KEYS))
    };
  }

  function normalizeAdapter(rawEntry, liveEntry) {
    const raw = flattenEntry(rawEntry);
    const live = flattenEntry(liveEntry);
    const sources = [raw, live];

    function first(read) {
      for (const source of sources) {
        const value = read(source);
        if (value !== null && value !== undefined && value !== "") return value;
      }
      return null;
    }

    let status = statusOf(raw);
    const liveStatus = statusOf(live);
    if (status.tone === "neutral" && liveStatus.tone !== "neutral") status = liveStatus;
    else if (liveStatus.tone === "bad" && status.tone !== "bad") status = liveStatus;
    else if (status.tone === "ok" && liveStatus.tone === "warn") status = liveStatus;

    const dateText = first((source) => normalizeDate(readField(source, DATE_KEYS)));

    return {
      name: first((source) => toText(readField(source, NAME_KEYS))),
      manufacturer: first((source) => toText(readField(source, MAKER_KEYS))),
      vram: first((source) => formatMemory(source)),
      version: first((source) => toText(readField(source, VERSION_KEYS))),
      dateText: dateText,
      driverTs: dateToTimestamp(dateText),
      resolution: first((source) => resolutionOf(source)),
      refresh: first((source) => refreshRateOf(source)),
      status: status,
      live: {
        utilization: first((source) => liveOf(source).utilization),
        vramUsed: first((source) => liveOf(source).vramUsed),
        temperature: first((source) => liveOf(source).temperature)
      }
    };
  }

  const LIST_KEYS = ["gpus", "adapters", "cards", "devices", "video_controllers", "videocontrollers", "items", "list", "entries", "results"];
  const NESTED_KEYS = ["data", "info", "status", "details", "hardware", "gpu", "result"];
  const ENTRY_HINTS = [
    "name", "gpu_name", "adapter_name", "manufacturer", "vendor", "driver_version", "driver_date",
    "vram_bytes", "adapter_ram", "resolution", "refresh_rate", "device_status", "device_manager_status",
    "config_manager_error_code", "utilization_percent", "vram_used_bytes", "temperature_c", "pnp_device_id"
  ];

  function looksLikeGpu(value) {
    if (!value || typeof value !== "object" || Array.isArray(value)) return false;
    const keys = Object.keys(value).map(normalizeKey);
    const hits = ENTRY_HINTS.filter((hint) => keys.includes(normalizeKey(hint)));
    return hits.length >= 2 || hits.includes("driver_version") || hits.includes("adapter_ram");
  }

  function extractEntries(payload) {
    if (!payload) return [];
    if (Array.isArray(payload)) {
      return payload.filter((item) => item && typeof item === "object" && !Array.isArray(item));
    }
    if (typeof payload !== "object") return [];
    for (const key of Object.keys(payload)) {
      if (LIST_KEYS.includes(normalizeKey(key)) && Array.isArray(payload[key])) {
        return payload[key].filter((item) => item && typeof item === "object" && !Array.isArray(item));
      }
    }
    if (looksLikeGpu(payload)) return [payload];
    for (const key of Object.keys(payload)) {
      if (NESTED_KEYS.includes(normalizeKey(key)) && payload[key] && typeof payload[key] === "object") {
        const nested = extractEntries(payload[key]);
        if (nested.length) return nested;
      }
    }
    return [];
  }

  function globalLiveOf(payload, depth) {
    if (!payload || typeof payload !== "object" || Array.isArray(payload)) return null;
    if ((depth || 0) > 3) return null;
    const live = liveOf(payload);
    if (live.utilization !== null || live.vramUsed !== null || live.temperature !== null) {
      return flattenEntry(payload);
    }
    for (const key of NESTED_KEYS) {
      const nested = payload[key];
      if (nested && typeof nested === "object" && !Array.isArray(nested)) {
        const found = globalLiveOf(nested, (depth || 0) + 1);
        if (found) return found;
      }
    }
    return null;
  }

  function namesMatch(a, b) {
    if (!a || !b) return false;
    const first = a.toLowerCase();
    const second = b.toLowerCase();
    return first === second || first.includes(second) || second.includes(first);
  }

  function entryName(entry) {
    return toText(readField(flattenEntry(entry), NAME_KEYS));
  }

  function buildAdapters(infoPayload, statusPayload) {
    const infoList = extractEntries(infoPayload);
    const statusList = extractEntries(statusPayload);
    const globalLive = globalLiveOf(statusPayload);
    if (!infoList.length && !statusList.length) return [];

    const pairs = [];
    const used = new Set();
    for (const entry of infoList) {
      const name = entryName(entry);
      let index = -1;
      if (name) {
        index = statusList.findIndex((candidate, position) => !used.has(position) && namesMatch(name, entryName(candidate)));
      }
      if (index < 0) {
        for (let position = 0; position < statusList.length; position += 1) {
          if (!used.has(position)) {
            index = position;
            break;
          }
        }
      }
      if (index >= 0) used.add(index);
      let live = index >= 0 ? statusList[index] : null;
      if (pairs.length === 0 && globalLive) live = Object.assign({}, globalLive, live || {});
      pairs.push(normalizeAdapter(entry, live));
    }
    statusList.forEach((entry, position) => {
      if (used.has(position)) return;
      const live = pairs.length === 0 && globalLive ? Object.assign({}, globalLive, entry) : entry;
      pairs.push(normalizeAdapter(null, live));
    });
    return pairs;
  }

  /* ------------------------------------------------------------ API local */

  async function fallbackFetch(path, options) {
    const response = await fetch(
      path,
      Object.assign({ headers: { Accept: "application/json" }, cache: "no-store" }, options || {})
    );
    const text = await response.text();
    let data = null;
    if (text) {
      try {
        data = JSON.parse(text);
      } catch (error) {
        throw new Error("Resposta inválida do servidor (" + response.status + ").");
      }
    }
    if (!response.ok) throw new Error((data && data.message) || "HTTP " + response.status);
    return data;
  }

  async function loadEndpoint(path, options) {
    const data =
      typeof CP.api === "function" ? await CP.api(path, options) : await fallbackFetch(path, options);
    if (data && data.ok === false) throw new Error(data.message || "Falha na API.");
    return data;
  }

  /* ---------------------------------------------------------------- CSS */

  function ensureStyles() {
    if (document.getElementById(STYLE_ID)) return;
    const style = document.createElement("style");
    style.id = STYLE_ID;
    style.textContent = `
.gpu-page {
  --gpu-bg: var(--cp-bg, var(--bg, #050505));
  --gpu-surface: var(--cp-surface, var(--panel-solid, #101013));
  --gpu-surface-2: var(--cp-surface-2, var(--cp-bg-elev, var(--panel-strong, #151519)));
  --gpu-border: var(--cp-border, var(--line-strong, rgba(255, 255, 255, .12)));
  --gpu-text: var(--cp-text, var(--text, #ececef));
  --gpu-muted: var(--cp-muted, var(--cp-text-muted, var(--muted, #9d9da7)));
  --gpu-accent: var(--cp-accent-2, var(--neon, #ff2740));
  --gpu-accent-strong: var(--cp-accent, var(--blood, #b3121b));
  --gpu-accent-soft: var(--cp-accent-soft, var(--neon-soft, rgba(255, 39, 64, .16)));
  --gpu-accent-contrast: var(--cp-accent-contrast, #fff);
  --gpu-green: var(--cp-success, var(--ok, #39d98a));
  --gpu-amber: var(--cp-warning, var(--warn, #ffb020));
  --gpu-danger: var(--cp-danger, var(--danger, #ff4d5f));
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-height: 100%;
  padding: 18px;
  box-sizing: border-box;
  background: var(--gpu-bg);
  color: var(--gpu-text);
  font-size: 14px;
}
.gpu-page *, .gpu-page *::before, .gpu-page *::after { box-sizing: border-box; }
.gpu-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 14px; flex-wrap: wrap; }
.gpu-head-text { min-width: 0; }
.gpu-title { margin: 0; font-family: var(--font-display, inherit); font-size: 22px; letter-spacing: .3px; line-height: 1.2; }
.gpu-sub { margin: 5px 0 0; max-width: 70ch; color: var(--gpu-muted); font-size: 13px; }
.gpu-head-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.gpu-updated { color: var(--gpu-muted); font-size: 11px; }
.gpu-btn {
  appearance: none; display: inline-flex; align-items: center; justify-content: center; gap: 8px;
  font: inherit; font-size: 13px; font-weight: 600; color: var(--gpu-text); background: var(--gpu-surface-2);
  border: 1px solid var(--gpu-border); border-radius: 9px;
  padding: 8px 14px; cursor: pointer;
  transition: transform var(--dur, 200ms) var(--ease, ease), opacity var(--dur, 200ms) var(--ease, ease);
}
.gpu-btn:hover:not(:disabled) { transform: translateY(-1px); border-color: var(--gpu-accent); }
.gpu-btn:active:not(:disabled) { transform: scale(.98); }
.gpu-btn:focus-visible { outline: 2px solid var(--gpu-accent); outline-offset: 2px; }
.gpu-btn:disabled { opacity: .55; cursor: progress; transform: none; }
.gpu-btn-primary {
  color: var(--gpu-accent-contrast); border-color: transparent;
  background: linear-gradient(135deg, var(--gpu-accent), var(--gpu-accent-strong));
  box-shadow: 0 6px 18px -10px rgba(0, 0, 0, .8);
}
.gpu-btn[aria-busy="true"]::before {
  content: ""; width: 13px; height: 13px; flex: none; border-radius: 50%;
  border: 2px solid currentColor; border-top-color: transparent; opacity: .8;
  animation: gpu-spin .8s linear infinite;
}
.gpu-alert {
  display: flex; align-items: flex-start; gap: 8px;
  padding: 10px 12px; border-radius: 9px; border: 1px solid var(--gpu-border);
  border-left-width: 3px; background: var(--gpu-surface-2); font-size: 13px;
}
.gpu-alert.is-error { border-left-color: var(--gpu-danger); background: rgba(255, 77, 95, .08); }
.gpu-alert.is-warn { border-left-color: var(--gpu-amber); background: rgba(255, 176, 32, .08); }
.gpu-alert.is-ok { border-left-color: var(--gpu-green); background: rgba(57, 217, 138, .08); }
.gpu-cards {
  display: grid; gap: 16px; align-items: start;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 380px), 1fr));
}
.gpu-card {
  position: relative; display: flex; flex-direction: column; gap: 14px;
  padding: 16px; border: 1px solid var(--gpu-border); border-radius: 14px;
  background:
    radial-gradient(130% 100% at 100% 0%, var(--gpu-accent-soft), transparent 55%),
    linear-gradient(160deg, var(--gpu-surface) 0%, var(--gpu-surface-2) 100%);
  overflow: hidden;
}
.gpu-card::before {
  content: ""; position: absolute; inset: 0 0 auto 0; height: 2px; pointer-events: none;
  background: linear-gradient(90deg, var(--gpu-accent), transparent 75%); opacity: .85;
}
.gpu-card[data-tone="bad"]::before { background: linear-gradient(90deg, var(--gpu-danger), transparent 75%); }
.gpu-card[data-tone="warn"]::before { background: linear-gradient(90deg, var(--gpu-amber), transparent 75%); }
.gpu-card-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
.gpu-card-id { display: flex; gap: 12px; align-items: flex-start; min-width: 0; }
.gpu-card-icon {
  display: grid; place-items: center; flex: none; width: 42px; height: 42px;
  border-radius: 12px; font-size: 21px;
  background: var(--gpu-accent-soft); border: 1px solid var(--gpu-border);
}
.gpu-card-title { min-width: 0; }
.gpu-card-title h2 { margin: 0; font-size: 16px; line-height: 1.3; overflow-wrap: anywhere; }
.gpu-card-sub { margin: 3px 0 0; color: var(--gpu-muted); font-size: 12px; overflow-wrap: anywhere; }
.gpu-badge {
  flex: none; padding: 4px 10px; border-radius: 999px; border: 1px solid transparent;
  font-size: 11px; font-weight: 700; white-space: nowrap;
}
.gpu-badge.is-ok { color: var(--gpu-green); background: rgba(57, 217, 138, .12); border-color: rgba(57, 217, 138, .35); }
.gpu-badge.is-warn { color: var(--gpu-amber); background: rgba(255, 176, 32, .12); border-color: rgba(255, 176, 32, .35); }
.gpu-badge.is-bad { color: #ff8f99; background: rgba(255, 77, 95, .14); border-color: rgba(255, 77, 95, .4); }
.gpu-badge.is-neutral { color: var(--gpu-muted); background: rgba(157, 157, 167, .1); border-color: rgba(157, 157, 167, .3); }
.gpu-fields {
  display: grid; margin: 0; gap: 10px;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
}
.gpu-field {
  min-width: 0; padding: 9px 11px; border-radius: 10px;
  border: 1px solid var(--gpu-border); background: rgba(255, 255, 255, .02);
}
.gpu-field.is-wide { grid-column: 1 / -1; }
.gpu-field dt {
  margin: 0 0 3px; font-size: 10px; font-weight: 600; letter-spacing: .08em;
  text-transform: uppercase; color: var(--gpu-muted);
}
.gpu-field dd { margin: 0; font-size: 13px; font-weight: 600; overflow-wrap: anywhere; }
.gpu-field dd.is-missing { font-weight: 400; font-style: italic; color: var(--gpu-muted); }
.gpu-mono { font-family: var(--font-mono, Consolas, monospace); font-size: 12px; }
.gpu-live { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.gpu-live-item {
  display: inline-flex; align-items: baseline; gap: 7px; padding: 6px 10px;
  border-radius: 999px; border: 1px solid var(--gpu-border);
  background: var(--gpu-surface-2); font-size: 12px;
}
.gpu-live-label { font-size: 10px; letter-spacing: .06em; text-transform: uppercase; color: var(--gpu-muted); }
.gpu-live-item strong { font-size: 13px; font-variant-numeric: tabular-nums; }
.gpu-meter { display: flex; flex: 1 1 200px; flex-direction: column; gap: 6px; min-width: min(100%, 200px); }
.gpu-meter-head { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; }
.gpu-meter-label { font-size: 10px; letter-spacing: .06em; text-transform: uppercase; color: var(--gpu-muted); }
.gpu-meter-value { font-size: 13px; font-variant-numeric: tabular-nums; }
.gpu-bar { height: 6px; border-radius: 999px; background: rgba(255, 255, 255, .06); overflow: hidden; }
.gpu-bar > i {
  display: block; width: 100%; height: 100%; border-radius: inherit;
  background: linear-gradient(90deg, var(--gpu-accent-strong), var(--gpu-accent));
  transform: scaleX(0); transform-origin: left center;
  transition: transform var(--dur-slow, 320ms) var(--ease, ease);
}
.gpu-tip {
  padding: 14px 16px; border-radius: 14px; border: 1px solid var(--gpu-border);
  border-left: 3px solid var(--gpu-accent); background: var(--gpu-surface);
}
.gpu-tip-title { margin: 0 0 6px; font-size: 14px; }
.gpu-tip-lead { margin: 0 0 9px; font-size: 13px; font-weight: 600; }
.gpu-tip-lead[data-tone="bad"] { color: #ff8f99; }
.gpu-tip-lead[data-tone="warn"] { color: var(--gpu-amber); }
.gpu-tip-lead[data-tone="ok"] { color: var(--gpu-green); }
.gpu-tip-list {
  display: flex; flex-direction: column; gap: 5px; margin: 0;
  padding-left: 18px; color: var(--gpu-muted); font-size: 12.5px;
}
.gpu-tip-list li::marker { color: var(--gpu-accent); }
.gpu-loading-card {
  display: flex; flex-direction: column; gap: 14px;
  padding: 16px; border: 1px solid var(--gpu-border); border-radius: 14px;
  background: var(--gpu-surface);
}
.gpu-loading { display: flex; align-items: center; justify-content: center; gap: 10px; padding: 8px 4px; color: var(--gpu-muted); font-size: 13px; }
.gpu-skeleton-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 10px; }
.gpu-skeleton {
  height: 52px; border-radius: 10px; border: 1px solid var(--gpu-border);
  background: rgba(255, 255, 255, .03);
  animation: gpu-pulse 1.6s ease-in-out infinite;
}
.gpu-skeleton.is-wide { grid-column: 1 / -1; }
.gpu-skeleton:nth-child(2n) { animation-delay: .2s; }
.gpu-skeleton:nth-child(3n) { animation-delay: .4s; }
.gpu-empty {
  display: flex; flex-direction: column; align-items: center; gap: 10px;
  padding: 32px 16px; text-align: center; color: var(--gpu-muted);
  border: 1px dashed var(--gpu-border); border-radius: 12px; background: var(--gpu-surface);
}
.gpu-empty p { margin: 0; }
.gpu-empty.is-error { border-color: rgba(255, 77, 95, .5); }
.gpu-empty-title { color: var(--gpu-text); font-weight: 600; }
.gpu-empty-icon { font-size: 28px; line-height: 1; }
.gpu-muted { color: var(--gpu-muted); }
.gpu-small { font-size: 11px; }
.gpu-note { margin: 0; color: var(--gpu-muted); font-size: 11px; }
.gpu-spinner {
  width: 16px; height: 16px; border-radius: 50%;
  border: 2px solid var(--gpu-border); border-top-color: var(--gpu-accent);
  animation: gpu-spin .8s linear infinite;
}
@keyframes gpu-spin { to { transform: rotate(360deg); } }
@keyframes gpu-pulse { 0%, 100% { opacity: .45; } 50% { opacity: 1; } }
body.motion-off .gpu-spinner,
body.motion-off .gpu-skeleton,
body.motion-off .gpu-btn[aria-busy="true"]::before { animation: none; }
@media (prefers-reduced-motion: reduce) {
  .gpu-spinner, .gpu-skeleton, .gpu-btn[aria-busy="true"]::before { animation: none; }
  .gpu-btn, .gpu-bar > i { transition: none; }
}
@media (max-width: 640px) {
  .gpu-page { padding: 12px; }
  .gpu-card-head { flex-direction: column; }
  .gpu-badge { align-self: flex-start; }
}
`;
    document.head.appendChild(style);
  }

  /* ------------------------------------------------------------ template */

  function pageTemplate() {
    return `
<section class="gpu-page" aria-labelledby="gpu-title">
  <header class="gpu-head">
    <div class="gpu-head-text">
      <h1 class="gpu-title" id="gpu-title" data-i18n="gpu.title">Placa de Vídeo</h1>
      <p class="gpu-sub" data-i18n="gpu.subtitle">Informações reais da placa de vídeo e do driver, lidas do Windows.</p>
    </div>
    <div class="gpu-head-actions">
      <span class="gpu-updated" data-role="updated" hidden></span>
      <button type="button" class="gpu-btn gpu-btn-primary" data-action="refresh" data-i18n="gpu.refresh">Atualizar dados</button>
    </div>
  </header>

  <div class="gpu-alert" data-role="alert" role="status" hidden></div>

  <div class="gpu-cards" data-role="cards">
    <div class="gpu-loading-card">
      <div class="gpu-loading" role="status">
        <span class="gpu-spinner" aria-hidden="true"></span>
        <span data-i18n="gpu.loading">Carregando informações da placa de vídeo…</span>
      </div>
      <div class="gpu-skeleton-grid" aria-hidden="true">
        <span class="gpu-skeleton is-wide"></span>
        <span class="gpu-skeleton"></span>
        <span class="gpu-skeleton"></span>
        <span class="gpu-skeleton"></span>
        <span class="gpu-skeleton"></span>
      </div>
    </div>
  </div>

  <section class="gpu-tip" data-role="tip" hidden>
    <h2 class="gpu-tip-title" data-i18n="gpu.tip_title">Quando atualizar o driver?</h2>
    <p class="gpu-tip-lead" data-role="tip-lead"></p>
    <ul class="gpu-tip-list">
      <li data-i18n="gpu.tip_update">Atualize pelo site oficial do fabricante se: o Gerenciador de Dispositivos mostra erro, jogos travam, a imagem falha ou falta suporte a jogos novos.</li>
      <li data-i18n="gpu.tip_no_update">Não precisa atualizar se está tudo funcionando. Atualizar sem motivo às vezes traz problemas novos.</li>
      <li data-i18n="gpu.tip_source">Baixe apenas do site oficial (NVIDIA, AMD, Intel). Evite sites de download desconhecidos.</li>
      <li data-i18n="gpu.tip_windows">O Windows Update também entrega drivers, mas a versão do fabricante costuma ser mais nova.</li>
    </ul>
  </section>

  <p class="gpu-note" data-i18n="gpu.note">Os dados vêm do servidor local do Carbon Pulse. Nada é baixado ou instalado automaticamente.</p>
</section>`;
  }

  /* ------------------------------------------------------------- cartões */

  function fieldHtml(label, value, options) {
    const opts = options || {};
    const missing = value === null || value === undefined || value === "";
    const wrapper = "gpu-field" + (opts.wide ? " is-wide" : "");
    const ddClass = [opts.mono ? "gpu-mono" : "", missing ? "is-missing" : ""].filter(Boolean).join(" ");
    return (
      '<div class="' + wrapper + '">' +
      "<dt>" + esc(label) + "</dt>" +
      "<dd" + (ddClass ? ' class="' + ddClass + '"' : "") + ">" +
      esc(missing ? t("gpu.unavailable") : value) +
      "</dd></div>"
    );
  }

  function liveHtml(live) {
    if (!live) return "";
    const items = [];
    let meter = "";
    if (live.utilization !== null) {
      const safe = Math.min(100, Math.max(0, live.utilization));
      const value = live.utilization.toLocaleString("pt-BR", { maximumFractionDigits: 1 }) + "%";
      meter =
        '<div class="gpu-meter">' +
        '<div class="gpu-meter-head">' +
        '<span class="gpu-meter-label">' + esc(t("gpu.usage")) + "</span>" +
        '<strong class="gpu-meter-value">' + esc(value) + "</strong>" +
        "</div>" +
        '<div class="gpu-bar" role="progressbar" aria-label="' + esc(t("gpu.usage")) +
        '" aria-valuemin="0" aria-valuemax="100" aria-valuenow="' + esc(Math.round(safe)) + '">' +
        '<i style="transform: scaleX(' + safe / 100 + ')"></i>' +
        "</div></div>";
    }
    if (live.vramUsed) items.push([t("gpu.vram_used"), live.vramUsed]);
    if (live.temperature !== null) {
      items.push([t("gpu.temperature"), live.temperature.toLocaleString("pt-BR", { maximumFractionDigits: 1 }) + " °C"]);
    }
    if (!meter && !items.length) return "";
    return (
      '<div class="gpu-live">' +
      meter +
      items
        .map(
          (item) =>
            '<span class="gpu-live-item"><span class="gpu-live-label">' +
            esc(item[0]) + "</span><strong>" + esc(item[1]) + "</strong></span>"
        )
        .join("") +
      "</div>"
    );
  }

  function cardHtml(adapter) {
    const status = adapter.status;
    const fields = [
      fieldHtml(t("gpu.vram"), adapter.vram),
      fieldHtml(t("gpu.driver_version"), adapter.version, { mono: true }),
      fieldHtml(t("gpu.driver_date"), adapter.dateText),
      fieldHtml(t("gpu.resolution"), adapter.resolution),
      fieldHtml(t("gpu.refresh_rate"), adapter.refresh),
      fieldHtml(t("gpu.device_status"), status.detail, { wide: true })
    ].join("");
    const manufacturer = adapter.manufacturer || t("gpu.unavailable");
    return (
      '<article class="gpu-card" data-tone="' + esc(status.tone) + '">' +
      '<header class="gpu-card-head">' +
      '<div class="gpu-card-id">' +
      '<span class="gpu-card-icon" aria-hidden="true">🎮</span>' +
      '<div class="gpu-card-title">' +
      "<h2>" + esc(adapter.name || t("gpu.card_fallback")) + "</h2>" +
      '<p class="gpu-card-sub">' + esc(t("gpu.manufacturer_prefix", { name: manufacturer })) + "</p>" +
      "</div></div>" +
      '<span class="gpu-badge is-' + esc(status.tone) + '">' + esc(status.label) + "</span>" +
      "</header>" +
      '<dl class="gpu-fields">' + fields + "</dl>" +
      liveHtml(adapter.live) +
      "</article>"
    );
  }

  /* ---------------------------------------------------------- ciclo da página */

  function render(host) {
    if (!host) return;
    ensureStyles();
    host.innerHTML = pageTemplate();
    applyI18n(host);

    const refs = {
      alert: host.querySelector('[data-role="alert"]'),
      cards: host.querySelector('[data-role="cards"]'),
      tip: host.querySelector('[data-role="tip"]'),
      tipLead: host.querySelector('[data-role="tip-lead"]'),
      updated: host.querySelector('[data-role="updated"]'),
      refresh: host.querySelector('[data-action="refresh"]')
    };

    const controller = typeof AbortController === "function" ? new AbortController() : null;
    const state = { loading: false, disposed: false };

    function setBusy(busy) {
      state.loading = busy;
      if (refs.refresh) {
        refs.refresh.disabled = busy;
        refs.refresh.setAttribute("aria-busy", String(busy));
      }
      if (busy && refs.updated) {
        refs.updated.hidden = false;
        refs.updated.textContent = t("gpu.working");
      }
    }

    function setAlert(kind, message) {
      if (!refs.alert) return;
      if (!message) {
        refs.alert.hidden = true;
        refs.alert.textContent = "";
        refs.alert.className = "gpu-alert";
        return;
      }
      refs.alert.hidden = false;
      refs.alert.className = "gpu-alert is-" + kind;
      refs.alert.textContent = message;
    }

    function renderCards(adapters) {
      if (!refs.cards) return;
      if (!adapters.length) {
        refs.cards.innerHTML =
          '<div class="gpu-empty">' +
          '<span class="gpu-empty-icon" aria-hidden="true">🎮</span>' +
          "<p>" + esc(t("gpu.empty")) + "</p>" +
          '<p class="gpu-muted gpu-small">' + esc(t("gpu.empty_hint")) + "</p>" +
          '<button type="button" class="gpu-btn" data-action="refresh">' + esc(t("gpu.retry")) + "</button>" +
          "</div>";
        return;
      }
      refs.cards.innerHTML = adapters.map(cardHtml).join("");
    }

    function renderError(detail) {
      if (!refs.cards) return;
      refs.cards.innerHTML =
        '<div class="gpu-empty is-error">' +
        '<span class="gpu-empty-icon" aria-hidden="true">⚠</span>' +
        '<p class="gpu-empty-title">' + esc(t("gpu.error")) + "</p>" +
        (detail ? '<p class="gpu-muted gpu-small">' + esc(detail) + "</p>" : "") +
        '<button type="button" class="gpu-btn" data-action="refresh">' + esc(t("gpu.retry")) + "</button>" +
        "</div>";
    }

    function renderTip(adapters) {
      if (!refs.tip || !refs.tipLead) return;
      refs.tip.hidden = false;
      const hasProblem = adapters.some((adapter) => adapter.status.problem);
      const dates = adapters.map((adapter) => adapter.driverTs).filter((value) => value !== null);
      const hasOld = dates.some((value) => Date.now() - value > ONE_YEAR_MS);
      let key = "gpu.tip.lead_recent";
      let tone = "ok";
      if (hasProblem) {
        key = "gpu.tip.lead_problem";
        tone = "bad";
      } else if (hasOld) {
        key = "gpu.tip.lead_old";
        tone = "warn";
      } else if (!dates.length) {
        key = "gpu.tip.lead_unknown";
        tone = "warn";
      }
      refs.tipLead.textContent = t(key);
      refs.tipLead.dataset.tone = tone;
    }

    async function load() {
      if (state.loading || state.disposed) return;
      setBusy(true);
      setAlert(null);
      const options = controller ? { signal: controller.signal } : undefined;
      const results = await Promise.allSettled([
        loadEndpoint(API.info, options),
        loadEndpoint(API.status, options)
      ]);
      if (state.disposed) return;

      const infoFailed = results[0].status === "rejected";
      const statusFailed = results[1].status === "rejected";
      const info = infoFailed ? null : results[0].value;
      const status = statusFailed ? null : results[1].value;
      const errors = [];
      if (infoFailed) errors.push(errorText(results[0].reason));
      if (statusFailed) errors.push(errorText(results[1].reason));

      if (infoFailed && statusFailed) {
        setAlert("error", t("gpu.error") + " " + errors.join(" • "));
        renderError(errors.join(" • "));
        if (refs.updated) refs.updated.hidden = true;
        setBusy(false);
        return;
      }
      if (errors.length) setAlert("warn", t("gpu.partial", { detail: errors.join(" • ") }));

      const adapters = buildAdapters(info, status);
      renderCards(adapters);
      renderTip(adapters);

      if (refs.updated) {
        refs.updated.hidden = false;
        refs.updated.textContent = t("gpu.updated", { time: new Date().toLocaleTimeString("pt-BR") });
      }
      setBusy(false);
    }

    function errorText(reason) {
      return reason && reason.message ? reason.message : "falha desconhecida";
    }

    function onClick(event) {
      const target = event.target;
      if (!target || typeof target.closest !== "function") return;
      const button = target.closest('[data-action="refresh"]');
      if (!button || !host.contains(button)) return;
      load();
    }

    host.addEventListener("click", onClick);
    load();

    return function cleanup() {
      state.disposed = true;
      if (controller) controller.abort();
      host.removeEventListener("click", onClick);
    };
  }

  /* --------------------------------------------------------------- registro */

  registerStrings();
  CP.registerPage({
    id: "gpu",
    titulo: "Placa de Vídeo",
    tituloKey: "gpu.title",
    icone: "🎮",
    render
  });
})();
