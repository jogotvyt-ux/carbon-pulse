/*
 * Carbon Pulse - página "Bateria e Temperatura" (duas telas em abas).
 *
 * Interface esperada pelo shell (A3):
 *   window.CarbonPages.battery = { id, title, mount(root), unmount() }
 *
 * Consome as rotas locais:
 *   GET  /api/battery                 -> estado real da bateria
 *   GET  /api/battery/profiles        -> esquemas de energia (powercfg)
 *   POST /api/battery/profile        -> {"id": "..."} ou {"guid": "..."}
 *   POST /api/battery/report         -> powercfg /batteryreport em exports\
 *   POST /api/battery/summary        -> resumo HTML próprio
 *   GET  /api/thermal                -> temperaturas/ventoinhas
 *   GET  /api/thermal/history        -> histórico em memória + estatísticas
 *   POST /api/thermal/history/clear  -> limpa o histórico
 *
 * Nenhum valor é inventado: campo ausente vira "Não disponível".
 * Não altera limite de carga nem velocidade de ventoinhas.
 */
(function () {
  "use strict";

  var API = {
    battery: "/api/battery",
    profiles: "/api/battery/profiles",
    profile: "/api/battery/profile",
    report: "/api/battery/report",
    summary: "/api/battery/summary",
    thermal: "/api/thermal",
    history: "/api/thermal/history",
    historyClear: "/api/thermal/history/clear"
  };

  var PT_BR = {
    "common.unavailable": "Não disponível",
    "common.refresh": "Atualizar",
    "common.loading": "Carregando dados reais do Windows...",
    "common.error": "Falha ao carregar",
    "battery.tab": "Bateria",
    "thermal.tab": "Temperatura",
    "battery.title": "Centro de bateria",
    "battery.subtitle": "Estado real informado pelo Windows (WMI/CIM + powercfg)",
    "battery.percent": "Porcentagem",
    "battery.state": "Estado de carga",
    "battery.source": "Fonte de energia",
    "battery.remaining": "Tempo restante",
    "battery.current_capacity": "Capacidade atual",
    "battery.full_capacity": "Carga completa",
    "battery.design_capacity": "Capacidade de projeto",
    "battery.health": "Saúde estimada",
    "battery.wear": "Desgaste estimado",
    "battery.cycles": "Ciclos de carga",
    "battery.voltage": "Tensão",
    "battery.temperature": "Temperatura da bateria",
    "battery.alerts": "Alertas",
    "battery.recommendations": "Recomendações",
    "battery.profiles": "Perfis de energia",
    "battery.profiles_note": "Só esquemas já existentes no PC; o anterior fica guardado para desfazer.",
    "battery.export": "Relatórios",
    "battery.export_native": "Relatório do Windows (powercfg)",
    "battery.export_summary": "Resumo HTML",
    "battery.undo": "Desfazer",
    "battery.active": "Ativo",
    "battery.available": "Disponível",
    "battery.unavailable": "Indisponível",
    "battery.no_battery": "Este PC não tem bateria / não expõe dados.",
    "thermal.title": "Monitor de temperatura",
    "thermal.subtitle": "Somente leitura: ventoinhas e ajustes térmicos nunca são alterados.",
    "thermal.cpu": "CPU",
    "thermal.gpu": "GPU",
    "thermal.ssd": "SSD / disco",
    "thermal.fans": "Ventoinhas",
    "thermal.zones": "Zonas térmicas",
    "thermal.history": "Histórico em memória",
    "thermal.history_note": "Limitado; apagado ao fechar o programa.",
    "thermal.clear": "Limpar histórico",
    "thermal.auto": "Atualizar a cada 10 s (pausa com a janela oculta)",
    "thermal.alerts": "Alertas",
    "thermal.notes": "Observações",
    "thermal.max": "Máx.",
    "thermal.min": "Mín.",
    "thermal.avg": "Média",
    "thermal.samples": "amostras",
    "thermal.wear": "Desgaste",
    "thermal.health": "Saúde",
    "thermal.max_temp": "Temp. máx.",
    "thermal.hours": "Horas ligado",
    "thermal.no_history": "Nenhuma amostra ainda."
  };

  function t(key, fallback) {
    var i18n = window.CarbonI18n;
    if (i18n && typeof i18n.t === "function") {
      try {
        var value = i18n.t(key);
        if (value && value !== key) return value;
      } catch (err) {
        /* usa o fallback PT-BR */
      }
    }
    return fallback || PT_BR[key] || key;
  }

  function applyI18n(root) {
    var i18n = window.CarbonI18n;
    if (i18n && typeof i18n.apply === "function") {
      try {
        i18n.apply(root);
      } catch (err) {
        /* tradução opcional */
      }
    }
  }

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function isNumber(value) {
    return typeof value === "number" && isFinite(value);
  }

  function fmt(value, unit, digits) {
    if (value === null || value === undefined || value === "") {
      return t("common.unavailable");
    }
    if (typeof value === "boolean") return value ? "Sim" : "Não";
    var text;
    if (isNumber(value)) {
      var maxDigits =
        typeof digits === "number" ? digits : Number.isInteger(value) ? 0 : 1;
      try {
        text = value.toLocaleString("pt-BR", {
          minimumFractionDigits: 0,
          maximumFractionDigits: maxDigits
        });
      } catch (err) {
        text = String(value);
      }
    } else {
      text = String(value);
    }
    return (unit ? text + " " + unit : text).trim();
  }

  function api(path, options) {
    options = options || {};
    var method = options.method || "GET";
    var init = { method: method, headers: {} };
    if (method !== "GET") {
      init.headers["X-Carbon"] = "1";
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(options.body || {});
    }
    return fetch(path, init).then(function (response) {
      return response.text().then(function (text) {
        var data = {};
        if (text) {
          try {
            data = JSON.parse(text);
          } catch (err) {
            throw new Error("Resposta inválida do servidor local.");
          }
        }
        if (!response.ok) {
          throw new Error(data.message || "HTTP " + response.status);
        }
        return data;
      });
    });
  }

  function tempClass(temp, metric, thresholds) {
    if (!isNumber(temp) || !thresholds || !thresholds[metric]) return "";
    if (temp >= thresholds[metric].critical) return "cpb-temp--crit";
    if (temp >= thresholds[metric].warning) return "cpb-temp--warn";
    return "cpb-temp--ok";
  }

  function ratio(value, max) {
    if (!isNumber(value) || !isNumber(max) || max <= 0) return 0;
    return Math.max(0, Math.min(1, value / max));
  }

  /** Barra de proporção: só transform é animado. */
  function meter(value, className) {
    var r = isNumber(value) ? Math.max(0, Math.min(100, value)) / 100 : 0;
    return (
      '<span class="cpb-meter ' +
      (className || "") +
      '" aria-hidden="true"><i style="transform:scaleX(' +
      r.toFixed(3) +
      ')"></i></span>'
    );
  }

  function tempGauge(temp, metric, thresholds) {
    if (!isNumber(temp)) return "";
    var limit = thresholds && thresholds[metric];
    var max = limit && isNumber(limit.critical) ? limit.critical : 100;
    return (
      '<span class="cpb-gauge ' +
      tempClass(temp, metric, thresholds) +
      '" aria-hidden="true"><i style="transform:scaleX(' +
      ratio(temp, max).toFixed(3) +
      ')"></i></span>'
    );
  }

  function tempLimits(metric, thresholds) {
    var limit = thresholds && thresholds[metric];
    if (!limit) return "";
    return "Atenção a partir de " + fmt(limit.warning, "°C") + " • crítica em " + fmt(limit.critical, "°C");
  }

  function card(labelKey, label, value, extraClass, extra) {
    return (
      '<div class="cpb-card ' +
      (extraClass || "") +
      '">' +
      '<span class="cpb-card__label" data-i18n="' +
      labelKey +
      '">' +
      escapeHtml(label) +
      "</span>" +
      '<span class="cpb-card__value">' +
      escapeHtml(value) +
      "</span>" +
      (extra || "") +
      "</div>"
    );
  }

  function listBlock(titleKey, title, items, className) {
    var body;
    if (!items || !items.length) {
      body = '<p class="cpb-muted">Nenhum item.</p>';
    } else {
      body =
        "<ul>" +
        items
          .map(function (item) {
            var text = typeof item === "string" ? item : item.message;
            var level = typeof item === "object" && item.level ? " cpb-alert--" + item.level : "";
            return (
              '<li class="' +
              (className || "") +
              level +
              '">' +
              escapeHtml(text) +
              "</li>"
            );
          })
          .join("") +
        "</ul>";
    }
    return (
      '<section class="cpb-section ' +
      (className || "") +
      '">' +
      '<h3 data-i18n="' +
      titleKey +
      '">' +
      escapeHtml(title) +
      "</h3>" +
      body +
      "</section>"
    );
  }

  function healthHtml(status) {
    var health = isNumber(status.health_percent) ? status.health_percent : null;
    var wear = isNumber(status.wear_percent) ? status.wear_percent : null;
    return (
      '<section class="cpb-health">' +
      '<div class="cpb-health__head"><h3 data-i18n="battery.health">' + escapeHtml(t("battery.health")) + "</h3>" +
      '<span class="cpb-pill">' +
      (health === null ? escapeHtml(t("common.unavailable")) : escapeHtml(health) + "%") +
      "</span></div>" +
      '<div class="cpb-health__row"><span>Saúde estimada</span>' +
      meter(health) +
      "<b>" + escapeHtml(fmt(health, "%")) + "</b></div>" +
      '<div class="cpb-health__row"><span>Desgaste estimado</span>' +
      meter(wear, "cpb-meter--warn") +
      "<b>" + escapeHtml(fmt(wear, "%")) + "</b></div>" +
      '<div class="cpb-health__meta">' +
      "<span>Ciclos: " + escapeHtml(fmt(status.cycle_count)) + "</span>" +
      "<span>Projeto: " + escapeHtml(fmt(status.design_capacity_mwh, "mWh")) + "</span>" +
      "<span>Carga completa: " + escapeHtml(fmt(status.full_charge_capacity_mwh, "mWh")) + "</span>" +
      "</div></section>"
    );
  }

  var STYLE = [
    "<style>",
    ".cpb{--cp-bg:#080607;--cp-panel:#121011;--cp-panel2:#1a1416;--cp-line:#2a2224;",
    "--cp-red:#c4001d;--cp-neon:#ff2d3f;--cp-metal:#8a8f98;--cp-text:#f2f2f2;",
    "color:var(--cp-text);font-family:'Segoe UI',Arial,sans-serif;display:block;}",
    ".cpb *{box-sizing:border-box;}",
    ".cpb__head{display:flex;align-items:flex-end;justify-content:space-between;gap:16px;flex-wrap:wrap;margin-bottom:16px;}",
    ".cpb__head h2{margin:0;font-size:22px;color:var(--cp-neon);letter-spacing:.4px;}",
    ".cpb__head p{margin:4px 0 0;color:var(--cp-metal);font-size:12px;max-width:640px;}",
    ".cpb-tabs{display:flex;gap:8px;border-bottom:1px solid var(--cp-line);margin-bottom:18px;}",
    ".cpb-tab{background:transparent;border:0;border-bottom:2px solid transparent;color:var(--cp-metal);",
    "padding:10px 18px;font-size:14px;font-weight:600;cursor:pointer;letter-spacing:.3px;}",
    ".cpb-tab:hover{color:var(--cp-text);}",
    ".cpb-tab[aria-selected='true']{color:var(--cp-neon);border-bottom-color:var(--cp-red);}",
    ".cpb-panel[hidden]{display:none;}",
    ".cpb-hero{display:flex;align-items:center;gap:22px;flex-wrap:wrap;background:linear-gradient(135deg,var(--cp-panel),#0d0a0b);",
    "border:1px solid var(--cp-line);border-left:3px solid var(--cp-red);border-radius:10px;padding:20px 22px;margin-bottom:16px;}",
    ".cpb-hero__pct{font-size:44px;font-weight:700;line-height:1;color:var(--cp-neon);}",
    ".cpb-hero__pct small{font-size:16px;color:var(--cp-metal);font-weight:400;}",
    ".cpb-pill{display:inline-block;border:1px solid var(--cp-line);border-radius:999px;padding:4px 12px;",
    "font-size:12px;color:var(--cp-text);background:var(--cp-panel2);}",
    ".cpb-pill--ac{border-color:#2f6b3a;color:#8fe0a0;}",
    ".cpb-pill--ac::before{content:'';display:inline-block;width:6px;height:6px;margin-right:6px;border-radius:50%;background:#8fe0a0;box-shadow:0 0 8px #8fe0a0;animation:cpb-pulse 2s ease-in-out infinite;}",
    ".cpb-pill--bat{border-color:#7a5a1f;color:#ffcf7a;}",
    "@keyframes cpb-pulse{0%,100%{opacity:.45;transform:scale(.85);}50%{opacity:1;transform:scale(1.15);}}",

    /* Anel de carga + barra */
    ".cpb-ring{--pct:0;position:relative;display:grid;place-items:center;flex:none;width:112px;height:112px;border-radius:50%;",
    "background:conic-gradient(var(--cp-neon) calc(var(--pct)*1%), rgba(255,255,255,.08) 0);}",
    ".cpb-ring::before{content:'';position:absolute;inset:9px;border-radius:50%;background:#0d0a0b;border:1px solid var(--cp-line);}",
    ".cpb-ring__value{position:relative;font-size:30px;font-weight:700;line-height:1;color:var(--cp-neon);font-variant-numeric:tabular-nums;}",
    ".cpb-ring__value small{font-size:13px;color:var(--cp-metal);font-weight:400;margin-left:1px;}",
    ".cpb-ring--ac{background:conic-gradient(#8fe0a0 calc(var(--pct)*1%), rgba(255,255,255,.08) 0);}",
    ".cpb-ring--ac .cpb-ring__value{color:#8fe0a0;}",
    ".cpb-ring--low{background:conic-gradient(#ffcf7a calc(var(--pct)*1%), rgba(255,255,255,.08) 0);}",
    ".cpb-ring--low .cpb-ring__value{color:#ffcf7a;}",
    ".cpb-ring--off{background:conic-gradient(rgba(255,255,255,.08) 0 100%);}",
    ".cpb-hero__info{flex:1;min-width:200px;display:flex;flex-direction:column;gap:6px;}",
    ".cpb-hero__title{font-size:18px;}",
    ".cpb-hero__pills{display:flex;gap:6px;flex-wrap:wrap;}",
    ".cpb-chargebar{height:8px;margin:0 0 16px;border-radius:999px;background:rgba(255,255,255,.07);border:1px solid var(--cp-line);overflow:hidden;}",
    ".cpb-chargebar i{display:block;height:100%;transform-origin:left center;background:linear-gradient(90deg,var(--cp-red),var(--cp-neon));transition:transform .45s ease;}",

    /* Saúde */
    ".cpb-health{background:linear-gradient(135deg,var(--cp-panel),#0d0a0b);border:1px solid var(--cp-line);border-left:3px solid var(--cp-red);border-radius:10px;padding:16px 18px;margin-bottom:16px;}",
    ".cpb-health__head{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:12px;}",
    ".cpb-health__head h3{margin:0;font-size:13px;text-transform:uppercase;letter-spacing:.7px;color:var(--cp-metal);}",
    ".cpb-health__row{display:grid;grid-template-columns:130px 1fr 64px;align-items:center;gap:10px;margin:7px 0;font-size:12.5px;}",
    ".cpb-health__row b{text-align:right;font-variant-numeric:tabular-nums;}",
    ".cpb-health__meta{display:flex;flex-wrap:wrap;gap:6px 16px;margin-top:10px;color:var(--cp-metal);font-size:11.5px;}",

    /* Medidores e gauges */
    ".cpb-meter{display:block;height:8px;border-radius:999px;background:rgba(255,255,255,.07);overflow:hidden;}",
    ".cpb-meter i{display:block;height:100%;transform-origin:left center;background:linear-gradient(90deg,#2f6b3a,#8fe0a0);transition:transform .45s ease;}",
    ".cpb-meter--warn i{background:linear-gradient(90deg,#7a5a1f,#ffcf7a);}",
    ".cpb-gauge{display:block;height:6px;margin-top:8px;border-radius:999px;background:rgba(255,255,255,.07);overflow:hidden;}",
    ".cpb-gauge i{display:block;height:100%;transform-origin:left center;background:var(--cp-metal);transition:transform .45s ease;}",
    ".cpb-gauge.cpb-temp--ok i{background:#8fe0a0;}",
    ".cpb-gauge.cpb-temp--warn i{background:#ffcf7a;}",
    ".cpb-gauge.cpb-temp--crit i{background:var(--cp-neon);}",
    ".cpb-table-wrap{overflow-x:auto;}",

    ".cpb-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:10px;margin-bottom:16px;}",
    ".cpb-card{background:var(--cp-panel);border:1px solid var(--cp-line);border-radius:8px;padding:12px 14px;display:flex;",
    "flex-direction:column;gap:6px;min-height:66px;}",
    ".cpb-card__label{font-size:11px;text-transform:uppercase;letter-spacing:.6px;color:var(--cp-metal);}",
    ".cpb-card__value{font-size:17px;font-weight:600;word-break:break-word;}",
    ".cpb-card--wide{grid-column:span 2;}",
    ".cpb-temp{font-size:26px;font-weight:700;}",
    ".cpb-temp--ok{color:#8fe0a0;}.cpb-temp--warn{color:#ffcf7a;}.cpb-temp--crit{color:var(--cp-neon);}",
    ".cpb-section{background:var(--cp-panel);border:1px solid var(--cp-line);border-radius:8px;padding:14px 16px;margin-bottom:12px;}",
    ".cpb-section h3{margin:0 0 10px;font-size:13px;text-transform:uppercase;letter-spacing:.7px;color:var(--cp-metal);}",
    ".cpb-section ul{margin:0;padding-left:18px;}.cpb-section li{margin:5px 0;font-size:13px;line-height:1.45;}",
    ".cpb-alert--warning{color:#ffcf7a;}.cpb-alert--critical{color:var(--cp-neon);font-weight:600;}.cpb-alert--info{color:var(--cp-metal);}",
    ".cpb-muted{color:var(--cp-metal);font-size:13px;margin:0;}",
    ".cpb-row{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:8px 0;border-bottom:1px solid var(--cp-line);flex-wrap:wrap;}",
    ".cpb-row:last-child{border-bottom:0;}.cpb-row__name{font-size:13px;}.cpb-row__meta{color:var(--cp-metal);font-size:11px;}",
    ".cpb-btn{background:var(--cp-panel2);color:var(--cp-text);border:1px solid var(--cp-line);border-radius:6px;",
    "padding:7px 14px;font-size:12px;font-weight:600;cursor:pointer;}",
    ".cpb-btn:hover:not(:disabled){border-color:var(--cp-red);color:var(--cp-neon);}",
    ".cpb-btn:disabled{opacity:.45;cursor:not-allowed;}",
    ".cpb-btn--primary{background:var(--cp-red);border-color:var(--cp-red);}",
    ".cpb-btn--primary:hover:not(:disabled){background:var(--cp-neon);color:#10090a;}",
    ".cpb-actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px;}",
    ".cpb-toolbar{display:flex;align-items:center;gap:14px;flex-wrap:wrap;margin-bottom:14px;}",
    ".cpb-check{display:flex;align-items:center;gap:6px;color:var(--cp-metal);font-size:12px;cursor:pointer;}",
    ".cpb-toast{position:sticky;top:0;z-index:5;margin-bottom:12px;padding:9px 14px;border-radius:6px;font-size:13px;display:none;",
    "background:var(--cp-panel2);border:1px solid var(--cp-line);}",
    ".cpb-toast--ok{display:block;border-color:#2f6b3a;color:#8fe0a0;}",
    ".cpb-toast--err{display:block;border-color:var(--cp-red);color:var(--cp-neon);}",
    ".cpb-loading{color:var(--cp-metal);font-size:13px;padding:14px 0;}",
    ".cpb-error{color:var(--cp-neon);font-size:13px;padding:10px 0;}",
    ".cpb-sub{color:var(--cp-metal);font-size:11px;margin-top:2px;}",
    ".cpb-history{width:100%;border-collapse:collapse;font-size:12px;}",
    ".cpb-history th,.cpb-history td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--cp-line);}",
    ".cpb-history th{color:var(--cp-metal);font-weight:600;}",

    /* Movimento: apenas transform/opacity e respeitando os modos do shell */
    "body.motion-off .cpb *,body.motion-off .cpb *::before,body.motion-off .cpb *::after{animation:none !important;transition:none !important;}",
    "body.motion-reduced .cpb *{transition-duration:.08s !important;animation-duration:.12s !important;}",
    "body.super-low-end .cpb .cpb-hero,body.super-low-end .cpb .cpb-health{background:var(--cp-panel);}",
    "body.super-low-end .cpb .cpb-pill--ac::before{animation:none;box-shadow:none;}",
    "@media (prefers-reduced-motion: reduce){.cpb *{animation:none !important;transition:none !important;}}",
    "@media (max-width:560px){.cpb-card--wide{grid-column:span 1;}.cpb-hero__pct{font-size:34px;}",
    ".cpb-health__row{grid-template-columns:1fr 64px;}.cpb-health__row .cpb-meter{grid-column:1 / -1;order:3;}}",
    "</style>"
  ].join("");

  function skeleton() {
    return (
      STYLE +
      '<div class="cpb">' +
      '<div class="cpb__head"><div>' +
      '<h2 data-i18n="battery.title">Bateria e Temperatura</h2>' +
      '<p data-i18n="battery.subtitle">Estado real informado pelo Windows - nada é estimado por chute.</p>' +
      "</div></div>" +
      '<div class="cpb-toast" data-role="toast"></div>' +
      '<div class="cpb-tabs" role="tablist">' +
      '<button class="cpb-tab" role="tab" data-tab="battery" aria-selected="true" data-i18n="battery.tab">Bateria</button>' +
      '<button class="cpb-tab" role="tab" data-tab="thermal" aria-selected="false" data-i18n="thermal.tab">Temperatura</button>' +
      "</div>" +
      '<section class="cpb-panel" data-panel="battery">' +
      '<div class="cpb-toolbar"><button class="cpb-btn" data-action="refresh-battery" data-i18n="common.refresh">Atualizar</button></div>' +
      '<div data-role="battery-body"><p class="cpb-loading">' +
      escapeHtml(t("common.loading")) +
      "</p></div></section>" +
      '<section class="cpb-panel" data-panel="thermal" hidden>' +
      '<div class="cpb-toolbar">' +
      '<button class="cpb-btn" data-action="refresh-thermal" data-i18n="common.refresh">Atualizar</button>' +
      '<label class="cpb-check"><input type="checkbox" data-role="auto"> <span data-i18n="thermal.auto">' +
      escapeHtml(t("thermal.auto")) +
      "</span></label></div>" +
      '<div data-role="thermal-body"><p class="cpb-loading">' +
      escapeHtml(t("common.loading")) +
      "</p></div></section>" +
      "</div>"
    );
  }

  function batteryHtml(status, profiles, previousScheme) {
    var pctNum = isNumber(status.percent)
      ? Math.max(0, Math.min(100, Math.round(status.percent)))
      : null;
    var head = '<div class="cpb-hero">';
    if (!status.present) {
      head +=
        '<div class="cpb-ring cpb-ring--off" style="--pct:0"><span class="cpb-ring__value">--</span></div>' +
        '<div class="cpb-hero__info">' +
        '<strong class="cpb-hero__title">' + escapeHtml(t("battery.no_battery")) + "</strong>" +
        '<p class="cpb-sub">' + escapeHtml(status.message || t("common.unavailable")) + "</p>" +
        "</div>";
    } else {
      var onPower = status.on_ac === true || status.charging === true;
      var sourceClass = onPower ? " cpb-pill--ac" : status.on_ac === false ? " cpb-pill--bat" : "";
      var ringClass =
        "cpb-ring" +
        (pctNum !== null && pctNum <= 20 ? " cpb-ring--low" : "") +
        (onPower ? " cpb-ring--ac" : "");
      head +=
        '<div class="' + ringClass + '" style="--pct:' + (pctNum === null ? 0 : pctNum) +
        '" role="img" aria-label="Carga da bateria: ' + (pctNum === null ? "não disponível" : pctNum + "%") + '">' +
        '<span class="cpb-ring__value">' + (pctNum === null ? "--" : pctNum + "<small>%</small>") + "</span>" +
        "</div>" +
        '<div class="cpb-hero__info">' +
        '<div class="cpb-hero__pills">' +
        '<span class="cpb-pill' + sourceClass + '">' + escapeHtml(status.state || t("common.unavailable")) + "</span>" +
        '<span class="cpb-pill">' + escapeHtml(t("battery.source")) + ": " +
        escapeHtml(status.power_source || t("common.unavailable")) + "</span>" +
        "</div>" +
        '<div class="cpb-sub">' +
        escapeHtml(status.name || t("common.unavailable")) +
        (status.manufacturer ? " • " + escapeHtml(status.manufacturer) : "") +
        (status.serial ? " • S/N " + escapeHtml(status.serial) : "") +
        "</div></div>";
    }
    head += "</div>";
    if (status.present && pctNum !== null) {
      head +=
        '<div class="cpb-chargebar" role="progressbar" aria-label="Carga da bateria" aria-valuemin="0" aria-valuemax="100" aria-valuenow="' +
        pctNum + '"><i style="transform:scaleX(' + (pctNum / 100).toFixed(3) + ')"></i></div>';
    }

    var grid = '<div class="cpb-grid">';
    grid += card("battery.remaining", t("battery.remaining"), fmt(status.remaining_time_min, "min"));
    grid += card("battery.current_capacity", t("battery.current_capacity"), fmt(status.current_capacity_mwh, "mWh"));
    grid += card("battery.full_capacity", t("battery.full_capacity"), fmt(status.full_charge_capacity_mwh, "mWh"));
    grid += card("battery.design_capacity", t("battery.design_capacity"), fmt(status.design_capacity_mwh, "mWh"));
    var voltage = status.voltage_mv != null ? status.voltage_mv : status.design_voltage_mv;
    grid += card(
      "battery.voltage",
      t("battery.voltage"),
      fmt(voltage, "mV") + (status.voltage_mv == null && status.design_voltage_mv != null ? " (projeto)" : "")
    );
    grid += card("battery.temperature", t("battery.temperature"), fmt(status.temperature_c, "°C"));
    grid += "</div>";

    var health = status.present ? healthHtml(status) : "";

    var alerts = listBlock("battery.alerts", t("battery.alerts"), status.alerts || []);
    var recs = listBlock("battery.recommendations", t("battery.recommendations"), status.recommendations || []);

    var profileHtml = '<section class="cpb-section"><h3 data-i18n="battery.profiles">' + escapeHtml(t("battery.profiles")) + "</h3>";
    if (!profiles || !profiles.ok) {
      profileHtml += '<p class="cpb-error">' + escapeHtml((profiles && profiles.message) || t("common.unavailable")) + "</p>";
    } else {
      if (profiles.active) {
        profileHtml +=
          '<p class="cpb-muted">Ativo: <strong>' +
          escapeHtml(profiles.active.name) +
          "</strong> <span class=\"cpb-row__meta\">" +
          escapeHtml(profiles.active.guid) +
          "</span></p>";
      }
      (profiles.profiles || []).forEach(function (profile) {
        profileHtml += '<div class="cpb-row"><div><div class="cpb-row__name">' + escapeHtml(profile.name) + "</div>";
        if (profile.hint && !profile.available) {
          profileHtml += '<div class="cpb-row__meta">' + escapeHtml(profile.hint) + "</div>";
        }
        profileHtml += "</div>";
        if (profile.active) {
          profileHtml += '<span class="cpb-pill">' + escapeHtml(t("battery.active")) + "</span>";
        } else if (profile.available) {
          profileHtml +=
            '<button class="cpb-btn" data-action="apply-profile" data-id="' + escapeHtml(profile.id) + '">Ativar</button>';
        } else {
          profileHtml += '<span class="cpb-pill">' + escapeHtml(t("battery.unavailable")) + "</span>";
        }
        profileHtml += "</div>";
      });
      var known = {};
      (profiles.profiles || []).forEach(function (profile) {
        if (profile.guid) known[profile.guid] = true;
      });
      var extras = (profiles.schemes || []).filter(function (scheme) {
        return !known[scheme.guid];
      });
      if (extras.length) {
        profileHtml += '<div class="cpb-sub" style="margin-top:12px">Outros esquemas existentes neste PC:</div>';
        extras.forEach(function (scheme) {
          profileHtml +=
            '<div class="cpb-row"><div><div class="cpb-row__name">' +
            escapeHtml(scheme.name) +
            '</div><div class="cpb-row__meta">' +
            escapeHtml(scheme.guid) +
            "</div></div>" +
            (scheme.active
              ? '<span class="cpb-pill">' + escapeHtml(t("battery.active")) + "</span>"
              : '<button class="cpb-btn" data-action="apply-profile" data-guid="' +
                escapeHtml(scheme.guid) +
                '">Ativar</button>') +
            "</div>";
        });
      }
      if (previousScheme && previousScheme.guid && (!profiles.active || profiles.active.guid !== previousScheme.guid)) {
        profileHtml +=
          '<div class="cpb-actions"><button class="cpb-btn" data-action="undo-profile" data-guid="' +
          escapeHtml(previousScheme.guid) +
          '">' +
          escapeHtml(t("battery.undo")) +
          " (" +
          escapeHtml(previousScheme.name || previousScheme.guid) +
          ")</button></div>";
      }
      profileHtml += '<p class="cpb-sub" data-i18n="battery.profiles_note">' + escapeHtml(t("battery.profiles_note")) + "</p>";
    }
    profileHtml += "</section>";

    var exportHtml =
      '<section class="cpb-section"><h3 data-i18n="battery.export">' +
      escapeHtml(t("battery.export")) +
      "</h3>" +
      '<div class="cpb-actions">' +
      '<button class="cpb-btn cpb-btn--primary" data-action="export-report" data-i18n="battery.export_native">' +
      escapeHtml(t("battery.export_native")) +
      "</button>" +
      '<button class="cpb-btn" data-action="export-summary" data-i18n="battery.export_summary">' +
      escapeHtml(t("battery.export_summary")) +
      "</button>" +
      "</div>" +
      '<div data-role="export-result"></div></section>';

    return head + health + grid + alerts + recs + profileHtml + exportHtml;
  }

  function thermalHtml(snap, history) {
    var thresholds = snap.thresholds || {};
    var html = "";

    var cpu = snap.cpu || {};
    html += '<div class="cpb-grid">';
    html +=
      '<div class="cpb-card cpb-card--wide"><span class="cpb-card__label" data-i18n="thermal.cpu">' +
      escapeHtml(t("thermal.cpu")) +
      "</span>" +
      '<span class="cpb-temp ' +
      tempClass(cpu.temp_c, "cpu", thresholds) +
      '">' +
      escapeHtml(fmt(cpu.temp_c, "°C")) +
      "</span>" +
      tempGauge(cpu.temp_c, "cpu", thresholds) +
      '<span class="cpb-sub">' +
      escapeHtml(cpu.name || t("common.unavailable")) +
      (tempLimits("cpu", thresholds) ? " • " + escapeHtml(tempLimits("cpu", thresholds)) : "") +
      "</span></div>";

    var gpus = snap.gpu || [];
    gpus.forEach(function (gpu) {
      html +=
        '<div class="cpb-card cpb-card--wide"><span class="cpb-card__label" data-i18n="thermal.gpu">' +
        escapeHtml(t("thermal.gpu")) +
        "</span>" +
        '<span class="cpb-temp ' +
        tempClass(gpu.temp_c, "gpu", thresholds) +
        '">' +
        escapeHtml(fmt(gpu.temp_c, "°C")) +
        "</span>" +
        tempGauge(gpu.temp_c, "gpu", thresholds) +
        '<span class="cpb-sub">' +
        escapeHtml(gpu.name) +
        (gpu.temp_source ? " • " + escapeHtml(gpu.temp_source) : "") +
        (tempLimits("gpu", thresholds) ? " • " + escapeHtml(tempLimits("gpu", thresholds)) : "") +
        "</span></div>";
    });
    if (!gpus.length) {
      html +=
        '<div class="cpb-card cpb-card--wide"><span class="cpb-card__label">' +
        escapeHtml(t("thermal.gpu")) +
        '</span><span class="cpb-temp">' +
        escapeHtml(t("common.unavailable")) +
        "</span></div>";
    }

    (snap.ssd || []).forEach(function (disk) {
      html +=
        '<div class="cpb-card cpb-card--wide"><span class="cpb-card__label" data-i18n="thermal.ssd">' +
        escapeHtml(t("thermal.ssd")) +
        "</span>" +
        '<span class="cpb-temp ' +
        tempClass(disk.temp_c, "ssd", thresholds) +
        '">' +
        escapeHtml(fmt(disk.temp_c, "°C")) +
        "</span>" +
        tempGauge(disk.temp_c, "ssd", thresholds) +
        '<span class="cpb-sub">' +
        escapeHtml(disk.name) +
        (disk.health ? " • " + escapeHtml(disk.health) : "") +
        " • " +
        escapeHtml(t("thermal.wear")) +
        " " +
        escapeHtml(fmt(disk.wear_percent, "%")) +
        (tempLimits("ssd", thresholds) ? " • " + escapeHtml(tempLimits("ssd", thresholds)) : "") +
        "</span></div>";
    });
    if (!(snap.ssd || []).length) {
      html +=
        '<div class="cpb-card cpb-card--wide"><span class="cpb-card__label">' +
        escapeHtml(t("thermal.ssd")) +
        '</span><span class="cpb-temp">' +
        escapeHtml(t("common.unavailable")) +
        "</span></div>";
    }
    html += "</div>";

    if ((snap.gpu_temp_counters || []).length) {
      html +=
        '<section class="cpb-section"><h3>Contadores de temperatura da GPU</h3>';
      snap.gpu_temp_counters.forEach(function (counter) {
        html +=
          '<div class="cpb-row"><span class="cpb-row__name">' +
          escapeHtml(counter.counter || "") +
          (counter.instance ? ' <span class="cpb-row__meta">' + escapeHtml(counter.instance) + "</span>" : "") +
          "</span><span>" +
          escapeHtml(fmt(counter.value)) +
          "</span></div>";
      });
      html += "</section>";
    }

    var fanHtml = '<section class="cpb-section"><h3 data-i18n="thermal.fans">' + escapeHtml(t("thermal.fans")) + "</h3>";
    if ((snap.fans || []).length) {
      snap.fans.forEach(function (fan) {
        fanHtml +=
          '<div class="cpb-row"><span class="cpb-row__name">' +
          escapeHtml(fan.name) +
          "</span><span>" +
          escapeHtml(fmt(fan.speed_rpm, "RPM")) +
          "</span></div>";
      });
    } else {
      fanHtml += '<p class="cpb-muted">' + escapeHtml(t("common.unavailable")) + "</p>";
    }
    fanHtml += "</section>";

    var zonesHtml = "";
    if ((snap.thermal_zones || []).length) {
      zonesHtml = '<section class="cpb-section"><h3 data-i18n="thermal.zones">' + escapeHtml(t("thermal.zones")) + "</h3>";
      snap.thermal_zones.forEach(function (zone) {
        zonesHtml +=
          '<div class="cpb-row"><span class="cpb-row__name">' +
          escapeHtml(zone.name) +
          '</span><span>' +
          escapeHtml(fmt(zone.temp_c, "°C")) +
          ' <span class="cpb-row__meta">' +
          escapeHtml(zone.source) +
          "</span></span></div>";
      });
      zonesHtml += "</section>";
    }

    var alertsHtml = listBlock("thermal.alerts", t("thermal.alerts"), snap.alerts || []);
    var notesHtml = listBlock("thermal.notes", t("thermal.notes"), snap.notes || []);

    var historyHtml =
      '<section class="cpb-section"><h3 data-i18n="thermal.history">' +
      escapeHtml(t("thermal.history")) +
      "</h3>";
    if (!history || !history.count) {
      historyHtml += '<p class="cpb-muted" data-i18n="thermal.no_history">' + escapeHtml(t("thermal.no_history")) + "</p>";
    } else {
      var labels = { cpu: "CPU", gpu: "GPU", ssd: "SSD", fan_rpm: t("thermal.fans") };
      historyHtml +=
        '<div class="cpb-table-wrap"><table class="cpb-history"><thead><tr><th>Sensor</th><th>' +
        escapeHtml(t("thermal.min")) +
        "</th><th>" +
        escapeHtml(t("thermal.max")) +
        "</th><th>" +
        escapeHtml(t("thermal.avg")) +
        "</th><th>" +
        escapeHtml(t("thermal.samples")) +
        "</th></tr></thead><tbody>";
      Object.keys(labels).forEach(function (key) {
        var stats = (history.stats || {})[key] || {};
        historyHtml +=
          "<tr><td>" +
          escapeHtml(labels[key]) +
          "</td><td>" +
          escapeHtml(fmt(stats.min)) +
          "</td><td>" +
          escapeHtml(fmt(stats.max)) +
          "</td><td>" +
          escapeHtml(fmt(stats.avg)) +
          "</td><td>" +
          escapeHtml(fmt(stats.samples)) +
          "</td></tr>";
      });
      historyHtml += "</tbody></table></div>";
    }
    historyHtml += '<p class="cpb-sub" data-i18n="thermal.history_note">' + escapeHtml(t("thermal.history_note")) + "</p>";
    historyHtml +=
      '<div class="cpb-actions"><button class="cpb-btn" data-action="clear-history" data-i18n="thermal.clear">' +
      escapeHtml(t("thermal.clear")) +
      "</button></div></section>";

    return html + fanHtml + zonesHtml + alertsHtml + notesHtml + historyHtml;
  }

  var _cleanup = null;

  function mount(root) {
    if (_cleanup) {
      _cleanup();
      _cleanup = null;
    }

    var state = {
      tab: "battery",
      battery: null,
      profiles: null,
      thermal: null,
      history: null,
      previousScheme: null,
      timer: null,
      toastTimer: null,
      auto: false,
      mounted: true
    };

    root.innerHTML = skeleton();
    applyI18n(root);

    function q(selector) {
      return root.querySelector(selector);
    }

    function toast(message, kind) {
      var node = q('[data-role="toast"]');
      if (!node) return;
      node.textContent = message;
      node.className = "cpb-toast" + (kind ? " cpb-toast--" + kind : "");
      if (state.toastTimer) clearTimeout(state.toastTimer);
      state.toastTimer = setTimeout(function () {
        node.className = "cpb-toast";
        node.textContent = "";
      }, 6000);
    }

    function renderBattery() {
      var body = q('[data-role="battery-body"]');
      if (!body || !state.battery) return;
      body.innerHTML = batteryHtml(state.battery, state.profiles, state.previousScheme);
      applyI18n(body);
    }

    function renderThermal() {
      var body = q('[data-role="thermal-body"]');
      if (!body || !state.thermal) return;
      body.innerHTML = thermalHtml(state.thermal, state.history);
      applyI18n(body);
    }

    function renderThermalError(message) {
      var body = q('[data-role="thermal-body"]');
      if (!body) return;
      body.innerHTML = '<p class="cpb-error">' + escapeHtml(t("common.error") + ": " + message) + "</p>";
    }

    function loadBattery() {
      var body = q('[data-role="battery-body"]');
      if (body && !state.battery) {
        body.innerHTML = '<p class="cpb-loading">' + escapeHtml(t("common.loading")) + "</p>";
      }
      return Promise.all([api(API.battery), api(API.profiles)])
        .then(function (results) {
          if (!state.mounted) return;
          state.battery = results[0];
          state.profiles = results[1];
          renderBattery();
        })
        .catch(function (err) {
          if (!state.mounted) return;
          var target = q('[data-role="battery-body"]');
          if (target) {
            target.innerHTML = '<p class="cpb-error">' + escapeHtml(t("common.error") + ": " + err.message) + "</p>";
          }
        });
    }

    function loadThermal(showLoading) {
      if (showLoading) {
        var body = q('[data-role="thermal-body"]');
        if (body && !state.thermal) {
          body.innerHTML = '<p class="cpb-loading">' + escapeHtml(t("common.loading")) + "</p>";
        }
      }
      return Promise.all([api(API.thermal), api(API.history)])
        .then(function (results) {
          if (!state.mounted) return;
          state.thermal = results[0];
          state.history = results[1];
          renderThermal();
        })
        .catch(function (err) {
          if (!state.mounted) return;
          renderThermalError(err.message);
        });
    }

    function applyProfile(payload) {
      var label = payload.id || payload.guid;
      if (!window.confirm("Ativar o esquema de energia '" + label + "'? O esquema atual será guardado para desfazer.")) {
        return;
      }
      api(API.profile, { method: "POST", body: payload })
        .then(function (result) {
          if (!state.mounted) return;
          toast(result.message || "Esquema atualizado.", result.ok ? "ok" : "err");
          if (result.ok && result.changed && result.previous) {
            state.previousScheme = result.previous;
          }
          return loadBattery();
        })
        .catch(function (err) {
          if (state.mounted) toast(err.message, "err");
        });
    }

    function exportReport(kind) {
      var path = kind === "summary" ? API.summary : API.report;
      var target = q('[data-role="export-result"]');
      if (target) target.innerHTML = '<p class="cpb-loading">' + escapeHtml(t("common.loading")) + "</p>";
      api(path, { method: "POST", body: {} })
        .then(function (result) {
          if (!state.mounted) return;
          if (target) {
            target.innerHTML =
              '<p class="' +
              (result.ok ? "cpb-muted" : "cpb-error") +
              '">' +
              escapeHtml(result.message || "") +
              (result.path ? '<br><span class="cpb-row__meta">' + escapeHtml(result.path) + "</span>" : "") +
              "</p>";
          }
          toast(result.message || "", result.ok ? "ok" : "err");
        })
        .catch(function (err) {
          if (target) target.innerHTML = '<p class="cpb-error">' + escapeHtml(err.message) + "</p>";
        });
    }

    function setTab(tab) {
      state.tab = tab;
      root.querySelectorAll("[data-tab]").forEach(function (button) {
        button.setAttribute("aria-selected", String(button.dataset.tab === tab));
      });
      root.querySelectorAll("[data-panel]").forEach(function (panel) {
        panel.hidden = panel.dataset.panel !== tab;
      });
      if (tab === "thermal" && !state.thermal) loadThermal(true);
    }

    function onAutoChange(event) {
      state.auto = event.target.checked;
      if (state.timer) {
        clearInterval(state.timer);
        state.timer = null;
      }
      if (state.auto) {
        state.timer = setInterval(function () {
          // Regra do contrato: pausa quando a janela está oculta.
          if (!document.hidden && state.tab === "thermal") loadThermal(false);
        }, 10000);
      }
    }

    function onClick(event) {
      var tabButton = event.target.closest("[data-tab]");
      if (tabButton) {
        setTab(tabButton.dataset.tab);
        return;
      }
      var button = event.target.closest("[data-action]");
      if (!button || button.disabled) return;
      var action = button.dataset.action;
      if (action === "apply-profile") {
        applyProfile(button.dataset.guid ? { guid: button.dataset.guid } : { id: button.dataset.id });
      } else if (action === "undo-profile") {
        applyProfile({ guid: button.dataset.guid });
      } else if (action === "export-report") {
        exportReport("native");
      } else if (action === "export-summary") {
        exportReport("summary");
      } else if (action === "refresh-battery") {
        loadBattery();
      } else if (action === "refresh-thermal") {
        loadThermal(true);
      } else if (action === "clear-history") {
        api(API.historyClear, { method: "POST", body: {} })
          .then(function () {
            return loadThermal(false);
          })
          .catch(function (err) {
            toast(err.message, "err");
          });
      }
    }

    root.addEventListener("click", onClick);
    var autoInput = q('[data-role="auto"]');
    if (autoInput) autoInput.addEventListener("change", onAutoChange);

    loadBattery();

    _cleanup = function () {
      state.mounted = false;
      if (state.timer) clearInterval(state.timer);
      if (state.toastTimer) clearTimeout(state.toastTimer);
      root.removeEventListener("click", onClick);
      if (autoInput) autoInput.removeEventListener("change", onAutoChange);
      root.innerHTML = "";
    };
    return _cleanup;
  }

  function unmount() {
    if (_cleanup) {
      _cleanup();
      _cleanup = null;
    }
  }

  var page = {
    id: "battery",
    title: "Bateria e Temperatura",
    mount: mount,
    unmount: unmount
  };

  window.CarbonPages = window.CarbonPages || {};
  window.CarbonPages.battery = page;
})();
