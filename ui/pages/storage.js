/* ============================================================
 * CARBON PULSE v0.2 • @estais_bem_morto
 * Página Armazenamento (A5)
 *
 * - Limpeza de disco: análise real, prévia e confirmação explícita
 * - Ferramentas de arquivos: grandes, duplicados, pastas vazias e consumo
 * - Nunca mostra número inventado: campo ausente vira "Não disponível"
 *
 * Integração com o shell (A3): usa CP.registerPage({ id, titulo, icone,
 * render }) e também expõe window.CarbonPages.storage (padrão das páginas).
 * ============================================================ */
(function () {
  "use strict";

  const API = {
    categories: "/api/storage_categories",
    analyze: "/api/storage_analyze",
    clean: "/api/storage_clean",
    large: "/api/storage_files_large",
    duplicates: "/api/storage_files_duplicates",
    empty: "/api/storage_files_empty",
    usage: "/api/storage_files_usage",
  };

  const RISCO_TEXTO = { baixo: "Risco baixo", medio: "Risco médio", alto: "Risco alto" };
  const RISCO_I18N = { baixo: "risk_low", medio: "risk_med", alto: "risk_high" };

  const PT_BR = {
    "storage.total": "Total encontrado",
    "storage.recoverable": "Recuperável",
    "storage.files": "Arquivos",
    "storage.mode": "Modo de acesso",
    "storage.analyze": "Analisar",
    "storage.clean_selected": "Limpar selecionados",
    "storage.preview": "Prévia (nada foi apagado)",
    "storage.confirm_clean": "Confirmar limpeza",
    "storage.clean_done": "Limpeza concluída",
    "storage.tools": "Ferramentas de arquivos",
    "storage.root": "Pasta (vazio = perfil do usuário)",
    "storage.unavailable": "Não disponível",
  };

  const FERRAMENTAS = {
    large: {
      titulo: "Arquivos grandes",
      descricao: "Maiores arquivos de uma pasta, acima do limite em MB.",
      botao: "Procurar grandes",
      parametros: `
        <label class="storage-field">
          <span>Tamanho mínimo (MB)</span>
          <input type="number" min="0" step="10" value="100" data-param="limite_mb">
        </label>`,
    },
    duplicates: {
      titulo: "Duplicados",
      descricao: "Arquivos idênticos: agrupa pelo tamanho e confirma pelo hash do conteúdo.",
      botao: "Procurar duplicados",
      parametros: `
        <label class="storage-field">
          <span>Tamanho mínimo (MB)</span>
          <input type="number" min="0" step="1" value="1" data-param="tamanho_minimo_mb">
        </label>`,
    },
    empty: {
      titulo: "Pastas vazias",
      descricao: "Pastas sem nenhum arquivo nem subpasta com conteúdo.",
      botao: "Procurar vazias",
      parametros: "",
    },
    usage: {
      titulo: "Consumo por categoria",
      descricao: "Espaço ocupado por cada pasta de primeiro nível.",
      botao: "Medir consumo",
      parametros: "",
    },
  };

  const estado = {
    categorias: [],
    analise: null,
    selecionadas: new Set(),
    inicializado: false,
    carregandoCategorias: false,
    admin: null,
    ocupado: false,
    previa: null,
    limpeza: null,
    ferramenta: "large",
    ferramentaResultado: null,
    ferramentaErro: null,
    erro: null,
  };

  // ---------------------------------------------------------- i18n

  function tr(chave, padrao) {
    const i18n = window.CP && window.CP.i18n;
    if (i18n && typeof i18n.t === "function") {
      const valor = i18n.t(chave);
      if (valor && valor !== chave) return valor;
    }
    return padrao || PT_BR[chave] || chave;
  }

  // ---------------------------------------------------------- utilidades

  function esc(valor) {
    return String(valor == null ? "" : valor)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function fmtMb(valor) {
    if (valor == null || Number.isNaN(Number(valor))) return tr("storage.unavailable");
    return Number(valor).toLocaleString("pt-BR", { maximumFractionDigits: 2 }) + " MB";
  }

  function fmtNum(valor) {
    if (valor == null || Number.isNaN(Number(valor))) return tr("storage.unavailable");
    return Number(valor).toLocaleString("pt-BR");
  }

  function riscoBadge(risco) {
    const r = RISCO_TEXTO[risco] ? risco : "medio";
    return `<span class="storage-badge storage-badge--${r}" data-i18n="${RISCO_I18N[r]}">${RISCO_TEXTO[r]}</span>`;
  }

  async function api(url, payload) {
    const opcoes = { method: payload ? "POST" : "GET", headers: {} };
    if (payload) {
      opcoes.headers["Content-Type"] = "application/json";
      opcoes.headers["X-Carbon"] = "1"; // exigido pelo servidor local em POST
      opcoes.body = JSON.stringify(payload);
    }
    const resposta = await fetch(url, opcoes);
    let dados = null;
    try {
      dados = await resposta.json();
    } catch (_erro) {
      dados = null;
    }
    if (!dados || dados.ok === false) {
      throw new Error((dados && dados.message) || `Falha de comunicação (HTTP ${resposta.status}).`);
    }
    return dados;
  }

  // ---------------------------------------------------------- estilo da página

  function injetarEstilo() {
    if (document.getElementById("cp-storage-style")) return;
    const estilo = document.createElement("style");
    estilo.id = "cp-storage-style";
    estilo.textContent = `
      .storage-page { display: grid; gap: 16px; }
      .storage-page .stats-grid { margin: 0; }

      /* ---------- cartões de categoria ---------- */
      .storage-cats { display: grid; gap: 8px; }
      .storage-cat {
        display: flex; gap: 11px; align-items: flex-start; padding: 12px 14px;
        border: 1px solid var(--line); border-radius: var(--radius-sm);
        background: linear-gradient(180deg, rgba(255, 255, 255, .02), transparent 55%), var(--panel);
        cursor: pointer;
        transition: transform var(--dur-fast) var(--ease), opacity var(--dur-fast) var(--ease);
      }
      .storage-cat:hover { transform: translateY(-1px); }
      .storage-cat.is-selected {
        border-color: var(--neon);
        background: linear-gradient(180deg, var(--neon-soft), transparent 62%), var(--panel);
      }
      .storage-cat input { margin-top: 3px; accent-color: var(--neon); }
      .storage-cat-body { display: grid; gap: 5px; min-width: 0; flex: 1; }
      .storage-cat-top { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
      .storage-cat-top strong { font-size: 13.5px; letter-spacing: .01em; }
      .storage-cat-size {
        margin-left: auto; color: var(--text); font-size: 13px; font-weight: 700;
        font-variant-numeric: tabular-nums; white-space: nowrap;
      }
      .storage-cat-nums { color: var(--text); font-size: 12.5px; font-variant-numeric: tabular-nums; }
      .storage-cat-desc, .storage-cat-path { color: var(--muted); font-size: 12px; }
      .storage-cat-path { font-family: var(--font-mono); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
      .storage-cat-meter { display: flex; align-items: center; gap: 10px; margin-top: 2px; }
      .storage-cat-bar {
        flex: 1; height: 6px; border-radius: 999px; overflow: hidden;
        background: rgba(255, 255, 255, .07);
      }
      .storage-cat-bar > i {
        display: block; height: 100%; width: 100%; border-radius: inherit;
        transform-origin: left center; background: var(--neon);
        transition: transform var(--dur-slow) var(--ease);
      }
      .storage-cat-bar--baixo > i { background: var(--ok); }
      .storage-cat-bar--medio > i { background: var(--warn); }
      .storage-cat-bar--alto > i { background: var(--danger); }
      .storage-cat-share {
        min-width: 76px; text-align: right; color: var(--muted);
        font-size: 11.5px; font-variant-numeric: tabular-nums;
      }

      /* ---------- selos ---------- */
      .storage-badge {
        padding: 2px 8px; border: 1px solid var(--line); border-radius: 999px;
        font-size: 11px; color: var(--muted); white-space: nowrap;
      }
      .storage-badge--baixo { color: var(--ok); border-color: rgba(57, 217, 138, .35); }
      .storage-badge--medio { color: var(--warn); border-color: rgba(255, 176, 32, .35); }
      .storage-badge--alto { color: var(--danger); border-color: rgba(255, 77, 95, .4); }
      .storage-badge--admin { color: var(--neon); border-color: var(--neon-soft); }

      /* ---------- resumo ---------- */
      .storage-summary {
        display: flex; gap: 18px 26px; flex-wrap: wrap; align-items: baseline;
        padding: 14px 16px; border: 1px solid var(--line); border-radius: var(--radius-sm);
        background: var(--panel); color: var(--muted); font-size: 12.5px;
      }
      .storage-summary--busy { align-items: center; }
      .storage-spinner {
        width: 14px; height: 14px; border-radius: 50%;
        border: 2px solid var(--line-strong); border-top-color: var(--neon);
        animation: storage-spin .8s linear infinite;
      }
      @keyframes storage-spin { to { transform: rotate(360deg); } }
      .storage-kpi { display: grid; gap: 1px; }
      .storage-kpi strong { color: var(--text); font-size: 17px; font-variant-numeric: tabular-nums; }
      .storage-kpi span { font-size: 11.5px; }
      .storage-kpi--small { margin-left: auto; text-align: right; }
      .storage-summary-meter { flex-basis: 100%; display: grid; gap: 5px; }
      .storage-summary-meter-label { display: flex; justify-content: space-between; gap: 10px; font-size: 11.5px; }
      .storage-meter { height: 5px; border-radius: 999px; background: rgba(255, 255, 255, .07); overflow: hidden; }
      .storage-meter > i {
        display: block; height: 100%; width: 100%; transform-origin: left center;
        background: linear-gradient(90deg, var(--blood), var(--neon));
        transition: transform var(--dur-slow) var(--ease);
      }

      /* ---------- botões ---------- */
      .storage-btn {
        display: inline-flex; align-items: center; gap: 7px; padding: 9px 15px;
        border: 1px solid var(--line-strong); border-radius: var(--radius-sm);
        background: var(--panel-strong); color: var(--text); font-weight: 600;
        transition: transform var(--dur-fast) var(--ease), opacity var(--dur-fast) var(--ease);
      }
      .storage-btn:hover:not(:disabled) { transform: translateY(-1px); }
      .storage-btn:active:not(:disabled) { transform: translateY(0); }
      .storage-btn:disabled { opacity: .45; cursor: not-allowed; }
      .storage-btn--primary { background: var(--blood); border-color: var(--neon); }
      .storage-btn--danger { background: var(--blood-deep); border-color: rgba(255, 77, 95, .55); color: #fff; }
      .storage-btn--danger:hover:not(:disabled) { border-color: var(--danger); }

      /* ---------- barra de limpeza ---------- */
      .storage-clean-bar {
        display: flex; gap: 14px; align-items: center; flex-wrap: wrap;
        padding: 12px 14px; border: 1px dashed var(--line-strong); border-radius: var(--radius-sm);
        background: rgba(255, 255, 255, .015);
      }
      .storage-small { color: var(--muted); font-size: 12px; }
      .storage-small--warn { color: var(--warn); }

      /* ---------- painéis ---------- */
      .storage-panel {
        display: grid; gap: 10px; padding: 14px 16px;
        border: 1px solid var(--line); border-radius: var(--radius-sm); background: var(--panel);
        animation: storage-panel-in var(--dur-slow) var(--ease) both;
      }
      @keyframes storage-panel-in { from { opacity: 0; transform: translateY(6px); } }
      .storage-panel h3 { margin: 0; font-family: var(--font-display); font-size: 15px; }
      .storage-panel p { margin: 0; }
      .storage-panel-head { display: flex; align-items: flex-start; gap: 11px; }
      .storage-panel-head-text { display: grid; gap: 2px; min-width: 0; }
      .storage-panel-ico {
        flex: 0 0 auto; width: 32px; height: 32px; display: grid; place-items: center;
        border-radius: 9px; border: 1px solid rgba(255, 176, 32, .35);
        background: rgba(255, 176, 32, .1); color: var(--warn); font-size: 15px; font-weight: 700;
      }
      .storage-panel--done { border-color: rgba(57, 217, 138, .35); }
      .storage-panel--done .storage-panel-ico {
        border-color: rgba(57, 217, 138, .4); background: rgba(57, 217, 138, .1); color: var(--ok);
      }
      .storage-panel--preview { border-color: rgba(255, 176, 32, .38); }
      .storage-confirm-line {
        display: flex; gap: 12px 26px; flex-wrap: wrap; padding: 10px 12px;
        border-radius: var(--radius-sm); background: rgba(255, 176, 32, .06);
        border: 1px solid rgba(255, 176, 32, .18);
      }
      .storage-confirm-num { display: grid; gap: 1px; }
      .storage-confirm-num strong { color: var(--text); font-size: 16px; font-variant-numeric: tabular-nums; }
      .storage-confirm-num span { color: var(--muted); font-size: 11.5px; }
      .storage-result-grid { display: flex; gap: 12px 26px; flex-wrap: wrap; }
      .storage-alert {
        padding: 11px 14px; border: 1px solid rgba(255, 77, 95, .45);
        border-radius: var(--radius-sm); background: rgba(255, 77, 95, .08); color: var(--text);
        animation: storage-panel-in var(--dur-slow) var(--ease) both;
      }

      /* ---------- tabelas ---------- */
      .storage-table-wrap {
        overflow: auto; max-height: 340px;
        border: 1px solid var(--line); border-radius: var(--radius-sm);
      }
      .storage-table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
      .storage-table th, .storage-table td { padding: 7px 10px; text-align: left; border-bottom: 1px solid var(--line); }
      .storage-table th {
        position: sticky; top: 0; z-index: 1; background: var(--panel-strong);
        color: var(--muted); font-weight: 600; white-space: nowrap;
      }
      .storage-table tbody tr:last-child td { border-bottom: 0; }
      .storage-table tbody tr:hover { background: rgba(255, 255, 255, .025); }
      .storage-table td { vertical-align: top; }
      .storage-table td:first-child { overflow-wrap: anywhere; }
      .storage-mono { font-family: var(--font-mono); font-size: 12px; overflow-wrap: anywhere; }
      .storage-actions { display: flex; gap: 10px; flex-wrap: wrap; }

      /* ---------- ferramentas ---------- */
      .storage-tools { display: grid; gap: 10px; }
      .storage-tools h3 { margin: 0; font-family: var(--font-display); font-size: 16px; }
      .storage-tabs {
        display: inline-flex; gap: 4px; flex-wrap: wrap; width: max-content; max-width: 100%;
        padding: 4px; border: 1px solid var(--line); border-radius: 999px; background: var(--bg-soft);
      }
      .storage-tab {
        padding: 7px 12px; border: 0; border-radius: 999px;
        background: transparent; color: var(--muted); font-size: 12.5px;
        transition: transform var(--dur-fast) var(--ease), opacity var(--dur-fast) var(--ease);
      }
      .storage-tab:hover { transform: translateY(-1px); }
      .storage-tab.is-active {
        color: var(--text); background: var(--neon-soft);
        box-shadow: inset 0 0 0 1px rgba(255, 39, 64, .3);
      }
      .storage-tool-form { display: flex; gap: 10px; align-items: flex-end; flex-wrap: wrap; }
      .storage-field { display: grid; gap: 4px; font-size: 12px; color: var(--muted); }
      .storage-field input {
        padding: 8px 10px; border: 1px solid var(--line-strong); border-radius: var(--radius-sm);
        background: var(--bg-raised); color: var(--text); min-width: 110px;
      }
      .storage-field input:focus { outline: 2px solid var(--neon); outline-offset: 1px; }
      .storage-field--wide { flex: 1 1 320px; }
      .storage-field--wide input { width: 100%; }
      .storage-list { margin: 0; padding-left: 18px; display: grid; gap: 3px; }
      .storage-group { border-bottom: 1px solid var(--line); padding: 6px 0; }
      .storage-group summary { cursor: pointer; display: flex; gap: 8px; align-items: baseline; flex-wrap: wrap; }
      .storage-group ul { margin: 6px 0 0; padding-left: 18px; }
      .storage-empty {
        display: grid; justify-items: start; gap: 8px; padding: 18px 16px;
        border: 1px dashed var(--line-strong); border-radius: var(--radius-sm); color: var(--muted);
      }
      .storage-empty p { margin: 0; }

      /* ---------- movimento e baixo custo ---------- */
      @media (prefers-reduced-motion: reduce) {
        .storage-panel, .storage-alert { animation: none; }
      }
      body.motion-off .storage-page *,
      body.motion-off .storage-page *::before,
      body.motion-off .storage-page *::after { animation: none !important; transition: none !important; }
      body.motion-reduced .storage-panel,
      body.motion-reduced .storage-alert { animation-duration: 1ms; }
      body.motion-reduced .storage-cat:hover,
      body.motion-reduced .storage-btn:hover:not(:disabled),
      body.motion-reduced .storage-tab:hover { transform: none; }
      body.super-low-end .storage-cat,
      body.super-low-end .storage-summary,
      body.super-low-end .storage-panel { background: var(--panel-solid); box-shadow: none; }
      body.super-low-end .storage-meter > i { background: var(--neon); }
      body.super-low-end .storage-cat:hover,
      body.super-low-end .storage-btn:hover:not(:disabled),
      body.super-low-end .storage-tab:hover { transform: none; }
    `;
    document.head.appendChild(estilo);
  }

  // ---------------------------------------------------------- busca inicial

  async function carregarCategorias(host) {
    if (estado.carregandoCategorias) return;
    estado.carregandoCategorias = true;
    try {
      const dados = await api(API.categories);
      estado.categorias = dados.categorias || [];
      estado.admin = dados.admin === true;
      if (!estado.inicializado) {
        estado.categorias.forEach((categoria) => {
          if (categoria.risco !== "alto") estado.selecionadas.add(categoria.id);
        });
        estado.inicializado = true;
      }
      estado.erro = null;
    } catch (erro) {
      estado.erro = erro.message;
    } finally {
      estado.carregandoCategorias = false;
      desenhar(host);
    }
  }

  // ---------------------------------------------------------- ações

  async function analisar(host) {
    if (estado.ocupado) return;
    estado.ocupado = true;
    estado.erro = null;
    desenhar(host);
    try {
      estado.analise = await api(API.analyze, { categorias: null });
      estado.previa = null;
      estado.limpeza = null;
      if (estado.analise.admin != null) estado.admin = estado.analise.admin;
    } catch (erro) {
      estado.erro = erro.message;
    } finally {
      estado.ocupado = false;
      desenhar(host);
    }
  }

  async function prever(host) {
    if (estado.ocupado) return;
    const categorias = Array.from(estado.selecionadas);
    if (!categorias.length) {
      estado.erro = "Selecione pelo menos uma categoria.";
      desenhar(host);
      return;
    }
    estado.ocupado = true;
    estado.erro = null;
    estado.limpeza = null;
    desenhar(host);
    try {
      estado.previa = await api(API.clean, { categorias, confirm: false });
    } catch (erro) {
      estado.erro = erro.message;
    } finally {
      estado.ocupado = false;
      desenhar(host);
    }
  }

  async function confirmarLimpeza(host) {
    if (estado.ocupado || !estado.previa) return;
    const categorias = Array.from(estado.selecionadas);
    estado.ocupado = true;
    estado.erro = null;
    desenhar(host);
    try {
      estado.limpeza = await api(API.clean, { categorias, confirm: true });
      estado.previa = null;
      estado.analise = null; // números antigos não valem mais: peça nova análise
    } catch (erro) {
      estado.erro = erro.message;
    } finally {
      estado.ocupado = false;
      desenhar(host);
    }
  }

  function cancelarPrevia(host) {
    estado.previa = null;
    desenhar(host);
  }

  async function rodarFerramenta(host) {
    if (estado.ocupado) return;
    const raizInput = host.querySelector("[data-campo='raiz']");
    const raiz = raizInput && raizInput.value.trim() ? raizInput.value.trim() : null;
    const payload = raiz ? { raiz } : {};
    host.querySelectorAll("[data-param]").forEach((campo) => {
      const valor = campo.value.trim();
      if (valor !== "") payload[campo.dataset.param] = Number(valor);
    });
    const rotas = {
      large: API.large,
      duplicates: API.duplicates,
      empty: API.empty,
      usage: API.usage,
    };
    estado.ocupado = true;
    estado.ferramentaErro = null;
    desenhar(host);
    try {
      estado.ferramentaResultado = await api(rotas[estado.ferramenta], payload);
    } catch (erro) {
      estado.ferramentaErro = erro.message;
      estado.ferramentaResultado = null;
    } finally {
      estado.ocupado = false;
      desenhar(host);
    }
  }

  // ---------------------------------------------------------- pedaços da UI

  function resumoHtml() {
    if (estado.ocupado && !estado.analise) {
      return `<div class="storage-summary storage-summary--busy" role="status">
        <span class="storage-spinner" aria-hidden="true"></span>
        <span>Trabalhando…</span>
      </div>`;
    }
    if (!estado.analise) {
      return `<div class="storage-summary" role="status">
        <span>Ainda não analisado. Clique em Analisar para ver os números reais.</span>
      </div>`;
    }
    const a = estado.analise;
    const cartao = (valor, rotulo) => `<div class="storage-kpi">
      <strong>${valor}</strong><span>${rotulo}</span></div>`;
    const total = Number(a.total_mb);
    const recuperavel = Number(a.recuperavel_mb);
    const temTotal = a.total_mb != null && Number.isFinite(total) && total > 0;
    const temRecuperavel = a.recuperavel_mb != null && Number.isFinite(recuperavel);
    const fracao = temTotal && temRecuperavel ? Math.max(0, Math.min(1, recuperavel / total)) : null;
    const medidor =
      fracao === null
        ? ""
        : `<div class="storage-summary-meter">
            <span class="storage-summary-meter-label">
              <span>Recuperável do total analisado</span>
              <span>${Math.round(fracao * 100)}%</span>
            </span>
            <span class="storage-meter" role="img" aria-label="${Math.round(fracao * 100)}% recuperável">
              <i style="transform: scaleX(${fracao.toFixed(4)})"></i>
            </span>
          </div>`;
    return `<div class="storage-summary" role="status">
      ${cartao(fmtMb(a.total_mb), tr("storage.total", "Total encontrado"))}
      ${cartao(fmtMb(a.recuperavel_mb), tr("storage.recoverable", "Recuperável"))}
      ${cartao(fmtNum(a.total_arquivos), tr("storage.files", "Arquivos"))}
      ${cartao(a.admin ? "Administrador" : "Usuário padrão", tr("storage.mode", "Modo de acesso"))}
      <div class="storage-kpi storage-kpi--small">
        <span>${esc(a.gerado_em || tr("storage.unavailable"))}</span><span>Gerado em</span>
      </div>
      ${medidor}
    </div>`;
  }

  function barraUsoHtml(mb, total, risco) {
    const valor = Number(mb);
    const totalNum = Number(total);
    if (mb == null || !Number.isFinite(valor) || !Number.isFinite(totalNum) || totalNum <= 0) return "";
    const fracao = Math.max(0, Math.min(1, valor / totalNum));
    const pct = fracao > 0 && fracao < 0.01 ? "<1%" : Math.round(fracao * 100) + "%";
    const cor = RISCO_TEXTO[risco] ? risco : "medio";
    return `<span class="storage-cat-meter">
      <span class="storage-cat-bar storage-cat-bar--${cor}" role="img" aria-label="${esc(pct)} do total encontrado">
        <i style="transform: scaleX(${fracao.toFixed(4)})"></i>
      </span>
      <span class="storage-cat-share">${esc(pct)} do total</span>
    </span>`;
  }

  function numerosCategoria(categoria, meta, total) {
    const partes = [
      `${fmtNum(categoria.arquivos)} arquivos`,
      `recuperável: ${fmtMb(categoria.recuperavel_mb)}`,
    ];
    if (categoria.ignorados) partes.push(`${fmtNum(categoria.ignorados)} inacessíveis`);
    if (categoria.truncado) partes.push("varredura limitada");
    const exemplo = (categoria.exemplos || [])[0];
    const descricao = categoria.descricao || (meta && meta.descricao) || "";
    return `<span class="storage-cat-nums">${esc(partes.join(" · "))}</span>
      ${barraUsoHtml(categoria.mb, total, meta && meta.risco)}
      ${descricao ? `<span class="storage-cat-desc">${esc(descricao)}</span>` : ""}
      ${exemplo ? `<span class="storage-cat-path" title="${esc(exemplo)}">${esc(exemplo)}</span>` : ""}`;
  }

  function categoriasHtml() {
    const lista = estado.categorias.length
      ? estado.categorias
      : (estado.analise ? estado.analise.categorias : []);
    if (!lista.length) {
      return `<div class="storage-empty">
        <p>Nenhuma categoria de limpeza foi carregada.</p>
        <button type="button" class="storage-btn" data-acao="recarregar">Tentar novamente</button>
      </div>`;
    }
    const porId = new Map();
    if (estado.analise) {
      (estado.analise.categorias || []).forEach((c) => porId.set(c.id, c));
    }
    const total =
      estado.analise && estado.analise.total_mb != null && Number(estado.analise.total_mb) > 0
        ? Number(estado.analise.total_mb)
        : 0;
    return lista
      .map((categoria) => {
        const numeros = porId.get(categoria.id) || null;
        const marcada = estado.selecionadas.has(categoria.id);
        return `<label class="storage-cat${marcada ? " is-selected" : ""}">
          <input type="checkbox" data-categoria="${esc(categoria.id)}" ${marcada ? "checked" : ""}>
          <span class="storage-cat-body">
            <span class="storage-cat-top">
              <strong>${esc(categoria.nome)}</strong>
              ${riscoBadge(categoria.risco)}
              ${categoria.admin ? `<span class="storage-badge storage-badge--admin" data-i18n="admin_required">Requer administrador</span>` : ""}
              ${numeros && numeros.mb != null ? `<span class="storage-cat-size">${fmtMb(numeros.mb)}</span>` : ""}
            </span>
            ${numeros ? numerosCategoria(numeros, categoria, total) : `<span class="storage-cat-desc">${esc(categoria.descricao || "")}</span>`}
          </span>
        </label>`;
      })
      .join("");
  }

  function previaHtml() {
    if (!estado.previa) return "";
    const p = estado.previa;
    const linhas = (p.categorias || [])
      .map(
        (c) => `<tr>
          <td>${esc(c.nome)}</td>
          <td>${fmtMb(c.mb_previsto)}</td>
          <td>${fmtNum(c.arquivos_previstos)}</td>
          <td>${fmtNum(c.protegidos)}</td>
        </tr>`
      )
      .join("");
    const numero = (valor, rotulo) => `<div class="storage-confirm-num">
      <strong>${valor}</strong><span>${rotulo}</span></div>`;
    return `<div class="storage-panel storage-panel--preview" role="status">
      <div class="storage-panel-head">
        <span class="storage-panel-ico" aria-hidden="true">!</span>
        <div class="storage-panel-head-text">
          <h3>${tr("storage.preview", "Prévia (nada foi apagado)")}</h3>
          <p class="storage-small">Nada foi apagado ainda. Confira os números antes de confirmar.</p>
        </div>
      </div>
      <p>${esc(p.message)}</p>
      <div class="storage-confirm-line">
        ${numero(fmtMb(p.mb_previsto), "MB que podem ser liberados")}
        ${numero(fmtNum(p.arquivos_previstos), "arquivos")}
        ${numero(fmtNum(p.protegidos), "protegidos (serão mantidos)")}
      </div>
      <div class="storage-table-wrap">
        <table class="storage-table">
          <thead><tr>
            <th>Categoria</th><th>MB</th><th>Arquivos</th><th>Protegidos</th>
          </tr></thead>
          <tbody>${linhas}</tbody>
        </table>
      </div>
      <p class="storage-small storage-small--warn">
        Ao confirmar, os arquivos desta prévia serão apagados de verdade. Esta ação não pode ser desfeita.
      </p>
      <div class="storage-actions">
        <button type="button" class="storage-btn storage-btn--danger" data-acao="confirmar">
          ${tr("storage.confirm_clean", "Confirmar limpeza")}${p.mb_previsto != null ? ` (${fmtMb(p.mb_previsto)})` : ""}
        </button>
        <button type="button" class="storage-btn" data-acao="cancelar">${tr("btn_cancel", "Cancelar")}</button>
      </div>
    </div>`;
  }

  function limpezaHtml() {
    if (!estado.limpeza) return "";
    const l = estado.limpeza;
    const numero = (valor, rotulo) => `<div class="storage-confirm-num">
      <strong>${valor}</strong><span>${rotulo}</span></div>`;
    return `<div class="storage-panel storage-panel--done" role="status">
      <div class="storage-panel-head">
        <span class="storage-panel-ico" aria-hidden="true">✓</span>
        <div class="storage-panel-head-text">
          <h3>${tr("storage.clean_done", "Limpeza concluída")}</h3>
          <p>${esc(l.message)}</p>
        </div>
      </div>
      <div class="storage-result-grid">
        ${numero(fmtMb(l.mb_liberados), "liberados")}
        ${numero(fmtNum(l.arquivos_removidos), "removidos")}
        ${numero(fmtNum(l.ignorados), "ignorados")}
        ${numero(fmtNum(l.protegidos), "protegidos")}
      </div>
      <p class="storage-small">Histórico: ${esc(l.historico || tr("storage.unavailable"))}</p>
      <p class="storage-small">Clique em Analisar para atualizar os números do disco.</p>
    </div>`;
  }

  function erroHtml() {
    if (!estado.erro) return "";
    return `<div class="storage-alert" role="alert">
      <strong>Não foi possível concluir:</strong> ${esc(estado.erro)}
    </div>`;
  }

  function ferramentaHtml() {
    const f = FERRAMENTAS[estado.ferramenta];
    const abas = Object.keys(FERRAMENTAS)
      .map(
        (id) => `<button type="button" class="storage-tab${id === estado.ferramenta ? " is-active" : ""}" data-ferramenta="${id}">
          ${esc(FERRAMENTAS[id].titulo)}
        </button>`
      )
      .join("");
    return `<section class="storage-tools">
      <h3>${tr("storage.tools", "Ferramentas de arquivos")}</h3>
      <div class="storage-tabs" role="tablist">${abas}</div>
      <p class="storage-small">${esc(f.descricao)}</p>
      <div class="storage-tool-form">
        <label class="storage-field storage-field--wide">
          <span>${tr("storage.root", "Pasta (vazio = perfil do usuário)")}</span>
          <input type="text" data-campo="raiz" placeholder="C:\\Users\\…" autocomplete="off">
        </label>
        ${f.parametros}
        <button type="button" class="storage-btn storage-btn--primary" data-acao="ferramenta" ${estado.ocupado ? "disabled" : ""}>
          ${esc(f.botao)}
        </button>
      </div>
      ${ferramentaResultadoHtml()}
    </section>`;
  }

  function ferramentaResultadoHtml() {
    if (estado.ferramentaErro) {
      return `<div class="storage-alert" role="alert">${esc(estado.ferramentaErro)}</div>`;
    }
    const r = estado.ferramentaResultado;
    if (!r) return "";
    const rodape = `<p class="storage-small">${esc(r.message)}${r.truncado ? " · varredura limitada" : ""}${r.ignorados ? ` · ${fmtNum(r.ignorados)} inacessíveis` : ""}</p>`;

    if (estado.ferramenta === "large") {
      const linhas = (r.arquivos || [])
        .map(
          (a) => `<tr><td class="storage-mono" title="${esc(a.caminho)}">${esc(a.caminho)}</td><td>${fmtMb(a.mb)}</td><td>${esc(a.modificado)}</td></tr>`
        )
        .join("");
      return `<div class="storage-panel">
        <p><strong>${fmtMb(r.total_mb)}</strong> nos maiores arquivos.</p>
        <div class="storage-table-wrap"><table class="storage-table"><thead><tr><th>Arquivo</th><th>MB</th><th>Modificado</th></tr></thead><tbody>${linhas || `<tr><td colspan="3">Nenhum arquivo acima do limite.</td></tr>`}</tbody></table></div>
        ${rodape}
      </div>`;
    }

    if (estado.ferramenta === "duplicates") {
      const grupos = (r.grupos || [])
        .map(
          (g) => `<details class="storage-group">
            <summary><strong>${fmtMb(g.tamanho_mb)}</strong> × ${fmtNum(g.quantidade)} cópias
              <span class="storage-small">desperdício: ${fmtMb(g.desperdicio_mb)}</span></summary>
            <ul>${(g.arquivos || []).map((a) => `<li class="storage-mono">${esc(a)}</li>`).join("")}</ul>
          </details>`
        )
        .join("");
      return `<div class="storage-panel">
        <p><strong>${fmtMb(r.total_desperdicio_mb)}</strong> recuperáveis em ${fmtNum(r.total_grupos)} grupo(s).</p>
        ${grupos || `<p class="storage-small">Nenhum duplicado encontrado.</p>`}
        ${rodape}
      </div>`;
    }

    if (estado.ferramenta === "empty") {
      const pastas = (r.pastas || [])
        .map((p) => `<li class="storage-mono">${esc(p)}</li>`)
        .join("");
      return `<div class="storage-panel">
        <p><strong>${fmtNum(r.total)}</strong> pasta(s) vazia(s).</p>
        <ul class="storage-list">${pastas || "<li>Nenhuma pasta vazia.</li>"}</ul>
        ${rodape}
      </div>`;
    }

    const consumo = (r.consumo || [])
      .map(
        (c) => `<tr>
          <td>${esc(c.categoria)}</td>
          <td>${fmtMb(c.mb)}</td>
          <td>${fmtNum(c.arquivos)}</td>
          <td>${c.percentual == null ? tr("storage.unavailable") : c.percentual + "%"}</td>
        </tr>`
      )
      .join("");
    return `<div class="storage-panel">
      <p><strong>${fmtMb(r.total_mb)}</strong> no total.</p>
      <div class="storage-table-wrap"><table class="storage-table"><thead><tr><th>Categoria</th><th>MB</th><th>Arquivos</th><th>%</th></tr></thead><tbody>${consumo || `<tr><td colspan="4">Nada medido.</td></tr>`}</tbody></table></div>
      ${rodape}
    </div>`;
  }

  // ---------------------------------------------------------- desenho

  function desenhar(host) {
    if (!host) return;
    host.classList.add("storage-page");
    host.setAttribute("aria-busy", estado.ocupado ? "true" : "false");
    host.innerHTML = `
      <header class="page-head">
        <div class="page-head-text">
          <h2 class="page-title" data-i18n="nav_storage">Armazenamento</h2>
          <p class="page-sub">
            Caches e temporários são analisados antes de qualquer limpeza. Prévia primeiro, confirmação depois.
          </p>
        </div>
        <div class="page-actions">
          <span class="status-pill" data-state="${estado.admin ? "online" : ""}">
            ${estado.admin ? "Administrador" : "Usuário padrão"}
          </span>
          <button type="button" class="storage-btn storage-btn--primary" data-acao="analisar" ${estado.ocupado ? "disabled" : ""}>
            ${tr("storage.analyze", "Analisar")}
          </button>
        </div>
      </header>

      ${resumoHtml()}
      ${erroHtml()}

      <div class="storage-cats" role="group" aria-label="Categorias de limpeza">${categoriasHtml()}</div>

      <div class="storage-clean-bar">
        <button type="button" class="storage-btn storage-btn--danger" data-acao="limpar" ${estado.ocupado || !estado.selecionadas.size ? "disabled" : ""}>
          ${tr("storage.clean_selected", "Limpar selecionados")}${estado.selecionadas.size ? ` (${estado.selecionadas.size})` : ""}
        </button>
        <span class="storage-small">
          Nunca apaga Documentos, Fotos, Vídeos ou Downloads. Arquivos em uso são ignorados.
        </span>
      </div>

      ${previaHtml()}
      ${limpezaHtml()}
      ${ferramentaHtml()}`;
  }

  // ---------------------------------------------------------- eventos

  function ligarEventos(host) {
    if (host.dataset.storageBound === "1") return;
    host.dataset.storageBound = "1";

    host.addEventListener("click", (evento) => {
      const alvo = evento.target.closest("[data-acao], [data-ferramenta]");
      if (!alvo || !host.contains(alvo)) return;
      if (alvo.dataset.ferramenta) {
        estado.ferramenta = alvo.dataset.ferramenta;
        estado.ferramentaResultado = null;
        estado.ferramentaErro = null;
        desenhar(host);
        return;
      }
      switch (alvo.dataset.acao) {
        case "analisar":
          analisar(host);
          break;
        case "limpar":
          prever(host);
          break;
        case "confirmar":
          confirmarLimpeza(host);
          break;
        case "cancelar":
          cancelarPrevia(host);
          break;
        case "ferramenta":
          rodarFerramenta(host);
          break;
        case "recarregar":
          estado.erro = null;
          carregarCategorias(host);
          break;
      }
    });

    host.addEventListener("change", (evento) => {
      const alvo = evento.target.closest("[data-categoria]");
      if (!alvo) return;
      if (alvo.checked) estado.selecionadas.add(alvo.dataset.categoria);
      else estado.selecionadas.delete(alvo.dataset.categoria);
      desenhar(host);
    });
  }

  function render(host) {
    if (!host) return;
    injetarEstilo();
    ligarEventos(host);
    desenhar(host);
    if (!estado.categorias.length && !estado.erro) carregarCategorias(host);
  }

  function unmount() {
    estado.previa = null;
    estado.limpeza = null;
    estado.erro = null;
  }

  // ---------------------------------------------------------- registro no shell

  const pagina = {
    id: "storage",
    titulo: "Armazenamento",
    title: "Armazenamento",
    mount: render,
    render,
    unmount,
  };

  window.CarbonPages = window.CarbonPages || {};
  window.CarbonPages.storage = pagina;

  if (window.CP && typeof window.CP.registerPage === "function") {
    window.CP.registerPage({
      id: "storage",
      titulo: "Armazenamento",
      tituloKey: "nav_storage",
      icone: "▣",
      render,
      destroy: unmount,
    });
  }
})();
