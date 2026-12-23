/*
 * CARBON PULSE v0.2 • @estais_bem_morto
 * Página Inicialização + Processos (A6)
 *
 * Consome as rotas dos módulos src/startup/startup_manager.py e
 * src/processes/process_manager.py:
 *   GET  /api/startup            -> entradas de inicialização (Run, pastas, tarefas)
 *   POST /api/startup/disable    -> {"id": "..."}
 *   POST /api/startup/enable     -> {"backup_id": "..."}
 *   GET  /api/startup/backups    -> backups JSON
 *   GET  /api/processes          -> processos reais (RAM, CPU, caminho, editor, estado)
 *   POST /api/processes/query    -> {"include_gpu": bool}
 *   POST /api/processes/kill     -> {"pid": n, "confirm": true}
 *   POST /api/processes/priority -> {"pid": n, "priority": "allowlist"}
 *   POST /api/processes/location -> {"pid": n}
 *
 * Integração com o shell (A3): CP.registerPage({ id, titulo, tituloKey, icone,
 * render }) e devolve a função de limpeza no render. Também expõe
 * window.CarbonPages.startup com mount/unmount para compatibilidade.
 *
 * Nada é inventado: campo ausente vira "Não disponível". Desativar a
 * inicialização nunca remove o programa; encerrar processo exige confirmação
 * e processos críticos do Windows são protegidos pelo backend.
 */
(function () {
  "use strict";

  const CP = (window.CP = window.CP || {});
  const PAGE_ID = "startup";
  const PAGE_TITLE = "Inicialização e Processos";

  const API = {
    startup: "/api/startup",
    startupDisable: "/api/startup/disable",
    startupEnable: "/api/startup/enable",
    startupBackups: "/api/startup/backups",
    processes: "/api/processes",
    processesQuery: "/api/processes/query",
    processesKill: "/api/processes/kill",
    processesPriority: "/api/processes/priority",
    processesLocation: "/api/processes/location",
  };

  const PRIORITIES = [
    ["idle", "Ociosa"],
    ["below_normal", "Abaixo do normal"],
    ["normal", "Normal"],
    ["above_normal", "Acima do normal"],
    ["high", "Alta"],
  ];

  const STRINGS = {
    "startup.title": "Inicialização e Processos",
    "startup.subtitle": "Controle o que abre com o Windows e o que está rodando agora.",
    "startup.tab.startup": "Inicialização",
    "startup.tab.processes": "Processos",
    "startup.refresh": "Atualizar",
    "startup.col.name": "Item",
    "startup.col.source": "Origem",
    "startup.col.command": "Comando",
    "startup.col.impact": "Impacto estimado",
    "startup.col.status": "Status",
    "startup.col.action": "Ação",
    "startup.note": "Desativar apenas impede a abertura automática. Nenhum programa é removido ou desinstalado.",
    "startup.backups.title": "Backups de inicialização",
    "startup.proc.filter": "Filtrar por nome, caminho, editor ou PID",
    "startup.proc.gpu": "Incluir GPU (mais lento)",
    "startup.proc.auto": "Atualizar a cada 10 s",
    "startup.proc.col.name": "Nome",
    "startup.proc.col.publisher": "Editor",
    "startup.proc.col.state": "Estado",
    "startup.proc.col.priority": "Prioridade",
    "startup.proc.col.path": "Caminho",
    "startup.proc.note": "Processos críticos do Windows são protegidos: não podem ser encerrados nem ter a prioridade alterada.",
    "startup.proc.confirmKill":
      "Encerrar {name} (PID {pid})?\n\nTrabalho não salvo será perdido. Processos críticos do Windows são protegidos pelo Carbon Pulse.",
  };

  const state = {
    tab: "startup",
    startup: null,
    backups: null,
    processes: null,
    procSort: "ram",
    procOrder: "desc",
    procFilter: "",
    procMax: { ram: 0, cpu: 0 },
    includeGpu: false,
    busyStartup: false,
    busyProcesses: false,
    busyStartupAction: false,
  };

  let rootEl = null;
  let clickHandler = null;
  let changeHandler = null;
  let inputHandler = null;
  let autoTimer = null;
  let toastTimer = null;
  let filterTimer = null;

  // -------------------------------------------------------------------------
  // Utilidades
  // -------------------------------------------------------------------------
  function registerStrings() {
    if (CP.i18n && typeof CP.i18n.add === "function") CP.i18n.add("pt-BR", STRINGS);
  }

  function t(key, fallback, vars) {
    if (typeof CP.t === "function") {
      const value = CP.t(key, vars);
      if (value && value !== key) return value;
    }
    let text = fallback === undefined ? key : fallback;
    if (vars) {
      for (const name of Object.keys(vars)) {
        text = text.split("{" + name + "}").join(String(vars[name]));
      }
    }
    return text;
  }

  function esc(value) {
    return String(value === null || value === undefined ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function num(value, digits) {
    const parsed = Number(value);
    if (!Number.isFinite(parsed)) return "Não disponível";
    return parsed.toFixed(digits === undefined ? 1 : digits).replace(".", ",");
  }

  function fmtMb(value) {
    if (value === null || value === undefined || !Number.isFinite(Number(value))) return "Não disponível";
    const mb = Number(value);
    if (mb >= 1024) return num(mb / 1024, 2) + " GB";
    return num(mb, mb >= 100 ? 0 : 1) + " MB";
  }

  function fmtDate(iso) {
    if (!iso) return "Não disponível";
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return String(iso);
    try {
      return new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short" }).format(date);
    } catch (error) {
      return date.toLocaleString();
    }
  }

  function shorten(text, max) {
    const limit = max || 90;
    const value = String(text === null || text === undefined ? "" : text);
    return value.length > limit ? value.slice(0, limit - 1) + "…" : value;
  }

  function $(selector) {
    return rootEl ? rootEl.querySelector(selector) : null;
  }

  function $all(selector) {
    return rootEl ? Array.from(rootEl.querySelectorAll(selector)) : [];
  }

  function apiCall(path, payload) {
    if (typeof CP.api === "function") {
      return CP.api(path, payload === undefined ? {} : { method: "POST", body: payload });
    }
    const init =
      payload === undefined
        ? { method: "GET", headers: { Accept: "application/json" } }
        : {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "X-Carbon": "1",
              Accept: "application/json",
            },
            body: JSON.stringify(payload),
          };
    return fetch(path, init).then((response) =>
      response.text().then((text) => {
        let data = null;
        try {
          data = text ? JSON.parse(text) : null;
        } catch (error) {
          data = null;
        }
        if (!response.ok) throw new Error((data && data.message) || "HTTP " + response.status);
        return data || { ok: false, message: "Resposta vazia do servidor." };
      })
    );
  }

  function toast(message, kind) {
    const el = $("#cp-toast");
    if (!el) return;
    el.textContent = String(message || "");
    el.className = "cp-toast is-visible is-" + (kind || "info");
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      toastTimer = null;
      el.className = "cp-toast";
    }, 4500);
  }

  // -------------------------------------------------------------------------
  // Modelo da página
  // -------------------------------------------------------------------------
  function template() {
    return (
      '<div class="cp-startup">' +
      '<header class="cp-head">' +
      '<div class="cp-head-text">' +
      '<h2 data-i18n="startup.title">' + esc(t("startup.title", PAGE_TITLE)) + "</h2>" +
      '<p class="cp-sub" data-i18n="startup.subtitle">' + esc(t("startup.subtitle", "Controle o que abre com o Windows e o que está rodando agora.")) + "</p>" +
      "</div>" +
      '<div class="cp-tabs" role="tablist">' +
      '<button class="cp-tab is-active" data-tab="startup" role="tab" aria-selected="true">' +
      '<span data-i18n="startup.tab.startup">Inicialização</span>' +
      '<span class="cp-badge" id="cp-startup-count">–</span>' +
      "</button>" +
      '<button class="cp-tab" data-tab="processes" role="tab" aria-selected="false">' +
      '<span data-i18n="startup.tab.processes">Processos</span>' +
      '<span class="cp-badge" id="cp-process-count">–</span>' +
      "</button>" +
      "</div>" +
      "</header>" +

      '<section class="cp-panel" data-panel="startup">' +
      '<div class="cp-toolbar">' +
      '<button class="cp-btn" id="cp-startup-refresh" data-action="refresh-startup" data-i18n="startup.refresh">Atualizar</button>' +
      '<span class="cp-hint" id="cp-startup-summary">Carregando…</span>' +
      "</div>" +
      '<div class="cp-warnings" id="cp-startup-warnings"></div>' +
      '<div class="cp-table-wrap">' +
      '<table class="cp-table"><thead><tr>' +
      '<th data-i18n="startup.col.name">Item</th>' +
      '<th data-i18n="startup.col.source">Origem</th>' +
      '<th data-i18n="startup.col.command">Comando</th>' +
      '<th data-i18n="startup.col.impact">Impacto estimado</th>' +
      '<th data-i18n="startup.col.status">Status</th>' +
      '<th data-i18n="startup.col.action">Ação</th>' +
      "</tr></thead>" +
      '<tbody id="cp-startup-rows"><tr><td colspan="6" class="cp-empty">Carregando…</td></tr></tbody>' +
      "</table></div>" +
      '<div class="cp-note" data-i18n="startup.note">Desativar apenas impede a abertura automática. Nenhum programa é removido ou desinstalado.</div>' +
      '<details class="cp-details"><summary data-i18n="startup.backups.title">Backups de inicialização</summary>' +
      '<div id="cp-backups"><p class="cp-muted">Carregando…</p></div></details>' +
      "</section>" +

      '<section class="cp-panel is-hidden" data-panel="processes">' +
      '<div class="cp-toolbar cp-toolbar-wrap">' +
      '<input id="cp-proc-filter" class="cp-input" type="search" placeholder="Filtrar por nome, caminho, editor ou PID" data-i18n-placeholder="startup.proc.filter" />' +
      '<select id="cp-proc-sort" class="cp-select" title="Ordenar por">' +
      '<option value="ram">RAM</option><option value="cpu">CPU</option><option value="gpu">GPU</option>' +
      '<option value="name">Nome</option><option value="pid">PID</option><option value="path">Caminho</option><option value="publisher">Editor</option>' +
      "</select>" +
      '<select id="cp-proc-order" class="cp-select" title="Ordem">' +
      '<option value="desc">Maior → menor</option><option value="asc">Menor → maior</option>' +
      "</select>" +
      '<label class="cp-check" title="Consulta os contadores de GPU (mais lento)">' +
      '<input type="checkbox" id="cp-proc-gpu" />' +
      '<span data-i18n="startup.proc.gpu">Incluir GPU (mais lento)</span></label>' +
      '<label class="cp-check">' +
      '<input type="checkbox" id="cp-proc-auto" />' +
      '<span data-i18n="startup.proc.auto">Atualizar a cada 10 s</span></label>' +
      '<button class="cp-btn" id="cp-proc-refresh" data-action="refresh-processes" data-i18n="startup.refresh">Atualizar</button>' +
      '<span class="cp-hint" id="cp-proc-summary">Carregando…</span>' +
      "</div>" +
      '<div class="cp-table-wrap">' +
      '<table class="cp-table cp-table-proc"><thead><tr>' +
      '<th data-i18n="startup.proc.col.name">Nome</th><th>PID</th><th>RAM</th><th>CPU</th><th>GPU</th>' +
      '<th data-i18n="startup.proc.col.publisher">Editor</th>' +
      '<th data-i18n="startup.proc.col.state">Estado</th>' +
      '<th data-i18n="startup.proc.col.priority">Prioridade</th>' +
      '<th data-i18n="startup.proc.col.path">Caminho</th>' +
      '<th data-i18n="startup.col.action">Ação</th>' +
      "</tr></thead>" +
      '<tbody id="cp-proc-rows"><tr><td colspan="10" class="cp-empty">Carregando…</td></tr></tbody>' +
      "</table></div>" +
      '<div class="cp-note" data-i18n="startup.proc.note">Processos críticos do Windows são protegidos: não podem ser encerrados nem ter a prioridade alterada.</div>' +
      "</section>" +

      '<div class="cp-toast" id="cp-toast" role="status" aria-live="polite"></div>' +
      "</div>"
    );
  }

  // -------------------------------------------------------------------------
  // Inicialização
  // -------------------------------------------------------------------------
  function kindLabel(kind) {
    if (kind === "registry") return "Registro";
    if (kind === "folder") return "Pasta Inicialização";
    if (kind === "task") return "Tarefa agendada";
    return kind || "?";
  }

  function startupRow(item) {
    const impact = item.impact || {};
    const level = impact.level || "Não disponível";
    const impactClass =
      level === "Alto" ? "is-high" : level === "Médio" ? "is-mid" : level === "Baixo" ? "is-low" : "is-na";
    const reasons = (impact.reasons || []).join(" • ");
    const size =
      impact.exe_size_mb !== null && impact.exe_size_mb !== undefined ? num(impact.exe_size_mb, 2) + " MB" : "";
    const running =
      impact.running === true
        ? '<span class="cp-pill is-live" title="Há um processo com o mesmo nome em execução">Em execução</span>'
        : impact.running === false
          ? '<span class="cp-pill is-off">Parado</span>'
          : "";
    const status = item.enabled
      ? '<span class="cp-status is-on" title="Abre junto com o Windows">Ativo</span>'
      : '<span class="cp-status is-off" title="Não abre com o Windows">Desativado</span>';
    let action;
    if (item.enabled) {
      action = '<button class="cp-btn cp-btn-sm cp-btn-danger" data-action="disable-startup" data-id="' + esc(item.id) + '">Desativar</button>';
    } else if (item.backup_id) {
      action = '<button class="cp-btn cp-btn-sm" data-action="enable-startup" data-backup="' + esc(item.backup_id) + '">Reativar</button>';
    } else {
      action = '<span class="cp-muted cp-small">Sem backup</span>';
    }
    return (
      '<tr class="' + (item.enabled ? "is-enabled" : "is-disabled") + '">' +
      "<td><div class=\"cp-name\">" + esc(item.name) + "</div>" +
      '<div class="cp-muted cp-small">' + esc(kindLabel(item.kind)) + (item.virtual ? " • desativado com backup" : "") + "</div></td>" +
      '<td class="cp-muted">' + esc(item.source || "?") + "</td>" +
      '<td><code class="cp-cmd" title="' + esc(item.command) + '">' + esc(shorten(item.command, 80)) + "</code></td>" +
      "<td><span class=\"cp-impact " + impactClass + '" title="' + esc(reasons) + '">' + esc(level) + "</span>" +
      (size ? '<div class="cp-muted cp-small">' + esc(size) + "</div>" : "") + "</td>" +
      '<td><div class="cp-status-cell">' + status + running + "</div></td>" +
      '<td class="cp-actions">' + action + "</td>" +
      "</tr>"
    );
  }

  function renderStartup(data) {
    const items = (data && data.items) || [];
    const count = $("#cp-startup-count");
    if (count) count.textContent = String(items.length);
    const summary = $("#cp-startup-summary");
    if (summary && data && data.summary) {
      const s = data.summary;
      summary.textContent =
        s.total + " itens • " + s.enabled + " ativos • " + s.disabled + " desativados • " + s.high_impact + " de impacto alto";
    }
    const warnings = $("#cp-startup-warnings");
    if (warnings) {
      const list = (data && data.warnings) || [];
      warnings.innerHTML = list
        .map(function (warning) {
          return '<div class="cp-warn-line">' + esc(warning) + "</div>";
        })
        .join("");
      warnings.classList.toggle("is-hidden", list.length === 0);
    }
    const rows = $("#cp-startup-rows");
    if (!rows) return;
    if (!items.length) {
      rows.innerHTML = '<tr><td colspan="6" class="cp-empty">Nenhuma entrada de inicialização encontrada.</td></tr>';
      return;
    }
    rows.innerHTML = items.map(startupRow).join("");
  }

  function renderBackups(data) {
    const box = $("#cp-backups");
    if (!box) return;
    const items = (data && data.items) || [];
    if (!items.length) {
      box.innerHTML = '<p class="cp-muted">Nenhum backup de inicialização ainda.</p>';
      return;
    }
    box.innerHTML =
      '<ul class="cp-backup-list">' +
      items
        .map(function (backup) {
          return (
            "<li>" +
            '<div class="cp-backup-info"><strong>' + esc(backup.item_name || "?") + "</strong>" +
            '<div class="cp-muted cp-small">' + esc(backup.source || "") + " • " + esc(fmtDate(backup.created_at)) +
            (backup.restored_at ? " • reativado em " + esc(fmtDate(backup.restored_at)) : "") + "</div></div>" +
            '<span class="cp-pill ' + (backup.status === "restored" ? "is-ok" : "is-warn") + '">' +
            (backup.status === "restored" ? "Reativado" : "Desativado") + "</span>" +
            (backup.status !== "restored"
              ? '<button class="cp-btn cp-btn-sm" data-action="enable-startup" data-backup="' + esc(backup.id) + '">Reativar</button>'
              : "") +
            "</li>"
          );
        })
        .join("") +
      "</ul>";
  }

  function loadStartup() {
    if (state.busyStartup) return Promise.resolve();
    state.busyStartup = true;
    const refresh = $("#cp-startup-refresh");
    if (refresh) refresh.disabled = true;
    return Promise.all([apiCall(API.startup), apiCall(API.startupBackups)])
      .then(function (results) {
        state.startup = results[0];
        state.backups = results[1];
        renderStartup(results[0]);
        renderBackups(results[1]);
      })
      .catch(function (error) {
        toast(error.message || String(error), "error");
        const rows = $("#cp-startup-rows");
        if (rows) rows.innerHTML = '<tr><td colspan="6" class="cp-empty">Falha ao carregar a inicialização.</td></tr>';
      })
      .then(function () {
        state.busyStartup = false;
        if (refresh) refresh.disabled = false;
      });
  }

  function disableStartup(itemId, button) {
    if (!itemId || state.busyStartupAction) return Promise.resolve();
    state.busyStartupAction = true;
    if (button) button.disabled = true;
    return apiCall(API.startupDisable, { id: itemId })
      .then(function (result) {
        toast(result.message, result.ok ? "ok" : "error");
        return loadStartup();
      })
      .catch(function (error) {
        toast(error.message || String(error), "error");
      })
      .then(function () {
        state.busyStartupAction = false;
        if (button && button.isConnected) button.disabled = false;
      });
  }

  function enableStartup(backupId, button) {
    if (!backupId || state.busyStartupAction) return Promise.resolve();
    state.busyStartupAction = true;
    if (button) button.disabled = true;
    return apiCall(API.startupEnable, { backup_id: backupId })
      .then(function (result) {
        toast(result.message, result.ok ? "ok" : "error");
        return loadStartup();
      })
      .catch(function (error) {
        toast(error.message || String(error), "error");
      })
      .then(function () {
        state.busyStartupAction = false;
        if (button && button.isConnected) button.disabled = false;
      });
  }

  // -------------------------------------------------------------------------
  // Processos
  // -------------------------------------------------------------------------
  function priorityOptions(current, currentLabel) {
    const options = PRIORITIES.map(function (pair) {
      const key = pair[0];
      const label = pair[1];
      return '<option value="' + key + '"' + (key === current ? " selected" : "") + ">" + label + "</option>";
    });
    const known = PRIORITIES.some(function (pair) {
      return pair[0] === current;
    });
    if (!known) {
      options.unshift('<option value="" selected disabled>' + esc(currentLabel || "Prioridade atual") + "</option>");
    }
    return options.join("");
  }

  function gpuText(process) {
    if (!process.gpu) return '<span class="cp-muted" title="Marque \'Incluir GPU\' para consultar">Não consultado</span>';
    const parts = [];
    if (process.gpu.util_pct !== null && process.gpu.util_pct !== undefined) parts.push(num(process.gpu.util_pct, 1) + "%");
    if (process.gpu.vram_mb !== null && process.gpu.vram_mb !== undefined) parts.push(num(process.gpu.vram_mb, 0) + " MB");
    return parts.length ? esc(parts.join(" • ")) : '<span class="cp-muted">Não disponível</span>';
  }

  function metricHtml(text, value, max, kind) {
    const numeric = Number(value);
    const top = Number(max);
    const fraction =
      value === null || value === undefined || !Number.isFinite(numeric) || !Number.isFinite(top) || top <= 0
        ? null
        : Math.max(0, Math.min(1, numeric / top));
    return (
      '<span class="cp-metric">' +
      text +
      (fraction === null
        ? ""
        : '<span class="cp-meter cp-meter--' + kind + '" role="img" aria-label="' +
          Math.round(fraction * 100) + '% do maior valor da lista"><i style="transform: scaleX(' +
          fraction.toFixed(4) + ')"></i></span>') +
      "</span>"
    );
  }

  function processRow(process) {
    const max = state.procMax || { ram: 0, cpu: 0 };
    const ramText =
      process.ram_mb === null || process.ram_mb === undefined
        ? '<span class="cp-muted">Não disponível</span>'
        : fmtMb(process.ram_mb);
    const cpuText =
      process.cpu_pct === null || process.cpu_pct === undefined
        ? '<span class="cp-muted">Não disponível</span>'
        : num(process.cpu_pct, 1) + "%";
    const heavy = process.heavy
      ? '<span class="cp-pill is-warn" title="' + esc((process.heavy_reasons || []).join(" • ")) + '">Pesado</span>'
      : "";
    const actions = process.protected
      ? '<span class="cp-lock" title="Processo crítico protegido">🔒 Protegido</span>'
      : '<button class="cp-btn cp-btn-sm" data-action="locate" data-pid="' + process.pid + '" title="Abrir localização">📁</button>' +
        '<select class="cp-select cp-select-sm" data-action="priority" data-pid="' + process.pid + '" title="Prioridade">' +
        priorityOptions(process.priority_key, process.priority) +
        "</select>" +
        '<button class="cp-btn cp-btn-sm cp-btn-danger" data-action="kill" data-pid="' + process.pid + '" data-name="' + esc(process.name) + '">Encerrar</button>';
    return (
      '<tr class="' + (process.heavy ? "is-heavy" : "") + '">' +
      '<td><span class="cp-proc-name">' + esc(process.name) + "</span> " + heavy + "</td>" +
      '<td class="cp-num cp-pid">' + process.pid + "</td>" +
      '<td class="cp-num">' + metricHtml(ramText, process.ram_mb, max.ram, "ram") + "</td>" +
      '<td class="cp-num">' + metricHtml(cpuText, process.cpu_pct, max.cpu, "cpu") + "</td>" +
      '<td class="cp-num">' + gpuText(process) + "</td>" +
      "<td>" + esc(process.publisher || "Não disponível") + "</td>" +
      '<td><span class="cp-state">' + esc(process.state || "Não disponível") + "</span></td>" +
      "<td>" + esc(process.priority || "Não disponível") + "</td>" +
      '<td><code class="cp-path" title="' + esc(process.path || "") + '">' + esc(process.path || "Não disponível") + "</code></td>" +
      '<td class="cp-actions">' + actions + "</td>" +
      "</tr>"
    );
  }

  function processSortValue(process, key) {
    if (key === "ram") return process.ram_mb;
    if (key === "cpu") return process.cpu_pct;
    if (key === "gpu") {
      if (!process.gpu) return null;
      return process.gpu.util_pct !== null && process.gpu.util_pct !== undefined
        ? process.gpu.util_pct
        : process.gpu.vram_mb;
    }
    if (["name", "path", "publisher", "state", "priority"].indexOf(key) !== -1) {
      return String(process[key] || "").toLowerCase();
    }
    return process[key];
  }

  function visibleProcesses(items) {
    let list = Array.isArray(items) ? items.slice() : [];
    const needle = state.procFilter.trim().toLowerCase();
    if (needle) {
      list = list.filter(function (process) {
        return [process.name, process.path, process.publisher, String(process.pid)].some(function (value) {
          return String(value || "").toLowerCase().indexOf(needle) !== -1;
        });
      });
    }
    const key = state.procSort;
    const direction = state.procOrder === "desc" ? -1 : 1;
    const present = [];
    const missing = [];
    for (const process of list) {
      const value = processSortValue(process, key);
      (value === null || value === undefined ? missing : present).push(process);
    }
    present.sort(function (a, b) {
      const va = processSortValue(a, key);
      const vb = processSortValue(b, key);
      if (typeof va === "number" && typeof vb === "number") return (va - vb) * direction;
      return String(va).localeCompare(String(vb), "pt-BR") * direction;
    });
    return present.concat(missing);
  }

  function renderProcesses(data) {
    const items = (data && data.items) || [];
    const visible = visibleProcesses(items);
    state.procMax = {
      ram: visible.reduce(function (maior, process) {
        const valor = Number(process.ram_mb);
        return Number.isFinite(valor) ? Math.max(maior, valor) : maior;
      }, 0),
      cpu: visible.reduce(function (maior, process) {
        const valor = Number(process.cpu_pct);
        return Number.isFinite(valor) ? Math.max(maior, valor) : maior;
      }, 0),
    };
    const count = $("#cp-process-count");
    if (count) count.textContent = String(items.length);
    const summary = $("#cp-proc-summary");
    if (summary) {
      const ram = visible.reduce(function (total, process) {
        return total + (process.ram_mb || 0);
      }, 0);
      const cpu = visible.reduce(function (total, process) {
        return total + (process.cpu_pct || 0);
      }, 0);
      const heavy = visible.filter(function (process) {
        return process.heavy;
      }).length;
      summary.textContent =
        visible.length + " de " + items.length + " processos • " + fmtMb(ram) + " de RAM • " + num(cpu, 1) + "% de CPU • " + heavy + " pesado(s)";
    }
    const rows = $("#cp-proc-rows");
    if (!rows) return;
    if (!visible.length) {
      rows.innerHTML = '<tr><td colspan="10" class="cp-empty">Nenhum processo corresponde ao filtro.</td></tr>';
      return;
    }
    rows.innerHTML = visible.map(processRow).join("");
  }

  function loadProcesses() {
    if (state.busyProcesses) return Promise.resolve();
    state.busyProcesses = true;
    const refresh = $("#cp-proc-refresh");
    if (refresh) refresh.disabled = true;
    const request = state.includeGpu
      ? apiCall(API.processesQuery, { include_gpu: true })
      : apiCall(API.processes);
    return request
      .then(function (data) {
        if (!data || data.ok === false) throw new Error((data && data.message) || "Falha ao listar processos.");
        state.processes = data;
        renderProcesses(data);
      })
      .catch(function (error) {
        toast(error.message || String(error), "error");
        const rows = $("#cp-proc-rows");
        if (rows) rows.innerHTML = '<tr><td colspan="10" class="cp-empty">Falha ao listar processos.</td></tr>';
      })
      .then(function () {
        state.busyProcesses = false;
        if (refresh) refresh.disabled = false;
      });
  }

  function confirmKill(pid, name) {
    const message = t("startup.proc.confirmKill", STRINGS["startup.proc.confirmKill"], {
      name: name || "processo",
      pid: pid,
    });
    if (!window.confirm(message)) return Promise.resolve();
    return apiCall(API.processesKill, { pid: pid, confirm: true })
      .then(function (result) {
        toast(result.message, result.ok ? "ok" : "error");
        if (result.ok) return loadProcesses();
      })
      .catch(function (error) {
        toast(error.message || String(error), "error");
      });
  }

  function changePriority(pid, priority) {
    if (!priority) return Promise.resolve();
    return apiCall(API.processesPriority, { pid: pid, priority: priority })
      .then(function (result) {
        toast(result.message, result.ok ? "ok" : "error");
        if (result.ok) return loadProcesses();
        renderProcesses(state.processes);
      })
      .catch(function (error) {
        toast(error.message || String(error), "error");
      });
  }

  function openLocation(pid) {
    return apiCall(API.processesLocation, { pid: pid })
      .then(function (result) {
        toast(result.message, result.ok ? "ok" : "error");
      })
      .catch(function (error) {
        toast(error.message || String(error), "error");
      });
  }

  // -------------------------------------------------------------------------
  // Abas, eventos e ciclo de vida
  // -------------------------------------------------------------------------
  function selectTab(tab) {
    state.tab = tab;
    $all("[data-tab]").forEach(function (button) {
      const active = button.dataset.tab === tab;
      button.classList.toggle("is-active", active);
      button.setAttribute("aria-selected", String(active));
    });
    $all("[data-panel]").forEach(function (panel) {
      panel.classList.toggle("is-hidden", panel.dataset.panel !== tab);
    });
    if (tab === "processes" && !state.processes) loadProcesses();
  }

  function setAutoRefresh(enabled) {
    if (autoTimer) {
      clearInterval(autoTimer);
      autoTimer = null;
    }
    if (!enabled) return;
    autoTimer = setInterval(function () {
      if (document.hidden || state.tab !== "processes" || state.busyProcesses) return;
      loadProcesses();
    }, 10000);
  }

  function onClick(event) {
    const tab = event.target.closest("[data-tab]");
    if (tab) {
      selectTab(tab.dataset.tab);
      return;
    }
    const button = event.target.closest("button[data-action]");
    if (!button) return;
    const action = button.dataset.action;
    if (action === "refresh-startup") loadStartup();
    else if (action === "refresh-processes") loadProcesses();
    else if (action === "disable-startup") disableStartup(button.dataset.id, button);
    else if (action === "enable-startup") enableStartup(button.dataset.backup, button);
    else if (action === "locate") openLocation(Number(button.dataset.pid));
    else if (action === "kill") confirmKill(Number(button.dataset.pid), button.dataset.name || "");
  }

  function onChange(event) {
    const target = event.target;
    if (target.id === "cp-proc-sort") {
      state.procSort = target.value;
      renderProcesses(state.processes);
    } else if (target.id === "cp-proc-order") {
      state.procOrder = target.value;
      renderProcesses(state.processes);
    } else if (target.id === "cp-proc-gpu") {
      state.includeGpu = target.checked;
      loadProcesses();
    } else if (target.id === "cp-proc-auto") {
      setAutoRefresh(target.checked);
    } else if (target.matches('select[data-action="priority"]')) {
      changePriority(Number(target.dataset.pid), target.value);
    }
  }

  function onInput(event) {
    if (event.target.id !== "cp-proc-filter") return;
    state.procFilter = event.target.value;
    if (filterTimer) clearTimeout(filterTimer);
    filterTimer = setTimeout(function () {
      filterTimer = null;
      renderProcesses(state.processes);
    }, 120);
  }

  function bindEvents(host) {
    clickHandler = onClick;
    changeHandler = onChange;
    inputHandler = onInput;
    host.addEventListener("click", clickHandler);
    host.addEventListener("change", changeHandler);
    host.addEventListener("input", inputHandler);
  }

  function cleanup() {
    if (autoTimer) {
      clearInterval(autoTimer);
      autoTimer = null;
    }
    if (toastTimer) {
      clearTimeout(toastTimer);
      toastTimer = null;
    }
    if (filterTimer) {
      clearTimeout(filterTimer);
      filterTimer = null;
    }
    if (rootEl) {
      if (clickHandler) rootEl.removeEventListener("click", clickHandler);
      if (changeHandler) rootEl.removeEventListener("change", changeHandler);
      if (inputHandler) rootEl.removeEventListener("input", inputHandler);
    }
    rootEl = null;
    clickHandler = null;
    changeHandler = null;
    inputHandler = null;
    state.tab = "startup";
    state.startup = null;
    state.backups = null;
    state.processes = null;
    state.procFilter = "";
    state.procSort = "ram";
    state.procOrder = "desc";
    state.procMax = { ram: 0, cpu: 0 };
    state.includeGpu = false;
  }

  function render(host) {
    if (!host) throw new Error("render: elemento host ausente");
    rootEl = host;
    ensureStyles();
    host.innerHTML = template();
    bindEvents(host);
    Promise.allSettled([loadStartup(), loadProcesses()]);
    return cleanup;
  }

  // -------------------------------------------------------------------------
  // Registro no shell + compatibilidade
  // -------------------------------------------------------------------------
  const page = {
    id: PAGE_ID,
    titulo: PAGE_TITLE,
    tituloKey: "startup.title",
    icone: "⚙",
    render: render,
  };

  registerStrings();
  if (typeof CP.registerPage === "function") CP.registerPage(page);

  let activeCleanup = null;
  window.CarbonPages = window.CarbonPages || {};
  window.CarbonPages.startup = {
    id: PAGE_ID,
    title: PAGE_TITLE,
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
    },
  };

  // -------------------------------------------------------------------------
  // Estilos escopados (tema Blood Carbon com fallback)
  // -------------------------------------------------------------------------
  function ensureStyles() {
    if (typeof document === "undefined" || document.getElementById("cp-startup-page-styles")) return;
    const style = document.createElement("style");
    style.id = "cp-startup-page-styles";
    style.textContent = `
.cp-startup {
  --cp-bg: var(--color-bg, #060607);
  --cp-panel: var(--color-panel, #101013);
  --cp-panel-2: var(--color-panel-2, #17171b);
  --cp-border: var(--color-border, #2a2a31);
  --cp-text: var(--color-text, #ececf0);
  --cp-muted: var(--color-muted, #9a9aa4);
  --cp-accent: var(--color-accent, #d61f31);
  --cp-accent-2: var(--color-accent-2, #ff3347);
  --cp-metal: var(--color-metal, #8b8f98);
  --cp-ok: #3ecf7a;
  --cp-warn: #f0ad3d;
  --cp-danger: #ff2d3d;
  color: var(--cp-text);
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-height: 100%;
  padding: 4px 2px 18px;
}
.cp-startup .cp-head { display: flex; align-items: flex-end; justify-content: space-between; gap: 14px; flex-wrap: wrap; }
.cp-startup h2 { margin: 0; font-size: 1.35rem; letter-spacing: .02em; }
.cp-startup .cp-sub { margin: 4px 0 0; color: var(--cp-muted); font-size: .88rem; }
.cp-startup .cp-tabs { display: inline-flex; gap: 6px; padding: 4px; background: var(--cp-panel); border: 1px solid var(--cp-border); border-radius: 10px; }
.cp-startup .cp-tab { display: inline-flex; align-items: center; gap: 8px; padding: 8px 14px; background: transparent; color: var(--cp-muted); border: 0; border-radius: 7px; cursor: pointer; font: inherit; font-size: .9rem; transition: transform .15s ease, opacity .15s ease; }
.cp-startup .cp-tab:hover { color: var(--cp-text); transform: translateY(-1px); }
.cp-startup .cp-tab.is-active { background: linear-gradient(180deg, rgba(214, 31, 49, .22), rgba(214, 31, 49, .08)); color: var(--cp-text); box-shadow: inset 0 0 0 1px rgba(255, 51, 71, .35); }
.cp-startup .cp-badge { min-width: 22px; padding: 1px 7px; border-radius: 999px; background: rgba(255, 255, 255, .06); color: var(--cp-muted); font-size: .72rem; text-align: center; font-variant-numeric: tabular-nums; }
.cp-startup .cp-tab.is-active .cp-badge { background: var(--cp-accent); color: #fff; }
.cp-startup .cp-panel { background: var(--cp-panel); border: 1px solid var(--cp-border); border-radius: 12px; padding: 14px; display: flex; flex-direction: column; gap: 12px; animation: cp-panel-in .24s ease both; }
@keyframes cp-panel-in { from { opacity: 0; transform: translateY(5px); } }
.cp-startup .is-hidden { display: none !important; }
.cp-startup .cp-toolbar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.cp-startup .cp-hint { color: var(--cp-muted); font-size: .82rem; margin-left: auto; font-variant-numeric: tabular-nums; }
.cp-startup .cp-btn { padding: 7px 12px; background: var(--cp-panel-2); color: var(--cp-text); border: 1px solid var(--cp-border); border-radius: 7px; cursor: pointer; font: inherit; font-size: .82rem; transition: transform .15s ease, opacity .15s ease; }
.cp-startup .cp-btn:hover { transform: translateY(-1px); }
.cp-startup .cp-btn:active { transform: translateY(0); }
.cp-startup .cp-btn:disabled { opacity: .5; cursor: wait; transform: none; }
.cp-startup .cp-btn-danger { border-color: rgba(255, 45, 61, .45); color: #ff8f99; }
.cp-startup .cp-btn-danger:hover { background: rgba(255, 45, 61, .14); border-color: var(--cp-danger); }
.cp-startup .cp-btn-sm { padding: 4px 8px; font-size: .75rem; }
.cp-startup .cp-input, .cp-startup .cp-select { padding: 7px 9px; background: var(--cp-bg); color: var(--cp-text); border: 1px solid var(--cp-border); border-radius: 7px; font: inherit; font-size: .82rem; }
.cp-startup .cp-input:focus-visible, .cp-startup .cp-select:focus-visible { outline: 2px solid var(--cp-accent-2); outline-offset: 1px; }
.cp-startup .cp-input { min-width: 240px; flex: 1 1 240px; }
.cp-startup .cp-select-sm { max-width: 132px; padding: 4px 6px; font-size: .72rem; }
.cp-startup .cp-check { display: inline-flex; align-items: center; gap: 6px; color: var(--cp-muted); font-size: .8rem; cursor: pointer; }
.cp-startup .cp-check input { accent-color: var(--cp-accent); }
.cp-startup .cp-table-wrap { overflow: auto; max-height: 58vh; border: 1px solid var(--cp-border); border-radius: 9px; }
.cp-startup .cp-table { width: 100%; border-collapse: collapse; font-size: .8rem; }
.cp-startup .cp-table th { position: sticky; top: 0; z-index: 1; background: var(--cp-panel-2); color: var(--cp-metal); font-weight: 600; text-align: left; padding: 9px 10px; border-bottom: 1px solid var(--cp-border); white-space: nowrap; font-size: .72rem; text-transform: uppercase; letter-spacing: .06em; }
.cp-startup .cp-table td { padding: 9px 10px; border-bottom: 1px solid rgba(255, 255, 255, .045); vertical-align: middle; }
.cp-startup .cp-table tbody tr:nth-child(even) { background: rgba(255, 255, 255, .014); }
.cp-startup .cp-table tbody tr:hover { background: rgba(255, 255, 255, .035); }
.cp-startup .cp-table tbody tr:last-child td { border-bottom: 0; }
.cp-startup .cp-table tr.is-enabled td:first-child { box-shadow: inset 3px 0 0 rgba(62, 207, 122, .35); }
.cp-startup .cp-table tr.is-disabled { background: rgba(240, 173, 61, .03); }
.cp-startup .cp-table tbody tr.is-disabled:hover { background: rgba(240, 173, 61, .065); }
.cp-startup .cp-table tr.is-disabled td:first-child { box-shadow: inset 3px 0 0 rgba(240, 173, 61, .55); }
.cp-startup .cp-table tr.is-disabled .cp-name,
.cp-startup .cp-table tr.is-disabled .cp-cmd,
.cp-startup .cp-table tr.is-disabled .cp-path { opacity: .55; }
.cp-startup .cp-table tr.is-heavy td:first-child { box-shadow: inset 3px 0 0 var(--cp-warn); }
.cp-startup .cp-status-cell { display: flex; align-items: center; gap: 5px; flex-wrap: wrap; }
.cp-startup .cp-status { display: inline-flex; align-items: center; gap: 6px; padding: 3px 10px; border-radius: 999px; border: 1px solid transparent; font-size: .72rem; font-weight: 700; white-space: nowrap; }
.cp-startup .cp-status::before { content: ""; width: 7px; height: 7px; border-radius: 50%; background: currentColor; }
.cp-startup .cp-status.is-on { color: var(--cp-ok); background: rgba(62, 207, 122, .1); border-color: rgba(62, 207, 122, .4); }
.cp-startup .cp-status.is-off { color: var(--cp-warn); background: rgba(240, 173, 61, .1); border-color: rgba(240, 173, 61, .45); }
.cp-startup .cp-name { font-weight: 600; }
.cp-startup .cp-proc-name { font-weight: 600; }
.cp-startup .cp-small { font-size: .72rem; }
.cp-startup .cp-muted { color: var(--cp-muted); }
.cp-startup .cp-num { font-variant-numeric: tabular-nums; white-space: nowrap; }
.cp-startup .cp-pid { font-family: "Cascadia Mono", Consolas, monospace; font-size: .74rem; color: var(--cp-muted); }
.cp-startup .cp-state { font-size: .74rem; color: var(--cp-metal); }
.cp-startup .cp-cmd, .cp-startup .cp-path { font-family: "Cascadia Mono", Consolas, monospace; font-size: .74rem; color: var(--cp-metal); }
.cp-startup .cp-path { display: inline-block; max-width: 260px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; vertical-align: middle; }
.cp-startup .cp-actions { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.cp-startup .cp-metric { display: inline-grid; gap: 3px; min-width: 78px; }
.cp-startup .cp-meter { display: block; height: 3px; border-radius: 999px; overflow: hidden; background: rgba(255, 255, 255, .08); }
.cp-startup .cp-meter > i { display: block; height: 100%; width: 100%; transform-origin: left center; border-radius: inherit; background: var(--cp-accent-2); transition: transform .2s ease; }
.cp-startup .cp-meter--cpu > i { background: var(--cp-warn); }
.cp-startup .cp-pill { display: inline-block; margin: 1px 0; padding: 2px 8px; border-radius: 999px; font-size: .7rem; font-weight: 600; border: 1px solid transparent; white-space: nowrap; }
.cp-startup .cp-pill.is-ok { color: var(--cp-ok); border-color: rgba(62, 207, 122, .35); background: rgba(62, 207, 122, .08); }
.cp-startup .cp-pill.is-warn { color: var(--cp-warn); border-color: rgba(240, 173, 61, .35); background: rgba(240, 173, 61, .08); }
.cp-startup .cp-pill.is-live { color: #7cc4ff; border-color: rgba(124, 196, 255, .35); background: rgba(124, 196, 255, .08); }
.cp-startup .cp-pill.is-off { color: var(--cp-muted); border-color: var(--cp-border); }
.cp-startup .cp-impact { display: inline-block; padding: 2px 8px; border-radius: 6px; font-size: .72rem; font-weight: 700; border: 1px solid transparent; }
.cp-startup .cp-impact.is-high { color: #ff8f99; border-color: rgba(255, 45, 61, .4); background: rgba(255, 45, 61, .12); }
.cp-startup .cp-impact.is-mid { color: var(--cp-warn); border-color: rgba(240, 173, 61, .4); background: rgba(240, 173, 61, .1); }
.cp-startup .cp-impact.is-low { color: var(--cp-ok); border-color: rgba(62, 207, 122, .35); background: rgba(62, 207, 122, .08); }
.cp-startup .cp-impact.is-na { color: var(--cp-muted); border-color: var(--cp-border); background: rgba(255, 255, 255, .03); }
.cp-startup .cp-lock { color: var(--cp-metal); font-size: .75rem; white-space: nowrap; }
.cp-startup .cp-empty { padding: 22px 12px; text-align: center; color: var(--cp-muted); }
.cp-startup .cp-note { color: var(--cp-muted); font-size: .76rem; }
.cp-startup .cp-warnings { display: flex; flex-direction: column; gap: 4px; }
.cp-startup .cp-warn-line { padding: 6px 9px; border-left: 3px solid var(--cp-warn); background: rgba(240, 173, 61, .07); color: #d9b06b; font-size: .76rem; border-radius: 4px; }
.cp-startup .cp-details { border-top: 1px solid var(--cp-border); padding-top: 10px; }
.cp-startup .cp-details summary { cursor: pointer; color: var(--cp-metal); font-size: .82rem; }
.cp-startup .cp-backup-list { list-style: none; margin: 10px 0 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.cp-startup .cp-backup-list li { display: flex; align-items: center; gap: 10px; padding: 8px 10px; background: var(--cp-panel-2); border: 1px solid var(--cp-border); border-radius: 8px; }
.cp-startup .cp-backup-info { flex: 1; min-width: 0; }
.cp-startup .cp-toast { position: fixed; right: 22px; bottom: 22px; z-index: 60; max-width: min(430px, 80vw); padding: 11px 15px; border-radius: 9px; background: var(--cp-panel-2); border: 1px solid var(--cp-border); color: var(--cp-text); font-size: .82rem; box-shadow: 0 12px 34px rgba(0, 0, 0, .55); opacity: 0; transform: translateY(8px); pointer-events: none; transition: opacity .18s, transform .18s; }
.cp-startup .cp-toast.is-visible { opacity: 1; transform: translateY(0); }
.cp-startup .cp-toast.is-ok { border-color: rgba(62, 207, 122, .55); }
.cp-startup .cp-toast.is-error { border-color: rgba(255, 45, 61, .6); }
@media (max-width: 720px) {
  .cp-startup .cp-table-proc th:nth-child(6), .cp-startup .cp-table-proc td:nth-child(6),
  .cp-startup .cp-table-proc th:nth-child(9), .cp-startup .cp-table-proc td:nth-child(9) { display: none; }
  .cp-startup .cp-input { min-width: 150px; }
}
@media (prefers-reduced-motion: reduce) {
  .cp-startup .cp-panel { animation: none; }
}
body.motion-off .cp-startup *,
body.motion-off .cp-startup *::before,
body.motion-off .cp-startup *::after { animation: none !important; transition: none !important; }
body.motion-reduced .cp-startup .cp-panel { animation-duration: 1ms; }
body.motion-reduced .cp-startup .cp-btn:hover,
body.motion-reduced .cp-startup .cp-tab:hover { transform: none; }
body.super-low-end .cp-startup .cp-panel { animation: none; }
body.super-low-end .cp-startup .cp-toast { box-shadow: none; }
body.super-low-end .cp-startup .cp-btn:hover,
body.super-low-end .cp-startup .cp-tab:hover { transform: none; }
`;
    document.head.appendChild(style);
  }
})();
