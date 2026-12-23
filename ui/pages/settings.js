/**
 * Carbon Pulse -- página Definições e assistente de primeira inicialização.
 * Agente 14 (dono de ui/pages/settings.js, ui/css/settings.css e src/core/first_run.py).
 *
 * Integrações reais com o restante do app:
 * - CP.registerPage({ id: "settings", ... }) quando o shell (A3) está presente;
 * - CP.setLowEnd / CP.isLowEnd / evento "cp:lowend" para o modo SUPER LOW-END;
 * - CP.setLocale / CP.setTheme e CarbonThemes.applyTheme para idioma e tema;
 * - rotas reais dos módulos de RAM (/api/ram_*), armazenamento (/api/storage_*),
 *   bateria (/api/battery) e o assistente inicial (/api/first_run/*).
 * Quando um módulo não está conectado, a interface mostra "Não disponível" --
 * nunca finge sucesso.
 *
 * Modo SUPER LOW-END: detecção de hardware modesto (<= 4 GB de RAM ou
 * <= 2 threads) + ativação manual, reduzindo animações, transparências,
 * partículas e a frequência de monitoramento.
 */
(function () {
  "use strict";

  // -------------------------------------------------------------------------
  // Constantes
  // -------------------------------------------------------------------------

  const PREF_KEY = "carbon.settings.v1";
  const MONITOR_KEY = "carbon.monitor.interval";
  const LOW_END_INTERVAL_MS = 10000;

  const API = {
    status: "/api/first_run/status",
    complete: "/api/first_run/complete",
    reset: "/api/first_run/reset",
    lowEnd: "/api/first_run/super_low_end",
    exportConfig: "/api/first_run/export",
    importConfig: "/api/first_run/import",
    // Rotas reais dos módulos já existentes no projeto.
    ramClean: "/api/ram_clean",
    ramConfig: "/api/ram_auto_config",
    ramConfigSave: "/api/ram_auto_config_save",
    storageClean: "/api/storage_clean",
    battery: "/api/battery",
    // Rotas ainda não publicadas por nenhum módulo: a interface avisa
    // "Não disponível" em vez de fingir que a ação aconteceu.
    historyClear: "/api/history/clear",
    updatesCheck: "/api/updates/check",
    backupCreate: "/api/backup/create",
  };

  // Fallback espelhando os temas de ui/js/themes.js (A13). Em tempo de execução
  // a lista real vem de CarbonThemes.THEMES, quando o módulo está carregado.
  const FALLBACK_THEMES = [
    { id: "blood-carbon", name: "Blood Carbon", tag: "Padrão", colors: ["#050505", "#b3121b", "#ff2d3f"] },
    { id: "pure-amoled", name: "Pure AMOLED", tag: "Escuro", colors: ["#000000", "#e8eaee", "#9aa0a8"] },
    { id: "midnight", name: "Midnight", tag: "Escuro", colors: ["#0a1226", "#1e90ff", "#22d3ee"] },
    { id: "cyber-red", name: "Cyber Red", tag: "Neon", colors: ["#0a0a0c", "#ff2d3f", "#ff4433"] },
    { id: "neon-blue", name: "Neon Blue", tag: "Neon", colors: ["#050b18", "#2f8dff", "#22d3ee"] },
    { id: "purple-galaxy", name: "Purple Galaxy", tag: "Neon", colors: ["#050b18", "#6d28d9", "#ff2da6"] },
    { id: "matrix", name: "Matrix", tag: "Neon", colors: ["#000000", "#22ff66", "#b6ff2e"] },
    { id: "emerald", name: "Emerald", tag: "Escuro", colors: ["#0a0a0c", "#10b981", "#2fd6a0"] },
    { id: "arctic", name: "Arctic", tag: "Claro", colors: ["#f4f7fb", "#7fdbff", "#1e90ff"] },
    { id: "titanium", name: "Titanium", tag: "Metálico", colors: ["#1c1d21", "#8e949c", "#c9ced6"] },
    { id: "cyberpunk", name: "Cyberpunk", tag: "Neon", colors: ["#0a0a0c", "#f5ff2e", "#ff2da6"] },
    { id: "gold", name: "Gold", tag: "Metálico", colors: ["#0a0a0c", "#d4af37", "#ffcf4d"] },
    { id: "christmas", name: "Christmas", tag: "Sazonal", colors: ["#050505", "#d61f2c", "#0f7a3d"] },
  ];

  // Fallback espelhando src/localization/languages.json (6 idiomas).
  const FALLBACK_LANGUAGES = [
    { id: "pt-BR", label: "Português (Brasil)" },
    { id: "en-US", label: "English" },
    { id: "es-ES", label: "Español" },
    { id: "fr-FR", label: "Français" },
    { id: "de-DE", label: "Deutsch" },
    { id: "it-IT", label: "Italiano" },
  ];

  const SECTIONS = [
    ["appearance", "Aparência"],
    ["themes", "Temas"],
    ["language", "Idiomas"],
    ["animations", "Animações"],
    ["performance", "Desempenho"],
    ["battery", "Bateria"],
    ["ram", "RAM cleaner"],
    ["auto-clean", "Limpeza automática"],
    ["notifications", "Notificações"],
    ["startup", "Inicialização"],
    ["privacy", "Privacidade"],
    ["updates", "Atualizações"],
    ["backup", "Backup"],
    ["first-run", "Configuração inicial"],
  ];

  // Usado apenas se a API não responder (o back-end é a fonte oficial).
  const DEFAULT_QUESTIONS = [
    {
      id: "main_use",
      title: "Utilização principal",
      question: "Para que você mais vai usar o Carbon Pulse?",
      explanation:
        "Pense no que você mais faz no computador. Isso só ajuda o app a sugerir ajustes que combinam com você.",
      options: [
        { id: "jogos", label: "Jogos" },
        { id: "estudos", label: "Estudos" },
        { id: "trabalho", label: "Trabalho" },
        { id: "uso_geral", label: "Uso geral" },
        { id: "maximo_desempenho", label: "Máximo desempenho" },
      ],
    },
    {
      id: "profile",
      title: "Perfil desejado",
      question: "Como o Carbon Pulse deve equilibrar desempenho e consumo?",
      explanation:
        "Equilibrado deixa o PC esperto sem exagerar. Alto desempenho deixa tudo mais rápido e gasta mais energia. Economia gasta menos energia. Personalizado é você que escolhe.",
      options: [
        { id: "equilibrado", label: "Equilibrado" },
        { id: "alto_desempenho", label: "Alto desempenho" },
        { id: "economia", label: "Economia" },
        { id: "personalizado", label: "Personalizado" },
      ],
    },
    {
      id: "animations",
      title: "Animações",
      question: "Quanto de animação você quer na interface?",
      explanation:
        "Animação são os movimentos e brilhos na tela. Completas é mais bonito e mais pesado; leves é só o essencial; desativadas é mais rápido, bom para PC fraco.",
      options: [
        { id: "completas", label: "Completas" },
        { id: "equilibradas", label: "Equilibradas" },
        { id: "leves", label: "Leves" },
        { id: "desativadas", label: "Desativadas" },
      ],
    },
  ];

  const DEFAULTS = {
    theme: "blood-carbon",
    language: "pt-BR",
    animations: "completas",
    density: "confortavel",
    glass: true,
    particles: true,
    mainUse: "uso_geral",
    profile: "equilibrado",
    monitorInterval: 2000,
    pauseHidden: true,
    superLowEnd: "auto",
    batterySaver: false,
    pauseOnBattery: true,
    lowBatteryAlert: true,
    ramCleaner: true,
    ramInterval: 30,
    autoClean: true,
    autoCleanInterval: 24,
    cleanTemp: true,
    cleanLogs: true,
    cleanCache: true,
    notifications: true,
    startMinimized: true,
    keepHistory: true,
  };

  // -------------------------------------------------------------------------
  // Estado
  // -------------------------------------------------------------------------

  let prefs = loadPrefs();
  let hardware = {
    ramGb: null,
    threads: null,
    lowEnd: false,
    reasons: [],
    ramDisplay: "Não disponível",
    threadsDisplay: "Não disponível",
    source: "cliente",
  };
  let effectiveLowEnd = false;
  let lowEndSource = "auto";
  let wizardState = null;
  let visibilityBound = false;
  let shellBound = false;
  let syncingShell = false;
  let ramConfig = null;
  let autoCleanTimer = 0;
  let lowBatteryWarned = false;
  const mountedRoots = new WeakSet();

  // -------------------------------------------------------------------------
  // Utilidades
  // -------------------------------------------------------------------------

  function loadPrefs() {
    try {
      const raw = localStorage.getItem(PREF_KEY);
      const saved = raw ? JSON.parse(raw) : {};
      return Object.assign({}, DEFAULTS, saved && typeof saved === "object" ? saved : {});
    } catch (err) {
      return Object.assign({}, DEFAULTS);
    }
  }

  function savePrefs() {
    try {
      localStorage.setItem(PREF_KEY, JSON.stringify(prefs));
    } catch (err) {
      /* armazenamento bloqueado: a sessão continua com as preferências em memória */
    }
  }

  function $(id) {
    return document.getElementById(id);
  }

  function escapeHtml(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, (char) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    }[char]));
  }

  function dateStamp() {
    return new Date().toISOString().slice(0, 10);
  }

  // Acabamento visual desta página. Fica aqui (e não em settings.css) para a
  // melhoria visual viajar junto com o dono deste arquivo. Anima apenas
  // transform/opacity e respeita body.motion-off, body.motion-reduced e
  // body.super-low-end.
  const POLISH_CSS = `
.cp-settings .cp-group + .cp-group { margin-top: 34px; }
.cp-settings .cp-group__title {
  display: flex; align-items: center; gap: 10px; margin: 0 0 14px; padding: 0 2px;
  color: var(--st-muted, #a4a4b0); font-size: 11px; font-weight: 700;
  letter-spacing: .16em; text-transform: uppercase;
}
.cp-settings .cp-group__title::before {
  content: ""; flex: none; width: 6px; height: 6px; border-radius: 50%;
  background: var(--st-red, #ff2547); box-shadow: 0 0 10px rgba(255, 37, 71, .7);
}
.cp-settings .cp-group__title::after {
  content: ""; flex: 1; height: 1px;
  background: linear-gradient(90deg, var(--st-line, rgba(255,255,255,.08)), transparent);
}
.cp-settings .cp-card:hover { border-color: rgba(255, 37, 71, .2); }

/* Temas: prévia em miniatura (janela do app) */
.cp-settings .cp-themes { gap: 14px; }
.cp-settings .cp-theme { position: relative; overflow: hidden; padding: 12px; border-radius: 14px; }
.cp-settings .cp-theme__preview {
  position: relative; display: block; height: 62px; margin-bottom: 10px;
  overflow: hidden; border-radius: 9px; background: var(--swatch-a, #050505);
  border: 1px solid rgba(255, 255, 255, .14);
}
.cp-settings .cp-theme__preview i { position: absolute; flex: none; }
.cp-settings .cp-theme__preview i:nth-child(1) {
  inset: 0; background: linear-gradient(155deg, var(--swatch-a, #050505) 50%, #000 100%);
}
.cp-settings .cp-theme__preview i:nth-child(2) {
  top: 9px; left: 9px; right: 34%; height: 8px; border-radius: 4px;
  background: var(--swatch-b, #7e0a13); opacity: .95;
}
.cp-settings .cp-theme__preview i:nth-child(3) {
  bottom: 9px; left: 9px; width: 52%; height: 6px; border-radius: 3px;
  background: var(--swatch-c, #ff2547); box-shadow: 0 0 12px var(--swatch-c, #ff2547);
}
.cp-settings .cp-theme__preview::before {
  content: ""; position: absolute; top: 25px; left: 9px; right: 9px; height: 24px;
  border-radius: 6px; background: color-mix(in srgb, var(--swatch-b, #7e0a13) 24%, transparent);
  border: 1px solid color-mix(in srgb, var(--swatch-b, #7e0a13) 46%, transparent);
}
.cp-settings .cp-theme__preview::after {
  content: ""; position: absolute; top: 32px; left: 17px; width: 34%; height: 4px;
  border-radius: 2px; background: var(--swatch-c, #ff2547); opacity: .8;
}
.cp-settings .cp-theme.is-active { background: linear-gradient(180deg, rgba(255,37,71,.12), #0c0c10 60%); }
.cp-settings .cp-theme.is-active .cp-theme__name::after { content: " ✓"; color: var(--st-red, #ff2547); }

/* Idioma */
.cp-settings .cp-language { display: flex; align-items: center; justify-content: flex-end; gap: 12px; flex: 1; min-width: 0; }
.cp-settings .cp-language__icon {
  display: grid; place-items: center; flex: none; width: 38px; height: 38px;
  border: 1px solid var(--st-line, rgba(255,255,255,.08)); border-radius: 10px;
  background: rgba(255, 255, 255, .03); font-size: 17px;
}
.cp-settings .cp-language select { flex: 1; min-width: 0; }

/* Notificações */
.cp-settings .cp-notify {
  display: flex; align-items: center; gap: 12px; margin: 6px 0 2px; padding: 12px 14px;
  border: 1px solid var(--st-line, rgba(255,255,255,.08)); border-left: 3px solid var(--st-red, #ff2547);
  border-radius: 4px 10px 10px 4px; background: linear-gradient(90deg, rgba(255,37,71,.08), transparent);
}
.cp-settings .cp-notify__icon { flex: none; font-size: 18px; }
.cp-settings .cp-notify__text { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.cp-settings .cp-notify__text strong { font-size: 13px; }
.cp-settings .cp-notify__text small { color: var(--st-muted, #a4a4b0); font-size: 12px; }

/* Modelo do computador */
.cp-settings .cp-machine {
  display: inline-flex; align-items: center; gap: 8px; max-width: 100%; padding: 6px 11px;
  border: 1px solid var(--st-line, rgba(255,255,255,.08)); border-radius: 999px;
  background: rgba(255, 255, 255, .03); color: var(--st-text, #f2f2f5); font-size: 12px;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.cp-settings .cp-machine::before { content: "💻"; flex: none; }

/* Bateria */
.cp-settings .cp-battery { gap: 16px; }
.cp-settings .cp-battery__ring {
  width: 68px; height: 68px;
  background: conic-gradient(var(--st-red, #ff2547) calc(var(--level) * 1%), rgba(255,255,255,.07) 0);
  box-shadow: inset 0 0 0 1px rgba(255,255,255,.06), 0 0 22px rgba(255,37,71,.12);
}
.cp-settings .cp-battery__ring::after {
  content: ""; position: absolute; inset: 0; border-radius: 50%;
  box-shadow: inset 0 0 16px rgba(255,37,71,.22); pointer-events: none;
}

/* Assistente de primeira execução */
.cp-wizard .cp-wizard__machine {
  display: flex; align-items: center; gap: 11px; margin: 0 0 16px; padding: 10px 12px;
  border: 1px solid var(--st-line, rgba(255,255,255,.08)); border-radius: 12px;
  background: linear-gradient(90deg, rgba(255,37,71,.1), rgba(255,255,255,.02));
  animation: cp-machine-in .32s var(--st-ease, ease);
}
.cp-wizard .cp-wizard__machine-icon {
  display: grid; place-items: center; flex: none; width: 36px; height: 36px;
  border: 1px solid var(--st-line-red, rgba(255,37,71,.38)); border-radius: 10px;
  background: rgba(255, 37, 71, .1); font-size: 17px;
}
.cp-wizard .cp-wizard__machine-text { display: flex; flex-direction: column; gap: 1px; min-width: 0; }
.cp-wizard .cp-wizard__machine-text small {
  color: var(--st-muted, #a4a4b0); font-size: 10px; font-weight: 600;
  letter-spacing: .14em; text-transform: uppercase;
}
.cp-wizard .cp-wizard__machine-text strong {
  font-size: 14.5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.cp-wizard .cp-wizard__explain {
  margin: 10px 0 0; padding: 10px 12px;
  border-left: 2px solid var(--st-line-red, rgba(255,37,71,.38)); border-radius: 0 8px 8px 0;
  background: rgba(255, 37, 71, .06); color: var(--st-muted, #a4a4b0);
  font-size: 12.5px; line-height: 1.5;
}
.cp-wizard .cp-option { position: relative; }
.cp-wizard .cp-wizard__dot.is-active { animation: cp-dot-pulse 1.8s ease-in-out infinite; }
@keyframes cp-machine-in { from { opacity: 0; transform: translateY(-5px); } to { opacity: 1; transform: none; } }
@keyframes cp-dot-pulse { 0%, 100% { opacity: .7; } 50% { opacity: 1; } }

/* Movimento: apenas transform/opacity e respeitando os modos do shell */
body.motion-reduced .cp-settings *,
body.motion-reduced .cp-wizard * {
  transition-duration: .08s !important; animation-duration: .12s !important;
}
body.motion-off .cp-settings *,
body.motion-off .cp-settings *::before,
body.motion-off .cp-settings *::after,
body.motion-off .cp-wizard *,
body.motion-off .cp-wizard *::before,
body.motion-off .cp-wizard *::after {
  animation: none !important; transition: none !important;
}
body.super-low-end .cp-settings .cp-card,
body.super-low-end .cp-settings .cp-nav,
body.super-low-end .cp-wizard .cp-wizard__card {
  backdrop-filter: none; box-shadow: none;
}
body.super-low-end .cp-settings .cp-theme:hover,
body.super-low-end .cp-wizard .cp-option:hover { transform: none; }
@media (prefers-reduced-motion: reduce) {
  .cp-wizard .cp-wizard__machine,
  .cp-wizard .cp-wizard__dot.is-active { animation: none; }
}`;

  /** Garante ui/css/settings.css mesmo que o shell ainda não a inclua. */
  function ensureStyles() {
    if (!document.querySelector('link[data-cp-settings-css]')) {
      const link = document.createElement("link");
      link.rel = "stylesheet";
      link.href = "css/settings.css";
      link.dataset.cpSettingsCss = "1";
      (document.head || document.documentElement).appendChild(link);
    }
    if (!document.getElementById("cp-settings-polish")) {
      const polish = document.createElement("style");
      polish.id = "cp-settings-polish";
      polish.textContent = POLISH_CSS;
      (document.head || document.documentElement).appendChild(polish);
    }
  }

  function languageLabel(id) {
    const raw = String(id || "");
    const found = FALLBACK_LANGUAGES.find(
      (lang) => lang.id === raw || lang.id.split("-")[0] === raw.split("-")[0]
    );
    return found ? found.label : raw || "Idioma";
  }

  /** Nome legível do computador a partir de /api/first_run/status (campo machine). */
  function machineLabel(machine) {
    if (!machine) return "Não disponível";
    if (typeof machine === "string") return machine.trim() || "Não disponível";
    const display = String(
      machine.display || [machine.brand, machine.model].filter(Boolean).join(" ")
    ).trim();
    return display || "Não disponível";
  }

  function themeList() {
    const module = window.CarbonThemes;
    if (module && module.THEMES) {
      return Object.keys(module.THEMES).map((id) => {
        const theme = module.THEMES[id];
        return {
          id,
          name: theme.label || id,
          tag: theme.light ? "Claro" : "Escuro",
          colors: [theme.bg, theme.accent, theme.accent2].filter(Boolean),
        };
      });
    }
    return FALLBACK_THEMES;
  }

  function languageList() {
    const i18n = window.CP && window.CP.i18n;
    if (i18n && i18n.dicts) {
      const locales = Object.keys(i18n.dicts);
      if (locales.length) return locales.map((id) => ({ id, label: languageLabel(id) }));
    }
    return FALLBACK_LANGUAGES;
  }

  /** Traduz os nós [data-i18n] do meu conteúdo com o dicionário do shell. */
  function translate(root) {
    const i18n = window.CP && window.CP.i18n;
    if (!i18n || typeof i18n.lookup !== "function") return;
    if (!root || typeof root.querySelectorAll !== "function") return;
    root.querySelectorAll("[data-i18n]").forEach((node) => {
      const value = i18n.lookup(node.getAttribute("data-i18n"));
      if (value !== undefined && node.children.length === 0) node.textContent = value;
    });
  }

  /** Adota tema/idioma já aplicados pelos módulos do shell antes da montagem. */
  function adoptEnvironment() {
    const root = document.documentElement;
    if (root.dataset.theme) prefs.theme = root.dataset.theme;
    if (root.lang) prefs.language = root.lang;
  }

  /** Mantém a página em sincronia quando o shell muda tema, idioma ou low-end. */
  function bindShellSync() {
    if (shellBound) return;
    shellBound = true;

    document.addEventListener("cp:lowend", (event) => {
      if (syncingShell) return;
      const enabled = Boolean(event.detail && event.detail.enabled);
      prefs.superLowEnd = enabled ? "on" : "off";
      savePrefs();
      applyLowEnd(enabled, "manual", false);
      syncControls(document);
    });

    const syncTheme = (event) => {
      const theme = event.detail && event.detail.theme;
      if (theme && prefs.theme !== theme) {
        prefs.theme = theme;
        savePrefs();
        syncControls(document);
      }
    };
    document.addEventListener("cp:themechange", syncTheme);
    document.addEventListener("cp:theme", syncTheme);

    document.addEventListener("cp:locale", (event) => {
      const locale = event.detail && event.detail.locale;
      if (locale && prefs.language !== locale) {
        prefs.language = locale;
        savePrefs();
        syncControls(document);
      }
    });
  }

  async function api(path, payload) {
    const isPost = payload !== undefined;
    try {
      const response = await fetch(path, {
        method: isPost ? "POST" : "GET",
        headers: isPost ? { "Content-Type": "application/json", "X-Carbon": "1" } : {},
        body: isPost ? JSON.stringify(payload) : undefined,
      });
      if (!response.ok) {
        return { ok: false, message: `Não disponível (HTTP ${response.status}).` };
      }
      const data = await response.json();
      return data && typeof data === "object" ? data : { ok: false, message: "Resposta inválida do aplicativo." };
    } catch (err) {
      return { ok: false, message: "Não disponível (aplicativo local não conectado)." };
    }
  }

  function toast(message, kind) {
    let host = $("cp-toasts");
    if (!host) {
      host = document.createElement("div");
      host.id = "cp-toasts";
      host.className = "cp-toasts";
      document.body.appendChild(host);
    }
    const item = document.createElement("div");
    item.className = `cp-toast cp-toast--${kind || "ok"}`;
    item.setAttribute("role", "status");
    item.textContent = message;
    host.appendChild(item);
    window.setTimeout(() => item.classList.add("is-leaving"), 3700);
    window.setTimeout(() => item.remove(), 4000);
  }

  function setResult(id, message, ok) {
    const target = $(id);
    if (!target) return;
    target.textContent = message;
    target.classList.toggle("is-ok", Boolean(ok));
    target.classList.toggle("is-warn", !ok);
  }

  function download(filename, content, type) {
    const blob = new Blob([content], { type: type || "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1500);
  }

  function pickFile(accept) {
    return new Promise((resolve) => {
      const input = document.createElement("input");
      input.type = "file";
      input.accept = accept;
      input.style.display = "none";
      document.body.appendChild(input);
      input.addEventListener(
        "change",
        () => {
          const file = input.files && input.files[0] ? input.files[0] : null;
          input.remove();
          resolve(file);
        },
        { once: true }
      );
      input.click();
    });
  }

  // -------------------------------------------------------------------------
  // Aplicação das preferências na interface
  // -------------------------------------------------------------------------

  function applyTheme(value) {
    if (document.documentElement.dataset.theme !== value) {
      if (window.CarbonThemes && typeof window.CarbonThemes.applyTheme === "function") {
        window.CarbonThemes.applyTheme(value);
      }
      if (window.CP && typeof window.CP.setTheme === "function") {
        window.CP.setTheme(value);
      } else if (!window.CarbonThemes) {
        document.documentElement.dataset.theme = value;
      }
    }
    document.dispatchEvent(new CustomEvent("carbon:theme", { detail: { theme: value } }));
  }

  function applyLanguage(value) {
    const current =
      window.CP && window.CP.i18n ? window.CP.i18n.locale : document.documentElement.lang;
    if (window.CP && typeof window.CP.setLocale === "function" && current !== value) {
      window.CP.setLocale(value);
    } else {
      document.documentElement.lang = value;
    }
    document.dispatchEvent(new CustomEvent("carbon:language", { detail: { language: value } }));
  }

  const MOTION_BY_ANIMATION = {
    completas: "full",
    equilibradas: "full",
    leves: "reduced",
    desativadas: "off",
  };

  function applyAnimations(value) {
    document.documentElement.dataset.animations = value;
    const mapped = MOTION_BY_ANIMATION[value] || "full";
    if (
      window.CP &&
      typeof window.CP.setMotion === "function" &&
      window.CP.state &&
      window.CP.state.motion !== mapped
    ) {
      window.CP.setMotion(mapped);
    }
  }

  function applyDensity(value) {
    document.documentElement.dataset.density = value;
  }

  function applyGlass(value) {
    document.documentElement.dataset.glass = value ? "on" : "off";
  }

  function applyParticles(value) {
    document.documentElement.dataset.particles = value ? "on" : "off";
  }

  function applyBatterySaver(value) {
    document.documentElement.dataset.batterySaver = value ? "1" : "0";
    document.dispatchEvent(new CustomEvent("carbon:battery-saver", { detail: { enabled: Boolean(value) } }));
  }

  function applyMonitorInterval() {
    if (effectiveLowEnd) return; // SUPER LOW-END mantém o intervalo econômico
    const interval = Number(prefs.monitorInterval) || 2000;
    try {
      localStorage.setItem(MONITOR_KEY, String(interval));
    } catch (err) {
      /* sem armazenamento */
    }
    document.dispatchEvent(new CustomEvent("carbon:monitor-interval", { detail: { intervalMs: interval } }));
  }

  const APPLIERS = {
    theme: applyTheme,
    language: applyLanguage,
    animations: applyAnimations,
    density: applyDensity,
    glass: applyGlass,
    particles: applyParticles,
    batterySaver: applyBatterySaver,
    monitorInterval: applyMonitorInterval,
  };

  function applyAllPrefs() {
    Object.keys(APPLIERS).forEach((key) => APPLIERS[key](prefs[key]));
    applyLowEndChoice();
  }

  // -------------------------------------------------------------------------
  // Hardware e modo SUPER LOW-END
  // -------------------------------------------------------------------------

  function detectHardwareClient() {
    const nav = window.navigator || {};
    const threads = Number.isFinite(nav.hardwareConcurrency) ? nav.hardwareConcurrency : null;
    // O navegador informa um valor aproximado (arredondado) de RAM; o servidor mede o real.
    const ramGb = Number.isFinite(nav.deviceMemory) ? nav.deviceMemory : null;
    const reasons = [];
    if (ramGb !== null && ramGb <= 4) reasons.push(`RAM aproximada de ${ramGb} GB (limite: 4 GB)`);
    if (threads !== null && threads <= 2) reasons.push(`CPU com ${threads} thread(s) (limite: 2)`);
    return {
      ramGb,
      threads,
      lowEnd: reasons.length > 0,
      reasons,
      ramDisplay: ramGb !== null ? `${ramGb} GB (aproximado)` : "Não disponível",
      threadsDisplay: threads !== null ? String(threads) : "Não disponível",
      source: "cliente",
    };
  }

  function updateHardware(info) {
    hardware = Object.assign({}, hardware, info);
    const ram = $("hw-ram");
    if (ram) ram.textContent = hardware.ramDisplay || "Não disponível";
    const threads = $("hw-threads");
    if (threads) threads.textContent = hardware.threadsDisplay || "Não disponível";
    const reasons = $("hw-reasons");
    if (reasons) {
      reasons.textContent = hardware.lowEnd
        ? `Hardware modesto detectado: ${(hardware.reasons.length ? hardware.reasons.join(" • ") : "critério de RAM/threads atendido")}.`
        : "Hardware adequado ao modo normal. Critério do SUPER LOW-END: 4 GB de RAM ou menos, ou 2 threads ou menos.";
    }
    renderDeviceStatus();
    if (prefs.superLowEnd === "auto") applyLowEndChoice();
  }

  function adoptServerHardware(info) {
    if (!info) return;
    updateHardware({
      ramGb: info.ram_gb != null ? info.ram_gb : null,
      threads: info.threads != null ? info.threads : null,
      lowEnd: Boolean(info.low_end),
      reasons: Array.isArray(info.reasons) ? info.reasons : [],
      ramDisplay:
        info.ram_display || (info.ram_gb != null ? `${info.ram_gb} GB` : "Não disponível"),
      threadsDisplay:
        info.threads_display != null ? String(info.threads_display) : info.threads != null ? String(info.threads) : "Não disponível",
      source: "servidor",
    });
  }

  function renderDeviceStatus() {
    const host = $("cp-device-status");
    const label = $("cp-device-label");
    if (!host || !label) return;
    const known = hardware.ramGb !== null || hardware.threads !== null;
    host.dataset.state = hardware.lowEnd ? "weak" : known ? "strong" : "unknown";
    label.textContent = hardware.lowEnd
      ? "Hardware modesto detectado"
      : known
        ? "Hardware adequado"
        : "Hardware não identificado";
  }

  function applyLowEnd(enabled, source, notifyShell) {
    effectiveLowEnd = Boolean(enabled);
    lowEndSource = source || "auto";
    const root = document.documentElement;
    if (effectiveLowEnd) root.setAttribute("data-low-end", "1");
    else root.removeAttribute("data-low-end");

    if (
      notifyShell !== false &&
      window.CP &&
      typeof window.CP.setLowEnd === "function" &&
      (typeof window.CP.isLowEnd !== "function" || window.CP.isLowEnd() !== effectiveLowEnd)
    ) {
      // O shell guarda o estado e aplica body.super-low-end; o evento "cp:lowend"
      // disparado por ele é ignorado aqui através de syncingShell.
      syncingShell = true;
      try {
        window.CP.setLowEnd(effectiveLowEnd);
      } finally {
        syncingShell = false;
      }
    }

    const interval = effectiveLowEnd ? LOW_END_INTERVAL_MS : Number(prefs.monitorInterval) || 2000;
    try {
      localStorage.setItem(MONITOR_KEY, String(interval));
    } catch (err) {
      /* sem armazenamento */
    }
    document.dispatchEvent(
      new CustomEvent("carbon:low-end", {
        detail: { enabled: effectiveLowEnd, source: lowEndSource, monitoringIntervalMs: interval },
      })
    );

    const hint = $("cp-low-end-hint");
    if (hint) hint.hidden = !effectiveLowEnd;
    const toggle = $("cp-lowend-toggle");
    if (toggle) {
      toggle.setAttribute("aria-checked", String(effectiveLowEnd));
      toggle.classList.toggle("is-on", effectiveLowEnd);
    }
    renderLowEndBadge();
  }

  function applyLowEndChoice() {
    const choice = prefs.superLowEnd;
    const enabled = choice === "auto" ? hardware.lowEnd : choice === "on";
    applyLowEnd(enabled, choice === "auto" ? "auto" : "manual");
  }

  function renderLowEndBadge() {
    const badge = $("cp-lowend-badge");
    if (!badge) return;
    const choice = prefs.superLowEnd;
    badge.textContent =
      choice === "auto"
        ? effectiveLowEnd
          ? "Automático • ativo"
          : "Automático • inativo"
        : choice === "on"
          ? "Manual • ativo"
          : "Manual • inativo";
  }

  async function setLowEndChoice(choice) {
    prefs.superLowEnd = choice;
    savePrefs();
    applyLowEndChoice();
    syncControls(document);

    if (choice === "auto") {
      const res = await api(API.lowEnd, {});
      if (res.ok) {
        if (res.hardware) adoptServerHardware(res.hardware);
        toast("Recomendação automática aplicada.", "ok");
      } else {
        toast(`Modo aplicado nesta janela, mas não salvo no aplicativo: ${res.message}`, "warn");
      }
    } else {
      const res = await api(API.lowEnd, { enabled: choice === "on" });
      if (res.ok) toast(res.message || "Modo SUPER LOW-END atualizado.", "ok");
      else toast(`Modo aplicado nesta janela, mas não salvo no aplicativo: ${res.message}`, "warn");
    }
  }

  async function refreshStatus(announce) {
    const data = await api(API.status);
    if (!data.ok) {
      const badge = $("cp-first-run-state");
      if (badge && badge.textContent === "Verificando…") badge.textContent = "Não disponível";
      if (announce) toast(`Não foi possível detectar o hardware: ${data.message}`, "warn");
      return data;
    }
    adoptServerHardware(data.hardware);
    const machineEl = $("cp-first-run-machine");
    if (machineEl) machineEl.textContent = machineLabel(data.machine);
    if (data.super_low_end) {
      const mode = data.super_low_end;
      // O aplicativo é a fonte oficial: se a escolha gravada lá é manual e
      // este navegador ainda está no automático, adota a escolha real.
      if (prefs.superLowEnd === "auto" && mode.source === "manual") {
        prefs.superLowEnd = mode.enabled ? "on" : "off";
        savePrefs();
        applyLowEndChoice();
        syncControls(document);
      }
    }
    updateFirstRunState(Boolean(data.first_run));
    return data;
  }

  function updateFirstRunState(pending) {
    const badge = $("cp-first-run-state");
    if (!badge) return;
    badge.textContent = pending ? "Configuração pendente" : "Configuração concluída";
    badge.classList.toggle("is-pending", Boolean(pending));
  }

  // -------------------------------------------------------------------------
  // Preferências: alteração e sincronização dos controles
  // -------------------------------------------------------------------------

  function setPref(key, value) {
    prefs[key] = value;
    savePrefs();
    if (APPLIERS[key]) APPLIERS[key](value);
    if (key === "monitorInterval") applyLowEndChoice();
    if (key === "pauseOnBattery") void refreshBattery();
    if (key === "ramCleaner" || key === "ramInterval") void saveRamConfig();
    if (key === "autoClean" || key === "autoCleanInterval") scheduleAutoClean();
    document.dispatchEvent(new CustomEvent("carbon:preference", { detail: { key, value } }));
    syncControls(document);
  }

  function syncControls(root) {
    const scope = root || document;
    scope.querySelectorAll(".cp-switch[data-pref]").forEach((button) => {
      const value = Boolean(prefs[button.dataset.pref]);
      button.setAttribute("aria-checked", String(value));
      button.classList.toggle("is-on", value);
    });
    scope.querySelectorAll("select[data-pref]").forEach((select) => {
      select.value = String(prefs[select.dataset.pref]);
    });
    scope.querySelectorAll(".cp-segment[data-pref]").forEach((group) => {
      const current = String(prefs[group.dataset.pref]);
      group.querySelectorAll("button[data-value]").forEach((button) => {
        const active = button.dataset.value === current;
        button.classList.toggle("is-active", active);
        button.setAttribute("aria-pressed", String(active));
      });
    });
    scope.querySelectorAll("[data-theme-option]").forEach((button) => {
      const active = button.dataset.themeOption === prefs.theme;
      button.classList.toggle("is-active", active);
      button.setAttribute("aria-pressed", String(active));
    });
    const lowToggle = $("cp-lowend-toggle");
    if (lowToggle) {
      lowToggle.setAttribute("aria-checked", String(effectiveLowEnd));
      lowToggle.classList.toggle("is-on", effectiveLowEnd);
    }
    renderLowEndBadge();
  }

  // -------------------------------------------------------------------------
  // Ações (botões)
  // -------------------------------------------------------------------------

  async function refreshRamConfig() {
    const res = await api(API.ramConfig);
    if (!res.ok || !res.config || typeof res.config !== "object") return;
    ramConfig = res.config;
    if (typeof ramConfig.enabled === "boolean") prefs.ramCleaner = ramConfig.enabled;
    if (ramConfig.interval_min != null) prefs.ramInterval = Number(ramConfig.interval_min) || prefs.ramInterval;
    savePrefs();
    syncControls(document);
  }

  async function saveRamConfig() {
    if (!ramConfig) {
      const load = await api(API.ramConfig);
      if (load.ok && load.config && typeof load.config === "object") ramConfig = load.config;
    }
    const merged = Object.assign({}, ramConfig || {}, {
      enabled: Boolean(prefs.ramCleaner),
      interval_min: Number(prefs.ramInterval) || 30,
    });
    const res = await api(API.ramConfigSave, { config: merged });
    if (res.ok) {
      ramConfig = res.config || merged;
      toast("Configuração da RAM salva.", "ok");
    } else {
      toast(`Não foi possível salvar a configuração da RAM: ${res.message}`, "warn");
    }
  }

  function openStartupPage() {
    if (window.CP && typeof window.CP.navigate === "function") {
      window.CP.navigate("startup");
      return;
    }
    if (window.location) {
      window.location.hash = "#/startup";
      return;
    }
    toast("Página de inicialização indisponível neste ambiente.", "warn");
  }

  function storageCategories(automatic) {
    const ids = [];
    if (prefs.cleanTemp) ids.push("temp_usuario", "temp_windows", "temporarios_instalacao");
    if (prefs.cleanCache) ids.push("caches_navegadores", "caches_apps", "miniaturas");
    // Logs e relatórios são risco médio: nunca entram na limpeza automática.
    if (!automatic && prefs.cleanLogs) ids.push("logs_antigos", "relatorios_erro");
    return ids;
  }

  function scheduleAutoClean() {
    window.clearTimeout(autoCleanTimer);
    autoCleanTimer = 0;
    if (!prefs.autoClean) return;
    const hours = Math.max(1, Number(prefs.autoCleanInterval) || 24);
    autoCleanTimer = window.setTimeout(runAutoClean, hours * 3600 * 1000);
  }

  async function runAutoClean() {
    if (prefs.autoClean && document.visibilityState === "visible") {
      const categorias = storageCategories(true);
      if (categorias.length) {
        const res = await api(API.storageClean, { categorias, confirm: true });
        if (res.ok) toast(`Limpeza automática: ${res.message}`, "ok");
      }
    }
    scheduleAutoClean();
  }

  async function cleanRam() {
    const res = await api(API.ramClean, { mode: "inteligente" });
    if (res.ok) toast(res.message || "Limpeza de RAM solicitada.", "ok");
    else toast(`Limpeza de RAM não disponível: ${res.message}`, "warn");
  }

  async function cleanStorage(preview) {
    const categorias = storageCategories(false);
    if (!categorias.length) {
      toast("Selecione ao menos uma categoria.", "warn");
      return;
    }
    if (!preview && !window.confirm("Apagar os arquivos das categorias selecionadas? Esta ação não pode ser desfeita.")) {
      return;
    }
    const res = await api(API.storageClean, { categorias, confirm: !preview });
    if (res.ok) {
      setResult("storage-result", res.message, true);
      toast(res.message, "ok");
    } else {
      setResult("storage-result", res.message || "Não disponível.", false);
      toast(`Limpeza não disponível: ${res.message}`, "warn");
    }
  }

  async function clearHistory() {
    const res = await api(API.historyClear, {});
    if (res.ok) toast(res.message || "Histórico limpo.", "ok");
    else toast(`Não foi possível limpar o histórico: ${res.message}`, "warn");
  }

  async function checkUpdates() {
    setResult("updates-result", "Verificando…", true);
    const res = await api(API.updatesCheck, {});
    if (res.ok) setResult("updates-result", res.message || "Verificação concluída.", true);
    else setResult("updates-result", "Não disponível nesta versão.", false);
  }

  async function createBackup() {
    setResult("backup-result", "Criando backup…", true);
    const res = await api(API.backupCreate, {});
    if (res.ok) setResult("backup-result", res.message || "Backup criado.", true);
    else setResult("backup-result", `Não disponível: ${res.message}`, false);
  }

  async function testNotification() {
    if (!("Notification" in window)) {
      toast("Notificações não são suportadas neste ambiente.", "warn");
      return;
    }
    let permission = Notification.permission;
    if (permission === "default") permission = await Notification.requestPermission();
    if (permission !== "granted") {
      toast("Permissão de notificação não concedida.", "warn");
      return;
    }
    try {
      new Notification("Carbon Pulse", { body: "Notificações funcionando neste computador." });
      toast("Notificação de teste enviada.", "ok");
    } catch (err) {
      toast("Este ambiente não permite exibir notificações.", "warn");
    }
  }

  function resetLocalPreferences() {
    if (!window.confirm("Apagar as preferências salvas neste dispositivo e voltar ao padrão?")) return;
    try {
      localStorage.removeItem(PREF_KEY);
      localStorage.removeItem(MONITOR_KEY);
    } catch (err) {
      /* sem armazenamento */
    }
    prefs = Object.assign({}, DEFAULTS);
    savePrefs();
    applyAllPrefs();
    syncControls(document);
    scheduleAutoClean();
    toast("Preferências locais restauradas ao padrão.", "ok");
  }

  function backupUiPreferences() {
    download(
      `carbon-pulse-preferencias-${dateStamp()}.json`,
      JSON.stringify({ version: 1, exportedAt: new Date().toISOString(), preferences: prefs }, null, 2)
    );
    toast("Backup das preferências gerado.", "ok");
  }

  async function restoreUiPreferences() {
    const file = await pickFile(".json,application/json");
    if (!file) return;
    try {
      const data = JSON.parse(await file.text());
      const saved = data.preferences && typeof data.preferences === "object" ? data.preferences : data;
      prefs = Object.assign({}, DEFAULTS, saved);
      savePrefs();
      applyAllPrefs();
      syncControls(document);
      scheduleAutoClean();
      toast("Preferências restauradas.", "ok");
    } catch (err) {
      toast("Backup inválido.", "warn");
    }
  }

  async function exportConfig() {
    const backend = await api(API.exportConfig, {});
    const bundle = {
      app: "Carbon Pulse",
      version: "0.1",
      exportedAt: new Date().toISOString(),
      preferences: prefs,
      backend: backend.ok ? backend.settings : null,
      backendNote: backend.ok ? null : backend.message,
    };
    download(`carbon-pulse-config-${dateStamp()}.json`, JSON.stringify(bundle, null, 2));
    toast(
      backend.ok
        ? "Configurações exportadas."
        : "Preferências exportadas (configuração do aplicativo indisponível).",
      backend.ok ? "ok" : "warn"
    );
  }

  async function importConfigFile() {
    const file = await pickFile(".json,application/json");
    if (!file) return;
    try {
      const data = JSON.parse(await file.text());
      if (data.preferences && typeof data.preferences === "object") {
        prefs = Object.assign({}, DEFAULTS, data.preferences);
        savePrefs();
        applyAllPrefs();
        syncControls(document);
        scheduleAutoClean();
      }
      if (data.backend) {
        const res = await api(API.importConfig, { settings: data.backend });
        toast(
          res.ok ? "Configurações importadas." : `Configuração do aplicativo não importada: ${res.message}`,
          res.ok ? "ok" : "warn"
        );
      } else {
        toast("Preferências da interface importadas.", "ok");
      }
    } catch (err) {
      toast("Arquivo de configuração inválido.", "warn");
    }
  }

  async function redoFirstRun() {
    const res = await api(API.reset, {});
    if (!res.ok) {
      toast(`Não foi possível reabrir a configuração: ${res.message}`, "warn");
      return;
    }
    updateFirstRunState(true);
    await openFirstRun(true, false);
  }

  const ACTIONS = {
    "low-end-auto": () => setLowEndChoice("auto"),
    "low-end-refresh": async () => {
      const data = await refreshStatus(true);
      if (data.ok) {
        toast(
          hardware.lowEnd
            ? "Hardware modesto detectado; SUPER LOW-END recomendado."
            : "Hardware adequado ao modo normal.",
          "ok"
        );
      }
    },
    "clean-ram": cleanRam,
    "clean-storage": () => cleanStorage(false),
    "clean-storage-preview": () => cleanStorage(true),
    "open-startup": openStartupPage,
    "clear-history": clearHistory,
    "check-updates": checkUpdates,
    "create-backup": createBackup,
    "test-notification": testNotification,
    "reset-local": resetLocalPreferences,
    "backup-ui": backupUiPreferences,
    "restore-ui": restoreUiPreferences,
    "redo-first-run": redoFirstRun,
    "export-config": exportConfig,
    "import-config": importConfigFile,
  };

  // -------------------------------------------------------------------------
  // Assistente de primeira inicialização
  // -------------------------------------------------------------------------

  async function openFirstRun(force, silent) {
    if ($("cp-wizard")) return;
    const data = await api(API.status);
    if (!data.ok) {
      if (!silent) toast(`Configuração inicial indisponível: ${data.message}`, "warn");
      return;
    }
    if (!data.first_run && !force) return;

    let questions = Array.isArray(data.questions) ? data.questions : [];
    let defaults = data.answers || {};

    if (!data.first_run && force) {
      const reopened = await api(API.reset, {});
      if (!reopened.ok) {
        if (!silent) toast(`Não foi possível reabrir a configuração: ${reopened.message}`, "warn");
        return;
      }
      questions = Array.isArray(reopened.questions) ? reopened.questions : DEFAULT_QUESTIONS;
      defaults = reopened.defaults || defaults;
      updateFirstRunState(true);
    }

    if (!questions.length) questions = DEFAULT_QUESTIONS;
    wizardState = {
      questions,
      step: 0,
      answers: Object.assign({}, defaults),
      forced: Boolean(force),
      submitting: false,
      machine: data.machine || null,
    };
    renderWizard(data.title, data.subtitle);
  }

  function maybeOpenFirstRun() {
    if (document.documentElement.dataset.firstRunAuto === "off") return;
    void openFirstRun(false, true);
  }

  function renderWizard(title, subtitle) {
    closeWizard(true);
    const overlay = document.createElement("div");
    overlay.className = "cp-wizard";
    overlay.id = "cp-wizard";
    overlay.setAttribute("role", "dialog");
    overlay.setAttribute("aria-modal", "true");
    overlay.setAttribute("aria-labelledby", "cp-wizard-title");
    overlay.innerHTML = `
      <div class="cp-wizard__card">
        <div class="cp-wizard__glow" aria-hidden="true"></div>
        ${wizardState.forced ? '<button type="button" class="cp-wizard__close" data-wizard="close" aria-label="Fechar">×</button>' : ""}
        <header class="cp-wizard__head">
          <div class="cp-wizard__machine">
            <span class="cp-wizard__machine-icon" aria-hidden="true">💻</span>
            <span class="cp-wizard__machine-text">
              <small>Seu computador</small>
              <strong>${escapeHtml(machineLabel(wizardState.machine))}</strong>
            </span>
          </div>
          <p class="cp-eyebrow">CARBON PULSE <span aria-hidden="true">•</span> PRIMEIRA CONFIGURAÇÃO</p>
          <h1 id="cp-wizard-title">${escapeHtml(title || "BEM-VINDO AO CARBON PULSE")}</h1>
          <p class="cp-lede">${escapeHtml(subtitle || "Seu Windows merece mais desempenho.")}</p>
        </header>
        <div class="cp-wizard__progress" id="cp-wizard-progress" aria-hidden="true"></div>
        <div class="cp-wizard__body" id="cp-wizard-body"></div>
        <p class="cp-wizard__error" id="cp-wizard-error" role="alert" hidden></p>
        <footer class="cp-wizard__foot">
          <button type="button" class="cp-btn cp-btn--ghost" data-wizard="back">Voltar</button>
          <span class="cp-wizard__count" id="cp-wizard-count"></span>
          <button type="button" class="cp-btn cp-btn--primary" data-wizard="next">Continuar</button>
        </footer>
      </div>`;
    document.body.appendChild(overlay);
    document.documentElement.classList.add("cp-wizard-open");
    overlay.addEventListener("click", handleWizardClick);
    overlay.addEventListener("keydown", handleWizardKey);
    updateWizard();
    const first = overlay.querySelector(".cp-option");
    if (first) first.focus();
  }

  function handleWizardClick(event) {
    if (!wizardState) return;
    const option = event.target.closest(".cp-option[data-option]");
    if (option) {
      if (wizardState.submitting) return;
      const question = wizardState.questions[wizardState.step];
      wizardState.answers[question.id] = option.dataset.option;
      updateWizard();
      const active = document.querySelector("#cp-wizard .cp-option.is-selected");
      if (active) active.focus();
      return;
    }
    const control = event.target.closest("[data-wizard]");
    if (!control || wizardState.submitting) return;
    if (control.dataset.wizard === "close") {
      closeWizard();
    } else if (control.dataset.wizard === "back" && wizardState.step > 0) {
      wizardState.step -= 1;
      updateWizard();
    } else if (control.dataset.wizard === "next") {
      if (wizardState.step < wizardState.questions.length - 1) {
        wizardState.step += 1;
        updateWizard();
      } else {
        void submitWizard();
      }
    }
  }

  function handleWizardKey(event) {
    if (event.key === "Escape" && wizardState && wizardState.forced) closeWizard();
  }

  function updateWizard() {
    const overlay = $("cp-wizard");
    if (!overlay || !wizardState) return;
    const total = wizardState.questions.length;
    const question = wizardState.questions[wizardState.step];
    const selected = wizardState.answers[question.id];

    const progress = $("cp-wizard-progress");
    if (progress) {
      progress.innerHTML = wizardState.questions
        .map(
          (item, index) =>
            `<span class="cp-wizard__dot${index < wizardState.step ? " is-done" : ""}${index === wizardState.step ? " is-active" : ""}"></span>`
        )
        .join("");
    }

    const body = $("cp-wizard-body");
    if (body) {
      body.innerHTML = `
        <h2 class="cp-wizard__question-title">${escapeHtml(question.title)}</h2>
        <p class="cp-wizard__question">${escapeHtml(question.question)}</p>
        <p class="cp-wizard__explain" id="cp-wizard-explain">${escapeHtml(
          question.explanation ||
            "Escolha a opção que mais combina com você. Você pode mudar isso depois nas Definições."
        )}</p>
        <div class="cp-wizard__options" role="radiogroup" aria-label="${escapeHtml(question.title)}" aria-describedby="cp-wizard-explain">
          ${question.options
            .map((option) => {
              const active = option.id === selected;
              return `<button type="button" class="cp-option${active ? " is-selected" : ""}" role="radio" aria-checked="${active}" data-option="${escapeHtml(option.id)}">${escapeHtml(option.label)}</button>`;
            })
            .join("")}
        </div>`;
    }

    const count = $("cp-wizard-count");
    if (count) count.textContent = `${wizardState.step + 1} de ${total}`;
    const back = overlay.querySelector('[data-wizard="back"]');
    if (back) back.disabled = wizardState.step === 0;
    const next = overlay.querySelector('[data-wizard="next"]');
    if (next) {
      next.textContent = wizardState.step === total - 1 ? "Concluir" : "Continuar";
      next.disabled = !selected || wizardState.submitting;
    }
    const error = $("cp-wizard-error");
    if (error) error.hidden = true;
  }

  function showWizardError(message) {
    const error = $("cp-wizard-error");
    if (error) {
      error.textContent = message;
      error.hidden = false;
    }
  }

  async function submitWizard() {
    if (!wizardState || wizardState.submitting) return;
    wizardState.submitting = true;
    const next = document.querySelector('#cp-wizard [data-wizard="next"]');
    if (next) {
      next.disabled = true;
      next.textContent = "Salvando…";
    }
    const res = await api(API.complete, { answers: wizardState.answers });
    if (!wizardState) return; // fechado durante a espera
    wizardState.submitting = false;

    if (!res.ok) {
      if (next) {
        next.disabled = false;
        next.textContent = "Concluir";
      }
      showWizardError(res.message || "Não foi possível salvar suas respostas.");
      return;
    }

    if (res.answers) {
      prefs.mainUse = res.answers.main_use || prefs.mainUse;
      prefs.profile = res.answers.profile || prefs.profile;
      prefs.animations = res.answers.animations || prefs.animations;
      savePrefs();
    }
    if (res.super_low_end && res.super_low_end.hardware) adoptServerHardware(res.super_low_end.hardware);
    applyAllPrefs();
    syncControls(document);
    updateFirstRunState(false);
    closeWizard();
    toast("Tudo pronto! Suas preferências foram salvas.", "ok");
  }

  function closeWizard(keepState) {
    const overlay = $("cp-wizard");
    if (overlay) overlay.remove();
    document.documentElement.classList.remove("cp-wizard-open");
    if (!keepState) wizardState = null;
  }

  // -------------------------------------------------------------------------
  // Bateria
  // -------------------------------------------------------------------------

  function markBatteryUnavailable(message) {
    const levelEl = $("battery-level");
    const stateEl = $("battery-state");
    const noteEl = $("battery-note");
    const ring = $("battery-ring");
    if (levelEl) levelEl.textContent = "--";
    if (stateEl) stateEl.textContent = "Bateria não disponível";
    if (noteEl) noteEl.textContent = message || "Este ambiente não expõe a leitura de bateria.";
    if (ring) ring.style.setProperty("--level", "0");
  }

  function paintBattery(data) {
    const levelEl = $("battery-level");
    const stateEl = $("battery-state");
    const noteEl = $("battery-note");
    const ring = $("battery-ring");
    if (!levelEl || !stateEl || !ring) return;

    const number = Number(data.percent);
    const percent = Number.isFinite(number) ? Math.max(0, Math.min(100, Math.round(number))) : null;
    if (percent !== null) {
      levelEl.textContent = `${percent}%`;
      ring.style.setProperty("--level", String(percent));
    } else {
      levelEl.textContent = "--";
      ring.style.setProperty("--level", "0");
    }

    const onBattery = data.onBattery === true;
    stateEl.textContent = data.charging ? "Carregando" : onBattery ? "Na bateria" : data.onAc ? "Na tomada" : "Bateria";
    if (noteEl) {
      noteEl.textContent = onBattery
        ? prefs.pauseOnBattery
          ? "Monitoramento pausado enquanto estiver na bateria."
          : "Monitoramento segue ativo na bateria."
        : "Conectado à energia.";
    }

    document.dispatchEvent(
      new CustomEvent("carbon:battery", {
        detail: { percent, onBattery, charging: data.charging === true },
      })
    );
    document.dispatchEvent(
      new CustomEvent("carbon:monitoring", {
        detail: { active: !(onBattery && prefs.pauseOnBattery), reason: "battery" },
      })
    );

    if (percent !== null && percent <= 20 && onBattery && prefs.lowBatteryAlert && !lowBatteryWarned) {
      lowBatteryWarned = true;
      toast(`Bateria em ${percent}%. Conecte o carregador.`, "warn");
    }
  }

  async function refreshBattery() {
    // Primeiro a leitura real do aplicativo (/api/battery); o navegador é reserva.
    const res = await api(API.battery);
    if (res.ok && res.present !== false) {
      paintBattery({
        percent: res.percent,
        charging: Boolean(res.charging),
        onAc: res.on_ac === true,
        onBattery: res.on_ac === false || res.discharging === true,
      });
      return;
    }
    if (res.ok && res.present === false) {
      markBatteryUnavailable("Nenhuma bateria detectada neste computador.");
      return;
    }

    if (!navigator.getBattery) {
      markBatteryUnavailable();
      return;
    }

    try {
      const battery = await navigator.getBattery();
      const paint = () => {
        paintBattery({
          percent: Math.round(battery.level * 100),
          charging: battery.charging,
          onAc: battery.charging,
          onBattery: !battery.charging,
        });
      };
      paint();
      battery.addEventListener("levelchange", paint);
      battery.addEventListener("chargingchange", paint);
    } catch (err) {
      markBatteryUnavailable();
    }
  }

  // -------------------------------------------------------------------------
  // Visibilidade (economia: pausa quando a janela está oculta)
  // -------------------------------------------------------------------------

  function handleVisibility() {
    const hidden = document.visibilityState === "hidden";
    document.dispatchEvent(
      new CustomEvent("carbon:monitoring", {
        detail: { active: hidden ? !prefs.pauseHidden : true, hidden },
      })
    );
  }

  // -------------------------------------------------------------------------
  // Template da página
  // -------------------------------------------------------------------------

  function switchMarkup(pref, label) {
    return `<button type="button" class="cp-switch" role="switch" aria-checked="false" aria-label="${escapeHtml(label)}" data-pref="${pref}"></button>`;
  }

  function rowMarkup(pref, title, desc, key) {
    return `
      <div class="cp-row">
        <div class="cp-row__text">
          <strong${key ? ` data-i18n="${key}.title"` : ""}>${title}</strong>
          <small${key ? ` data-i18n="${key}.desc"` : ""}>${desc}</small>
        </div>
        ${switchMarkup(pref, title)}
      </div>`;
  }

  function selectMarkup(pref, options, label, numeric) {
    return `<select data-pref="${pref}"${numeric ? ' data-type="number"' : ""} aria-label="${escapeHtml(label)}">${options
      .map(([value, text]) => `<option value="${value}">${text}</option>`)
      .join("")}</select>`;
  }

  function navMarkup() {
    return SECTIONS.map(
      ([id, label]) =>
        `<button type="button" class="cp-nav__item" data-target="${id}"><span class="cp-nav__mark" aria-hidden="true"></span>${label}</button>`
    ).join("");
  }

  function themesMarkup() {
    return themeList()
      .map(
        (theme) => `
        <button type="button" class="cp-theme" data-theme-option="${theme.id}" aria-pressed="false"
          style="--swatch-a:${theme.colors[0] || "#050505"};--swatch-b:${theme.colors[1] || "#7e0a13"};--swatch-c:${theme.colors[2] || "#ff2547"}">
          <span class="cp-theme__preview" aria-hidden="true"><i></i><i></i><i></i></span>
          <span class="cp-theme__name">${theme.name}</span>
          <span class="cp-theme__tag">${theme.tag}</span>
        </button>`
      )
      .join("");
  }

  function template() {
    return `
      <div class="cp-settings">
        <header class="cp-settings__hero">
          <div class="cp-hero__glow" aria-hidden="true">
            <span class="cp-fx-particle"></span><span class="cp-fx-particle"></span><span class="cp-fx-particle"></span>
          </div>
          <div class="cp-hero__text">
            <p class="cp-eyebrow" data-i18n="settings.eyebrow">CARBON PULSE • CENTRAL DE CONTROLE</p>
            <h1 data-i18n="settings.title">Definições</h1>
            <p class="cp-lede" data-i18n="settings.lede">Ajuste a aparência, o desempenho e a privacidade. Cada mudança é salva automaticamente neste dispositivo.</p>
          </div>
          <div class="cp-hero__status" id="cp-device-status" data-state="unknown">
            <span class="cp-dot" aria-hidden="true"></span>
            <span id="cp-device-label">Detectando hardware…</span>
          </div>
        </header>

        <div class="cp-settings__layout">
          <nav class="cp-nav" aria-label="Seções das definições">
            ${navMarkup()}
          </nav>

          <div class="cp-content">
            <section class="cp-group" aria-labelledby="cp-group-interface">
              <h2 class="cp-group__title" id="cp-group-interface">Interface</h2>
            <article class="cp-card" id="card-appearance">
              <header class="cp-card__head">
                <h2 data-i18n="settings.appearance.title">Aparência</h2>
                <p data-i18n="settings.appearance.desc">Densidade e efeitos visuais da interface.</p>
              </header>
              <div class="cp-field">
                <div class="cp-field__label"><span>Densidade</span><small>Espaçamento entre os elementos</small></div>
                <div class="cp-segment" data-pref="density" role="group" aria-label="Densidade">
                  <button type="button" data-value="compacta">Compacta</button>
                  <button type="button" data-value="confortavel">Confortável</button>
                  <button type="button" data-value="espacosa">Espaçosa</button>
                </div>
              </div>
              ${rowMarkup("glass", "Efeitos de vidro", "Transparência e desfoque dos painéis", "settings.appearance.glass")}
              ${rowMarkup("particles", "Partículas de fundo", "Brilho decorativo do cabeçalho", "settings.appearance.particles")}
              <p class="cp-hint" id="cp-low-end-hint" hidden>O modo SUPER LOW-END está reduzindo efeitos para manter a interface leve e bonita.</p>
            </article>

            <article class="cp-card" id="card-themes">
              <header class="cp-card__head">
                <h2 data-i18n="settings.themes.title">Temas</h2>
                <p data-i18n="settings.themes.desc">Blood Carbon é o tema padrão: preto AMOLED, vermelho-sangue e cinza metálico.</p>
              </header>
              <div class="cp-themes">${themesMarkup()}</div>
              <p class="cp-hint">A troca é aplicada pelo módulo de temas do aplicativo. Blood Carbon é o padrão.</p>
            </article>

            <article class="cp-card" id="card-language">
              <header class="cp-card__head">
                <h2 data-i18n="settings.language.title">Idiomas</h2>
                <p data-i18n="settings.language.desc">O idioma é aplicado quando o pacote de tradução correspondente está disponível.</p>
              </header>
              <div class="cp-field">
                <div class="cp-field__label"><span>Idioma da interface</span><small>Padrão: Português (Brasil)</small></div>
                <div class="cp-language">
                  <span class="cp-language__icon" aria-hidden="true">🌐</span>
                  ${selectMarkup("language", languageList().map((lang) => [lang.id, lang.label]), "Idioma da interface")}
                </div>
              </div>
            </article>

            <article class="cp-card" id="card-animations">
              <header class="cp-card__head">
                <h2 data-i18n="settings.animations.title">Animações</h2>
                <p data-i18n="settings.animations.desc">Do movimento completo ao modo estático, sem perder legibilidade.</p>
              </header>
              <div class="cp-field">
                <div class="cp-field__label"><span>Nível de animação</span><small>Também definido na primeira configuração</small></div>
                <div class="cp-segment" data-pref="animations" role="group" aria-label="Nível de animação">
                  <button type="button" data-value="completas">Completas</button>
                  <button type="button" data-value="equilibradas">Equilibradas</button>
                  <button type="button" data-value="leves">Leves</button>
                  <button type="button" data-value="desativadas">Desativadas</button>
                </div>
              </div>
              <div class="cp-motion-demo" aria-hidden="true"><span></span></div>
            </article>
            </section>

            <section class="cp-group" aria-labelledby="cp-group-performance">
              <h2 class="cp-group__title" id="cp-group-performance">Desempenho e energia</h2>
            <article class="cp-card" id="card-performance">
              <header class="cp-card__head">
                <h2 data-i18n="settings.performance.title">Desempenho</h2>
                <p data-i18n="settings.performance.desc">Perfil de otimização, frequência de monitoramento e modo SUPER LOW-END.</p>
              </header>
              <div class="cp-field">
                <div class="cp-field__label"><span>Perfil</span><small>Aplicado pelos módulos de otimização</small></div>
                ${selectMarkup(
                  "profile",
                  [
                    ["equilibrado", "Equilibrado"],
                    ["alto_desempenho", "Alto desempenho"],
                    ["economia", "Economia"],
                    ["personalizado", "Personalizado"],
                  ],
                  "Perfil de desempenho"
                )}
              </div>
              <div class="cp-field">
                <div class="cp-field__label"><span>Monitoramento</span><small>Intervalo de leitura de hardware</small></div>
                ${selectMarkup(
                  "monitorInterval",
                  [
                    ["1000", "Rápida (1 s)"],
                    ["2000", "Normal (2 s)"],
                    ["5000", "Econômica (5 s)"],
                    ["10000", "Super econômica (10 s)"],
                  ],
                  "Intervalo de monitoramento",
                  true
                )}
              </div>
              ${rowMarkup("pauseHidden", "Pausar com a janela oculta", "Economiza CPU e bateria em segundo plano", "settings.performance.pause_hidden")}

              <div class="cp-lowend">
                <header class="cp-lowend__head">
                  <div class="cp-lowend__bolt" aria-hidden="true">⚡</div>
                  <div class="cp-lowend__text">
                    <h3>Modo SUPER LOW-END</h3>
                    <p>Menos animações, transparências, partículas e monitoramento para computadores modestos — sem fechar a porta para a beleza.</p>
                  </div>
                  <span class="cp-badge" id="cp-lowend-badge">Automático</span>
                </header>
                <dl class="cp-stats">
                  <div><dt>Memória RAM</dt><dd id="hw-ram">Não disponível</dd></div>
                  <div><dt>Threads de CPU</dt><dd id="hw-threads">Não disponível</dd></div>
                </dl>
                <p class="cp-hint" id="hw-reasons">Critério: 4 GB de RAM ou menos, ou 2 threads ou menos.</p>
                <div class="cp-row">
                  <div class="cp-row__text"><strong>Ativar SUPER LOW-END</strong><small>O interruptor manual prevalece sobre a detecção automática.</small></div>
                  <button type="button" class="cp-switch" id="cp-lowend-toggle" role="switch" aria-checked="false" aria-label="Ativar modo SUPER LOW-END"></button>
                </div>
                <div class="cp-actions">
                  <button type="button" class="cp-btn" data-action="low-end-auto">Usar recomendação automática</button>
                  <button type="button" class="cp-btn cp-btn--ghost" data-action="low-end-refresh">Detectar novamente</button>
                </div>
              </div>
            </article>

            <article class="cp-card" id="card-battery">
              <header class="cp-card__head">
                <h2 data-i18n="settings.battery.title">Bateria</h2>
                <p data-i18n="settings.battery.desc">Economia e pausas inteligentes quando o notebook sai da tomada.</p>
              </header>
              <div class="cp-battery">
                <div class="cp-battery__ring" id="battery-ring" style="--level:0"><span id="battery-level">--</span></div>
                <div class="cp-battery__text"><strong id="battery-state">Verificando bateria…</strong><small id="battery-note">Leitura real do dispositivo.</small></div>
              </div>
              ${rowMarkup("batterySaver", "Economia de bateria", "Reduz efeitos e trabalho em segundo plano", "settings.battery.saver")}
              ${rowMarkup("pauseOnBattery", "Pausar monitoramento na bateria", "Retoma automaticamente ao conectar a energia", "settings.battery.pause")}
              ${rowMarkup("lowBatteryAlert", "Avisar com bateria baixa", "Alerta abaixo de 20%", "settings.battery.alert")}
            </article>

            <article class="cp-card" id="card-ram">
              <header class="cp-card__head">
                <h2 data-i18n="settings.ram.title">RAM cleaner</h2>
                <p data-i18n="settings.ram.desc">Limpeza de memória de trabalho do Windows.</p>
              </header>
              ${rowMarkup("ramCleaner", "Limpeza de RAM ativa", "Libera memória ociosa de processos", "settings.ram.enabled")}
              <div class="cp-field">
                <div class="cp-field__label"><span>Intervalo</span><small>Tempo entre limpezas automáticas</small></div>
                ${selectMarkup(
                  "ramInterval",
                  [
                    ["15", "A cada 15 minutos"],
                    ["30", "A cada 30 minutos"],
                    ["60", "A cada 60 minutos"],
                  ],
                  "Intervalo da limpeza de RAM",
                  true
                )}
              </div>
              <div class="cp-actions"><button type="button" class="cp-btn" data-action="clean-ram">Limpar RAM agora</button></div>
            </article>

            <article class="cp-card" id="card-auto-clean">
              <header class="cp-card__head">
                <h2 data-i18n="settings.autoclean.title">Limpeza automática</h2>
                <p data-i18n="settings.autoclean.desc">Somente temporários, logs e caches. Documentos, Fotos, Vídeos e Downloads nunca são tocados.</p>
              </header>
              ${rowMarkup("autoClean", "Limpeza automática", "Roda enquanto o Carbon Pulse estiver aberto", "settings.autoclean.enabled")}
              <div class="cp-field">
                <div class="cp-field__label"><span>Frequência</span><small>Intervalo entre limpezas</small></div>
                ${selectMarkup(
                  "autoCleanInterval",
                  [
                    ["6", "A cada 6 horas"],
                    ["12", "A cada 12 horas"],
                    ["24", "A cada 24 horas"],
                    ["48", "A cada 48 horas"],
                  ],
                  "Frequência da limpeza automática",
                  true
                )}
              </div>
              ${rowMarkup("cleanTemp", "Arquivos temporários", "%TEMP%, Windows Temp e restos de instaladores", "settings.autoclean.temp")}
              ${rowMarkup("cleanLogs", "Logs antigos", "Logs e relatórios de erro (somente limpeza manual)", "settings.autoclean.logs")}
              ${rowMarkup("cleanCache", "Caches de aplicativos", "Caches recriáveis de apps e navegadores", "settings.autoclean.cache")}
              <p class="cp-hint">A rotina automática usa apenas categorias de baixo risco e pausa com a janela oculta. Logs e relatórios saem somente pela limpeza manual.</p>
              <div class="cp-actions cp-actions--wrap">
                <button type="button" class="cp-btn cp-btn--ghost" data-action="clean-storage-preview">Analisar</button>
                <button type="button" class="cp-btn" data-action="clean-storage">Limpar agora</button>
              </div>
              <p class="cp-result" id="storage-result" role="status">Nada analisado ainda.</p>
            </article>
            </section>

            <section class="cp-group" aria-labelledby="cp-group-system">
              <h2 class="cp-group__title" id="cp-group-system">Sistema e privacidade</h2>
            <article class="cp-card" id="card-notifications">
              <header class="cp-card__head">
                <h2 data-i18n="settings.notifications.title">Notificações</h2>
                <p data-i18n="settings.notifications.desc">Avisos nativos do Windows; nada é enviado para a internet.</p>
              </header>
              <div class="cp-notify">
                <span class="cp-notify__icon" aria-hidden="true">🔔</span>
                <div class="cp-notify__text">
                  <strong>Avisos discretos</strong>
                  <small>Limpeza concluída, bateria fraca e novidades aparecem no canto da tela.</small>
                </div>
              </div>
              ${rowMarkup("notifications", "Notificações do app", "Avisos de limpeza, bateria e atualizações", "settings.notifications.enabled")}
              <div class="cp-actions"><button type="button" class="cp-btn cp-btn--ghost" data-action="test-notification">Enviar notificação de teste</button></div>
            </article>

            <article class="cp-card" id="card-startup">
              <header class="cp-card__head">
                <h2 data-i18n="settings.startup.title">Inicialização</h2>
                <p data-i18n="settings.startup.desc">Programas que abrem com o Windows e preferências do app.</p>
              </header>
              <div class="cp-field">
                <div class="cp-field__label"><span>Programas de inicialização</span><small>Ative, desative e desfaça na página Inicialização.</small></div>
                <button type="button" class="cp-btn cp-btn--ghost" data-action="open-startup">Abrir inicialização</button>
              </div>
              ${rowMarkup("startMinimized", "Iniciar minimizado", "Começa discreto na bandeja", "settings.startup.minimized")}
            </article>

            <article class="cp-card" id="card-privacy">
              <header class="cp-card__head">
                <h2 data-i18n="settings.privacy.title">Privacidade</h2>
                <p data-i18n="settings.privacy.desc">Seus dados ficam no seu computador.</p>
              </header>
              <div class="cp-note">
                <strong>Local por princípio.</strong>
                <span>O Carbon Pulse não envia dados para servidores. Histórico e preferências são gravados apenas neste PC.</span>
              </div>
              ${rowMarkup("keepHistory", "Guardar histórico local", "Ações e alterações do sistema ficam registradas", "settings.privacy.history")}
              <div class="cp-actions cp-actions--wrap">
                <button type="button" class="cp-btn cp-btn--ghost" data-action="clear-history">Limpar histórico</button>
                <button type="button" class="cp-btn cp-btn--danger" data-action="reset-local">Apagar preferências locais</button>
              </div>
            </article>

            <article class="cp-card" id="card-updates">
              <header class="cp-card__head">
                <h2 data-i18n="settings.updates.title">Atualizações</h2>
                <p data-i18n="settings.updates.desc">Verificação manual; nenhum número de versão é inventado.</p>
              </header>
              <div class="cp-field">
                <div class="cp-field__label"><span>Versão atual</span><small>Instalada neste computador</small></div>
                <strong class="cp-version" id="cp-version">CARBON PULSE v0.2</strong>
              </div>
              <div class="cp-actions cp-actions--wrap">
                <button type="button" class="cp-btn" data-action="check-updates">Verificar atualizações</button>
                <span class="cp-result" id="updates-result" role="status">Ainda não verificado.</span>
              </div>
            </article>

            <article class="cp-card" id="card-backup">
              <header class="cp-card__head">
                <h2 data-i18n="settings.backup.title">Backup e restauração</h2>
                <p data-i18n="settings.backup.desc">Cópias locais dos dados e das preferências.</p>
              </header>
              <div class="cp-actions cp-actions--wrap">
                <button type="button" class="cp-btn" data-action="create-backup">Backup dos dados do app</button>
                <button type="button" class="cp-btn cp-btn--ghost" data-action="backup-ui">Backup das preferências</button>
                <button type="button" class="cp-btn cp-btn--ghost" data-action="restore-ui">Restaurar preferências</button>
              </div>
              <p class="cp-result" id="backup-result" role="status">Backups são gravados no seu computador.</p>
            </article>

            <article class="cp-card" id="card-first-run">
              <header class="cp-card__head">
                <h2 data-i18n="settings.firstrun.title">Configuração inicial</h2>
                <p data-i18n="settings.firstrun.desc">Refaça as três perguntas de boas-vindas ou mova suas configurações entre PCs.</p>
              </header>
              <div class="cp-field">
                <div class="cp-field__label"><span>Computador</span><small>Modelo detectado neste PC</small></div>
                <span class="cp-machine" id="cp-first-run-machine">Não disponível</span>
              </div>
              <div class="cp-field">
                <div class="cp-field__label"><span>Estado</span><small>O assistente nunca reaparece sozinho depois de concluído</small></div>
                <span class="cp-badge" id="cp-first-run-state">Verificando…</span>
              </div>
              <div class="cp-actions cp-actions--wrap">
                <button type="button" class="cp-btn" data-action="redo-first-run">Refazer configuração</button>
                <button type="button" class="cp-btn cp-btn--ghost" data-action="export-config">Exportar configurações</button>
                <button type="button" class="cp-btn cp-btn--ghost" data-action="import-config">Importar configurações</button>
              </div>
            </article>
            </section>
          </div>
        </div>
      </div>`;
  }

  // -------------------------------------------------------------------------
  // Montagem
  // -------------------------------------------------------------------------

  function bindEvents(root) {
    root.addEventListener("click", (event) => {
      const nav = event.target.closest(".cp-nav__item");
      if (nav) {
        const card = $(`card-${nav.dataset.target}`);
        if (card) {
          card.scrollIntoView({ behavior: effectiveLowEnd ? "auto" : "smooth", block: "start" });
          root.querySelectorAll(".cp-nav__item").forEach((item) => item.classList.toggle("is-active", item === nav));
        }
        return;
      }

      const toggle = event.target.closest(".cp-switch[data-pref]");
      if (toggle) {
        const key = toggle.dataset.pref;
        setPref(key, !prefs[key]);
        return;
      }

      const segment = event.target.closest(".cp-segment[data-pref] button[data-value]");
      if (segment) {
        const group = segment.closest(".cp-segment");
        setPref(group.dataset.pref, segment.dataset.value);
        return;
      }

      const theme = event.target.closest("[data-theme-option]");
      if (theme) {
        setPref("theme", theme.dataset.themeOption);
        return;
      }

      if (event.target.closest("#cp-lowend-toggle")) {
        void setLowEndChoice(effectiveLowEnd ? "off" : "on");
        return;
      }

      const action = event.target.closest("[data-action]");
      if (action && ACTIONS[action.dataset.action]) {
        Promise.resolve(ACTIONS[action.dataset.action](action)).catch((err) => {
          toast(`Ação não concluída: ${err.message}`, "warn");
        });
      }
    });

    root.addEventListener("change", (event) => {
      const field = event.target.closest("select[data-pref]");
      if (!field) return;
      const value = field.dataset.type === "number" ? Number(field.value) : field.value;
      setPref(field.dataset.pref, value);
    });

    if (!visibilityBound) {
      document.addEventListener("visibilitychange", handleVisibility);
      visibilityBound = true;
    }
  }

  function mount(root) {
    if (!root || mountedRoots.has(root)) return;
    mountedRoots.add(root);
    ensureStyles();
    adoptEnvironment();
    root.innerHTML = template();
    updateHardware(detectHardwareClient());
    applyAllPrefs();
    syncControls(root);
    bindEvents(root);
    refreshBattery();
    translate(root);
    void refreshStatus(false);
    void refreshRamConfig();
  }

  /** Registra a página no shell (A3), que a carrega por /api/pages. */
  function registerWithShell() {
    const CP = window.CP;
    if (!CP || typeof CP.registerPage !== "function") return false;
    CP.registerPage({
      id: "settings",
      titulo: "Configurações",
      tituloKey: "nav_settings",
      icone: "⚙",
      render(host) {
        mount(host);
      },
    });
    return true;
  }

  function autoMount() {
    const root =
      document.getElementById("settings-root") || document.querySelector("[data-settings-root]");
    if (root) mount(root);
  }

  function boot() {
    ensureStyles();
    bindShellSync();
    registerWithShell();
    autoMount();
    maybeOpenFirstRun();
    scheduleAutoClean();
  }

  window.CarbonSettings = {
    mount,
    openFirstRun,
    redoFirstRun,
    applyLowEnd,
    get prefs() {
      return Object.assign({}, prefs);
    },
  };
  window.CarbonFirstRun = {
    open: () => openFirstRun(false, false),
    redo: redoFirstRun,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot, { once: true });
  } else {
    boot();
  }
})();
