/**
 * Carbon Pulse - página "Resgate do PC".
 *
 * Script clássico carregado pelo shell (ui/js/app.js). Registra-se das duas
 * formas usadas no projeto:
 *   CP.registerPage({ id, titulo, tituloKey, icone, render })   // shell atual
 *   window.CarbonPages.rescue = { id, title, mount, unmount }   // convenção dos módulos
 *
 * API local usada (src/rescue/pc_rescue.py):
 *   POST /api/rescue/analyze  {nivel}          -> inicia a análise (job)
 *   POST /api/rescue/progress {job_id}         -> progresso real do job
 *   POST /api/rescue/repairs  {ids?}           -> descritores dos reparos
 *   POST /api/rescue/run      {reparos, modo, autorizar}
 *   POST /api/rescue/undo     {desfazer}
 *   GET  /api/rescue/last                     -> última análise concluída
 *
 * O progresso exibido vem do backend a cada consulta (nada é animado/fabricado).
 *
 * Chaves i18n usadas (para src/localization/languages.json, dono: A13):
 *   rescue.title, rescue.subtitle, rescue.level.quick, rescue.level.quick.desc,
 *   rescue.level.full, rescue.level.full.desc, rescue.analyze, rescue.result,
 *   rescue.previous, rescue.cause, rescue.evidence, rescue.solution,
 *   rescue.benefit, rescue.risk, rescue.reversible, rescue.repair,
 *   rescue.noRepair, rescue.recovery, rescue.mode.smart, rescue.mode.smart.desc,
 *   rescue.mode.advanced, rescue.mode.advanced.desc, rescue.selected,
 *   rescue.authorize, rescue.run, rescue.undo, rescue.unavailable,
 *   rescue.noProblems, rescue.metrics
 */
(function () {
  "use strict";

  const ROTAS = {
    analyze: "/api/rescue/analyze",
    progress: "/api/rescue/progress",
    repairs: "/api/rescue/repairs",
    run: "/api/rescue/run",
    undo: "/api/rescue/undo",
    last: "/api/rescue/last",
  };

  const ROTULOS_GRAVIDADE = {
    5: { rotulo: "Crítica", classe: "critica" },
    4: { rotulo: "Alta", classe: "alta" },
    3: { rotulo: "Média", classe: "media" },
    2: { rotulo: "Baixa", classe: "baixa" },
    1: { rotulo: "Informativa", classe: "info" },
  };

  const ROTULOS_RISCO = { baixo: "risco baixo", medio: "risco médio", alto: "risco alto" };

  const estado = {
    raiz: null,
    nivel: "rapido",
    analisando: false,
    jobId: null,
    iniciadoEm: 0,
    progresso: null,
    resultado: null,
    anterior: false,
    reparos: [],
    modoReparo: "inteligente",
    selecionados: new Set(),
    autorizar: false,
    executando: false,
    resultadoReparos: null,
    timer: null,
    erro: null,
    historico: [],
  };

  /* ------------------------------------------------------------------ */
  /* Textos e utilidades                                                 */
  /* ------------------------------------------------------------------ */

  function t(chave, padrao) {
    const cp = typeof window !== "undefined" ? window.CP : null;
    if (cp && cp.i18n && typeof cp.i18n.lookup === "function") {
      try {
        const valor = cp.i18n.lookup(chave);
        if (valor !== undefined) return valor;
      } catch (_) {
        /* usa o padrão */
      }
    }
    return padrao;
  }

  function escapar(valor) {
    return String(valor === null || valor === undefined ? "" : valor)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function descritorReparo(id) {
    return estado.reparos.find((reparo) => reparo.id === id) || null;
  }

  function formatarSegundos(total) {
    const segundos = Math.max(0, Math.round(total));
    if (segundos < 60) return segundos + " s";
    return Math.floor(segundos / 60) + " min " + (segundos % 60) + " s";
  }

  async function chamarAPI(caminho, dados) {
    const opcoes = dados === undefined
      ? { method: "GET", headers: { Accept: "application/json" } }
      : {
          method: "POST",
          headers: { Accept: "application/json", "Content-Type": "application/json", "X-Carbon": "1" },
          body: JSON.stringify(dados),
        };
    const resposta = await fetch(caminho, opcoes);
    let corpo = null;
    try {
      corpo = await resposta.json();
    } catch (erro) {
      throw new Error("Resposta inválida do servidor (HTTP " + resposta.status + ").");
    }
    if (!resposta.ok || (corpo && corpo.ok === false)) {
      throw new Error((corpo && corpo.message) || "Falha na API (HTTP " + resposta.status + ").");
    }
    return corpo;
  }

  function aplicarI18n(raiz) {
    const cp = typeof window !== "undefined" ? window.CP : null;
    if (!raiz || !cp || !cp.i18n || typeof cp.i18n.lookup !== "function") return;
    raiz.querySelectorAll("[data-i18n]").forEach((no) => {
      const valor = cp.i18n.lookup(no.getAttribute("data-i18n"));
      if (valor !== undefined && no.children.length === 0) no.textContent = valor;
    });
  }

  /* ------------------------------------------------------------------ */
  /* Estilos (escopo local, tema Blood Carbon com fallback)               */
  /* ------------------------------------------------------------------ */

  const CSS = [
    ".rescue-page {",
    "  --rp-fundo: #0a0a0b; --rp-painel: #121214; --rp-painel2: #17171a;",
    "  --rp-borda: #2b1418; --rp-vermelho: #c4122f; --rp-neon: #ff2d4d;",
    "  --rp-cinza: #9a9aa0; --rp-texto: #f2f2f3; --rp-ok: #39d98a;",
    "  color: var(--rp-texto); font-family: inherit; display: flex; flex-direction: column; gap: 18px;",
    "}",
    ".rescue-page *, .rescue-page *::before, .rescue-page *::after { box-sizing: border-box; }",
    ".rescue-hero {",
    "  position: relative; overflow: hidden;",
    "  background: radial-gradient(1200px 400px at -10% -40%, rgba(196,18,47,.3), transparent 60%),",
    "    radial-gradient(700px 260px at 110% 120%, rgba(255,45,77,.12), transparent 60%), var(--rp-painel);",
    "  border: 1px solid var(--rp-borda); border-radius: 16px; padding: 22px;",
    "  display: flex; flex-direction: column; gap: 16px;",
    "}",
    ".rescue-hero h1 { margin: 0; font-size: 26px; letter-spacing: .3px; }",
    ".rescue-hero h1::after { content: ''; display: block; width: 64px; height: 3px; margin-top: 8px; background: linear-gradient(90deg, var(--rp-neon), transparent); border-radius: 2px; }",
    ".rescue-hero p { margin: 0; color: var(--rp-cinza); max-width: 720px; }",
    ".rescue-niveis { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 10px; }",
    ".rescue-nivel {",
    "  display: flex; gap: 11px; align-items: flex-start; cursor: pointer; padding: 12px 14px;",
    "  border: 1px solid var(--rp-borda); border-radius: 12px; background: var(--rp-painel2);",
    "  transition: transform .15s, opacity .15s;",
    "}",
    ".rescue-nivel:hover { transform: translateY(-1px); border-color: #4a2026; }",
    ".rescue-nivel:has(input:checked) { border-color: var(--rp-neon); box-shadow: 0 0 0 1px rgba(255,45,77,.35), 0 0 24px rgba(255,45,77,.12); }",
    ".rescue-nivel input { margin-top: 3px; accent-color: var(--rp-neon); }",
    ".rescue-nivel__icon {",
    "  display: grid; place-items: center; flex: none; width: 34px; height: 34px; border-radius: 9px;",
    "  border: 1px solid var(--rp-borda); background: rgba(255,45,77,.08); font-size: 16px;",
    "}",
    ".rescue-nivel:has(input:checked) .rescue-nivel__icon { border-color: rgba(255,45,77,.5); background: rgba(255,45,77,.16); }",
    ".rescue-nivel strong { display: block; font-size: 14px; }",
    ".rescue-nivel small { color: var(--rp-cinza); font-size: 12px; }",
    ".rescue-btn {",
    "  appearance: none; border-radius: 10px; border: 1px solid var(--rp-borda); cursor: pointer;",
    "  padding: 11px 16px; font-weight: 700; letter-spacing: .4px; font-size: 13px;",
    "  background: var(--rp-painel2); color: var(--rp-texto); transition: transform .1s, filter .15s;",
    "}",
    ".rescue-btn:hover:not(:disabled) { filter: brightness(1.15); }",
    ".rescue-btn:active:not(:disabled) { transform: translateY(1px); }",
    ".rescue-btn:disabled { opacity: .45; cursor: not-allowed; }",
    ".rescue-btn-principal {",
    "  position: relative; overflow: hidden; align-self: flex-start; padding: 14px 22px; font-size: 14px;",
    "  background: linear-gradient(135deg, #8f0d23, var(--rp-vermelho) 55%, #e11d3f);",
    "  border-color: #ff4d6a; color: #fff; text-shadow: 0 1px 2px rgba(0,0,0,.45);",
    "  box-shadow: 0 6px 24px rgba(196,18,47,.35);",
    "}",
    ".rescue-btn-principal::before { content: '✚'; margin-right: 8px; font-weight: 800; }",
    ".rescue-btn-principal::after {",
    "  content: ''; position: absolute; inset: 0; pointer-events: none; opacity: 0;",
    "  background: radial-gradient(70% 140% at 18% 0%, rgba(255,255,255,.3), transparent 60%);",
    "  transition: opacity .2s;",
    "}",
    ".rescue-btn-principal:hover::after { opacity: 1; }",
    ".rescue-erro { border: 1px solid #ff4d6a; background: rgba(255,45,77,.12); color: #ffd7de; padding: 12px 14px; border-radius: 10px; white-space: pre-wrap; }",
    ".rescue-painel { background: var(--rp-painel); border: 1px solid var(--rp-borda); border-radius: 14px; padding: 18px; }",
    ".rescue-painel h2 { margin: 0 0 4px; font-size: 18px; }",
    ".rescue-meta { color: var(--rp-cinza); font-size: 12px; margin: 2px 0 0; }",
    ".rescue-progresso-topo { display: flex; justify-content: space-between; align-items: baseline; gap: 10px; margin-bottom: 10px; }",
    ".rescue-progresso-topo strong { font-size: 15px; }",
    ".rescue-progresso-pct { font-variant-numeric: tabular-nums; color: var(--rp-neon); font-weight: 800; }",
    ".rescue-barra { height: 10px; border-radius: 999px; background: #201014; overflow: hidden; border: 1px solid #33161b; }",
    ".rescue-barra-fill { height: 100%; width: 100%; border-radius: inherit; background: linear-gradient(90deg, #7c0a1d, var(--rp-neon)); transform: scaleX(0); transform-origin: left center; transition: transform .35s ease; box-shadow: 0 0 14px rgba(255,45,77,.45); }",
    ".rescue-etapa { margin: 10px 0 0; font-size: 13px; color: #e8d7da; }",
    ".rescue-tempo { margin: 4px 0 0; color: var(--rp-cinza); font-size: 12px; font-variant-numeric: tabular-nums; }",
    ".rescue-resumo { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 10px 0 16px; }",
    ".rescue-chip { border-radius: 999px; padding: 4px 10px; font-size: 12px; font-weight: 700; border: 1px solid currentColor; }",
    ".rescue-chip.critica { color: #ff4d6a; } .rescue-chip.alta { color: #ff7a4d; }",
    ".rescue-chip.media { color: #f5b942; } .rescue-chip.baixa { color: #a3a8b0; }",
    ".rescue-chip.info { color: #6f7680; } .rescue-chip.neutro { color: var(--rp-cinza); }",
    ".rescue-lista-problemas { display: flex; flex-direction: column; gap: 12px; }",
    ".rescue-problema { border: 1px solid var(--rp-borda); border-left-width: 4px; border-radius: 12px; background: var(--rp-painel2); padding: 14px 16px; }",
    ".rescue-problema.gravidade-5 { border-left-color: #ff1f3d; }",
    ".rescue-problema.gravidade-4 { border-left-color: #ff6b35; }",
    ".rescue-problema.gravidade-3 { border-left-color: #f5b942; }",
    ".rescue-problema.gravidade-2 { border-left-color: #8a8f98; }",
    ".rescue-problema.gravidade-1 { border-left-color: #5c6169; }",
    ".rescue-problema header { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }",
    ".rescue-problema h3 { margin: 0; font-size: 15px; }",
    ".rescue-selo { font-size: 11px; font-weight: 800; text-transform: uppercase; letter-spacing: .6px; padding: 3px 9px; border-radius: 999px; border: 1px solid currentColor; }",
    ".rescue-selo.critica { color: #ff4d6a; } .rescue-selo.alta { color: #ff7a4d; }",
    ".rescue-selo.media { color: #f5b942; } .rescue-selo.baixa { color: #a3a8b0; }",
    ".rescue-selo.info { color: #6f7680; }",
    ".rescue-problema p { margin: 8px 0 0; font-size: 13px; line-height: 1.5; }",
    ".rescue-problema p b { color: #ffd9df; }",
    ".rescue-problema details { margin-top: 8px; }",
    ".rescue-problema summary { cursor: pointer; font-size: 12px; color: var(--rp-neon); font-weight: 700; }",
    ".rescue-problema ul { margin: 8px 0 0; padding-left: 18px; color: #d9d9dd; font-size: 12.5px; line-height: 1.55; }",
    ".rescue-grade-info { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 6px 16px; margin-top: 10px; font-size: 12px; color: var(--rp-cinza); }",
    ".rescue-grade-info b { color: #cfcfd4; }",
    ".rescue-reparo-opcao { display: flex; gap: 9px; align-items: flex-start; margin-top: 12px; padding: 9px 11px; border: 1px dashed #3a1c21; border-radius: 9px; font-size: 13px; cursor: pointer; background: rgba(196,18,47,.06); }",
    ".rescue-reparo-opcao input { margin-top: 2px; accent-color: var(--rp-neon); }",
    ".rescue-reparo-opcao small { color: var(--rp-cinza); }",
    ".rescue-reparo-opcao.desabilitado { opacity: .55; cursor: not-allowed; }",
    ".rescue-sem-reparo { display: inline-block; margin-top: 12px; font-size: 12px; color: var(--rp-cinza); }",
    ".rescue-modos { display: flex; flex-wrap: wrap; gap: 10px; margin: 12px 0; }",
    ".rescue-modo { display: flex; gap: 8px; align-items: flex-start; border: 1px solid var(--rp-borda); background: var(--rp-painel2); border-radius: 10px; padding: 10px 12px; cursor: pointer; font-size: 13px; }",
    ".rescue-modo:has(input:checked) { border-color: var(--rp-neon); }",
    ".rescue-modo input { accent-color: var(--rp-neon); margin-top: 2px; }",
    ".rescue-modo small { display: block; color: var(--rp-cinza); font-size: 11.5px; }",
    ".rescue-selecionados { margin: 8px 0 12px; font-size: 13px; color: #e5e5e8; }",
    ".rescue-selecionados ul { margin: 6px 0 0; padding-left: 18px; color: var(--rp-cinza); font-size: 12px; }",
    ".rescue-autorizacao { display: flex; gap: 9px; align-items: flex-start; margin: 10px 0 14px; padding: 10px 12px; border: 1px solid #5a2a12; background: rgba(245,185,66,.08); border-radius: 10px; font-size: 13px; cursor: pointer; }",
    ".rescue-autorizacao input { margin-top: 2px; accent-color: #f5b942; }",
    ".rescue-acoes { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }",
    ".rescue-btn-neon { background: linear-gradient(135deg, #7c0a1d, var(--rp-vermelho)); border-color: #ff4d6a; color: #fff; }",
    ".rescue-execucao-item { border: 1px solid var(--rp-borda); border-radius: 12px; padding: 12px 14px; background: var(--rp-painel2); margin-top: 10px; }",
    ".rescue-execucao-item header { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }",
    ".rescue-execucao-item h3 { margin: 0; font-size: 14px; }",
    ".rescue-status { font-size: 11px; font-weight: 800; text-transform: uppercase; letter-spacing: .5px; padding: 3px 9px; border-radius: 999px; border: 1px solid currentColor; }",
    ".rescue-status.executado { color: var(--rp-ok); }",
    ".rescue-status.erro, .rescue-status.recusado { color: #ff4d6a; }",
    ".rescue-status.ignorado { color: #f5b942; }",
    ".rescue-detalhes { margin-top: 8px; font-size: 12px; color: var(--rp-cinza); }",
    ".rescue-detalhes pre { white-space: pre-wrap; word-break: break-word; background: #0d0d0f; border: 1px solid var(--rp-borda); border-radius: 8px; padding: 10px; max-height: 220px; overflow: auto; color: #cfcfd4; }",
    ".rescue-aviso { margin: 8px 0 0; font-size: 12px; color: #f5b942; }",
    ".rescue-nota { margin: 6px 0 0; font-size: 12px; color: var(--rp-cinza); }",
    ".rescue-vazio { text-align: center; padding: 22px; color: var(--rp-cinza); border: 1px dashed var(--rp-borda); border-radius: 12px; }",
    ".rescue-ok { color: var(--rp-ok); }",
    ".rescue-undo-msg { margin-top: 10px; font-size: 12.5px; color: #ffd9df; }",

    /* Ações seguras */
    ".rescue-seguras { margin: 14px 0 6px; padding: 14px; border: 1px solid #2b1418; border-radius: 12px; background: rgba(255,255,255,.015); }",
    ".rescue-seguras__head { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; flex-wrap: wrap; margin-bottom: 10px; }",
    ".rescue-seguras__head h3 { margin: 0; font-size: 14px; letter-spacing: .3px; }",
    ".rescue-seguras__grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap: 9px; }",
    ".rescue-acao {",
    "  display: flex; align-items: center; gap: 10px; padding: 10px 11px;",
    "  border: 1px solid var(--rp-borda); border-radius: 11px; background: var(--rp-painel2);",
    "  transition: transform .15s, opacity .15s;",
    "}",
    ".rescue-acao:hover { transform: translateY(-1px); border-color: #4a2026; }",
    ".rescue-acao.is-selected { border-color: rgba(57,217,138,.55); box-shadow: inset 0 0 0 1px rgba(57,217,138,.16); }",
    ".rescue-acao__icon { display: grid; place-items: center; flex: none; width: 32px; height: 32px; border-radius: 9px; border: 1px solid var(--rp-borda); background: rgba(57,217,138,.08); font-size: 15px; }",
    ".rescue-acao.is-selected .rescue-acao__icon { border-color: rgba(57,217,138,.5); }",
    ".rescue-acao__text { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }",
    ".rescue-acao__text strong { font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }",
    ".rescue-acao__text small { color: var(--rp-cinza); font-size: 11px; }",
    ".rescue-btn--mini { padding: 6px 10px; font-size: 11.5px; font-weight: 700; letter-spacing: .2px; }",
    ".rescue-btn--mini.is-on { border-color: rgba(57,217,138,.55); color: #a9f0c8; background: rgba(57,217,138,.12); }",

    /* Histórico */
    ".rescue-historico { display: flex; flex-direction: column; gap: 8px; }",
    ".rescue-historico__head { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; flex-wrap: wrap; margin-bottom: 10px; }",
    ".rescue-historico__head h2 { margin: 0; }",
    ".rescue-historico__item {",
    "  display: flex; align-items: center; gap: 10px; padding: 9px 11px;",
    "  border: 1px solid var(--rp-borda); border-radius: 10px; background: var(--rp-painel2);",
    "}",
    ".rescue-historico__dot { flex: none; width: 8px; height: 8px; border-radius: 50%; background: var(--rp-neon); box-shadow: 0 0 10px rgba(255,45,77,.7); }",
    ".rescue-historico__text { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 1px; }",
    ".rescue-historico__text strong { font-size: 13px; }",
    ".rescue-historico__text small { color: var(--rp-cinza); font-size: 11.5px; }",

    /* Movimento: apenas transform/opacity e respeitando os modos do shell */
    "body.motion-off .rescue-page *, body.motion-off .rescue-page *::before, body.motion-off .rescue-page *::after { animation: none !important; transition: none !important; }",
    "body.motion-reduced .rescue-page * { transition-duration: .08s !important; animation-duration: .12s !important; }",
    "body.super-low-end .rescue-page .rescue-hero { background: var(--rp-painel); }",
    "body.super-low-end .rescue-page .rescue-nivel:hover, body.super-low-end .rescue-page .rescue-acao:hover { transform: none; }",
    "body.super-low-end .rescue-page .rescue-btn-principal { box-shadow: none; }",
    "body.super-low-end .rescue-page .rescue-btn-principal::after, body.super-low-end .rescue-page .rescue-barra-fill { box-shadow: none; }",
    "@media (prefers-reduced-motion: reduce) { .rescue-page * { animation: none !important; transition: none !important; } }",
    "@media (max-width: 640px) { .rescue-hero { padding: 16px; } .rescue-btn-principal { width: 100%; } }",
  ].join("\n");

  function injetarEstilos(raiz) {
    if (document.getElementById("rescue-styles")) return;
    const estilo = document.createElement("style");
    estilo.id = "rescue-styles";
    estilo.textContent = CSS;
    (document.head || raiz).appendChild(estilo);
  }

  /* ------------------------------------------------------------------ */
  /* Template principal                                                  */
  /* ------------------------------------------------------------------ */

  function template() {
    return [
      '<section class="rescue-page" aria-label="Resgate do PC">',
      '  <header class="rescue-hero">',
      "    <div>",
      '      <h1 data-i18n="rescue.title">Resgate do PC</h1>',
      '      <p data-i18n="rescue.subtitle">Analisa o computador com dados reais e classifica o que encontrou: memória, CPU, processos, discos, drivers, serviços, inicialização, integridade do Windows, energia, atualizações e conectividade.</p>',
      "    </div>",
      '    <div class="rescue-niveis" role="radiogroup" aria-label="Nível da análise">',
      '      <label class="rescue-nivel">',
      '        <input type="radio" name="rescue-nivel" value="rapido" checked>',
      '        <span class="rescue-nivel__icon" aria-hidden="true">⚡</span>',
      "        <span>",
      '          <strong data-i18n="rescue.level.quick">Rápido</strong>',
      '          <small data-i18n="rescue.level.quick.desc">WMI básico • cerca de 30 s</small>',
      "        </span>",
      "      </label>",
      '      <label class="rescue-nivel">',
      '        <input type="radio" name="rescue-nivel" value="completo">',
      '        <span class="rescue-nivel__icon" aria-hidden="true">🔍</span>',
      "        <span>",
      '          <strong data-i18n="rescue.level.full">Completo</strong>',
      '          <small data-i18n="rescue.level.full.desc">Inclui eventos e DISM • pode levar vários minutos</small>',
      "        </span>",
      "      </label>",
      "    </div>",
      '    <button id="rescue-analisar" class="rescue-btn rescue-btn-principal" data-i18n="rescue.analyze">ANALISAR E RECUPERAR MEU PC</button>',
      "  </header>",
      '  <div id="rescue-erro" class="rescue-erro" hidden></div>',
      '  <section id="rescue-progresso" class="rescue-painel" aria-live="polite" hidden></section>',
      '  <section id="rescue-resultado" hidden></section>',
      '  <section id="rescue-reparos" class="rescue-painel" hidden></section>',
      '  <section id="rescue-execucao" hidden></section>',
      '  <section id="rescue-historico" hidden></section>',
      "</section>",
    ].join("\n");
  }

  /* ------------------------------------------------------------------ */
  /* Renderização                                                        */
  /* ------------------------------------------------------------------ */

  function renderErro() {
    const caixa = estado.raiz && estado.raiz.querySelector("#rescue-erro");
    if (!caixa) return;
    caixa.hidden = !estado.erro;
    caixa.textContent = estado.erro || "";
  }

  function renderProgresso() {
    const alvo = estado.raiz && estado.raiz.querySelector("#rescue-progresso");
    if (!alvo) return;
    const status = estado.progresso;
    const visivel = estado.analisando && status;
    alvo.hidden = !visivel;
    if (!visivel) {
      alvo.innerHTML = "";
      return;
    }
    const pct = Math.max(0, Math.min(100, Number(status.progresso) || 0));
    const decorridos = estado.iniciadoEm ? (Date.now() - estado.iniciadoEm) / 1000 : 0;
    const contagem = status.total ? " (" + status.concluidas + "/" + status.total + ")" : "";
    const nivel = status.nivel ? " • nível " + (status.nivel === "completo" ? "completo" : "rápido") : "";
    alvo.innerHTML = [
      '<div class="rescue-progresso-topo">',
      '  <strong data-i18n="rescue.analyzing">Analisando seu PC…</strong>',
      '  <span class="rescue-progresso-pct">' + pct + "%</span>",
      "</div>",
      '<div class="rescue-barra" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="' + pct + '">',
      '  <div class="rescue-barra-fill" style="transform:scaleX(' + (pct / 100).toFixed(3) + ')"></div>',
      "</div>",
      '<p class="rescue-etapa">' + escapar(status.etapa || "Preparando…") + contagem + "</p>",
      '<p class="rescue-tempo">' + formatarSegundos(decorridos) + " decorridos" + nivel + "</p>",
    ].join("");
  }

  function renderResultado() {
    const alvo = estado.raiz && estado.raiz.querySelector("#rescue-resultado");
    if (!alvo) return;
    const resultado = estado.resultado;
    alvo.hidden = !resultado;
    if (!resultado) {
      alvo.innerHTML = "";
      return;
    }
    const problemas = Array.isArray(resultado.problemas) ? resultado.problemas : [];
    const resumo = resultado.resumo || {};
    const porGravidade = resumo.por_gravidade || {};
    const chips = Object.keys(ROTULOS_GRAVIDADE)
      .map(Number)
      .sort((a, b) => b - a)
      .filter((gravidade) => Number(porGravidade[String(gravidade)]) > 0)
      .map((gravidade) => {
        const info = ROTULOS_GRAVIDADE[gravidade];
        return '<span class="rescue-chip ' + info.classe + '">' + porGravidade[String(gravidade)] + " " + escapar(info.rotulo.toLowerCase()) + "</span>";
      })
      .join("");
    const metricas = resultado.metricas || {};
    const ram = metricas.ram || {};
    const cpu = metricas.cpu || {};
    const sistema = metricas.sistema || {};
    const volumes = Array.isArray(metricas.volumes) ? metricas.volumes : [];
    const discos = Array.isArray(metricas.discos) ? metricas.discos : [];

    const linhaMetricas = [
      sistema.descricao ? escapar(sistema.descricao) : null,
      ram.usada_pct !== undefined ? "RAM " + escapar(ram.usada_pct) + "% de " + escapar(ram.total_gb) + " GB" : null,
      cpu.carga_pct !== undefined ? "CPU " + escapar(cpu.carga_pct) + "%" : null,
    ]
      .concat(volumes.map((v) => escapar(v.letra) + " " + escapar(v.livre_gb) + " GB livres (" + escapar(v.livre_pct) + "%)"))
      .concat(discos.map((d) => escapar(d.nome) + ": " + escapar(d.tipo) + ", " + escapar(d.saude)))
      .filter(Boolean);

    const indisponiveis = Array.isArray(resultado.nao_disponivel) ? resultado.nao_disponivel : [];

    alvo.innerHTML = [
      '<div class="rescue-painel">',
      '  <h2 data-i18n="rescue.result">Resultado do resgate</h2>',
      '  <p class="rescue-meta">',
      (estado.anterior ? '<span data-i18n="rescue.previous">Análise anterior</span> • ' : ""),
      escapar(resultado.gerado_em || "") + " • nível " + escapar(resultado.nivel_nome || resultado.nivel || "") +
        " • " + escapar(resultado.duracao_s) + " s • admin: " + (resultado.admin ? "sim" : "não"),
      "  </p>",
      linhaMetricas.length
        ? '  <p class="rescue-meta" data-i18n="rescue.metrics">' + linhaMetricas.join(" • ") + "</p>"
        : "",
      '  <div class="rescue-resumo">',
      '    <span class="rescue-chip neutro">' + problemas.length + " problema(s)</span>",
      chips,
      "  </div>",
      problemas.length === 0
        ? '  <div class="rescue-vazio rescue-ok" data-i18n="rescue.noProblems">Nenhum problema encontrado nas verificações executadas.</div>'
        : '  <div class="rescue-lista-problemas">' + problemas.map(cardProblema).join("") + "</div>",
      indisponiveis.length
        ? '  <div class="rescue-detalhes"><b data-i18n="rescue.unavailable">Não disponível nesta máquina:</b><ul>' +
          indisponiveis.map((item) => "<li>" + escapar(item.nome) + ": " + escapar(item.motivo) + "</li>").join("") +
          "</ul></div>"
        : "",
      "</div>",
    ].join("\n");
    aplicarI18n(alvo);
  }

  function cardProblema(problema) {
    const gravidade = Math.max(1, Math.min(5, Number(problema.gravidade) || 1));
    const info = ROTULOS_GRAVIDADE[gravidade] || ROTULOS_GRAVIDADE[1];
    const evidencias = Array.isArray(problema.evidencias) ? problema.evidencias : [];
    const acao = String(problema.acao || "info");
    const reparo = descritorReparo(acao);
    let blocoReparo = '<span class="rescue-sem-reparo" data-i18n="rescue.noRepair">Orientação apenas - sem reparo automático.</span>';
    if (reparo) {
      const avancado = reparo.modo === "avancado";
      const bloqueado = avancado && estado.modoReparo === "inteligente";
      const marcado = estado.selecionados.has(reparo.id);
      blocoReparo = [
        '<label class="rescue-reparo-opcao ' + (bloqueado ? "desabilitado" : "") + '">',
        '  <input type="checkbox" data-reparo="' + escapar(reparo.id) + '" ' + (marcado ? "checked " : "") + (bloqueado ? "disabled" : "") + ">",
        "  <span>",
        '    <b data-i18n="rescue.repair">Reparo:</b> ' + escapar(reparo.nome),
        "    <small> • " + (avancado ? "avançado" : "seguro") + " • " + escapar(ROTULOS_RISCO[reparo.risco] || reparo.risco) +
          " • " + (reparo.reversivel ? "reversível" : "não reversível") + " • " + escapar(reparo.tempo_estimado) +
          (reparo.admin ? " • admin" : "") + "</small>",
        bloqueado ? "    <small><br>Disponível no modo de recuperação avançada.</small>" : "",
        "  </span>",
        "</label>",
      ].join("\n");
    }
    return [
      '<article class="rescue-problema gravidade-' + gravidade + '" data-problema="' + escapar(problema.id) + '">',
      "  <header>",
      '    <span class="rescue-selo ' + info.classe + '">' + escapar(info.rotulo) + "</span>",
      "    <h3>" + escapar(problema.titulo) + "</h3>",
      "  </header>",
      '  <p><b data-i18n="rescue.cause">Causa provável:</b> ' + escapar(problema.causa_provavel) + "</p>",
      "  <details " + (evidencias.length <= 4 ? "open" : "") + ">",
      '    <summary><span data-i18n="rescue.evidence">Evidências reais</span> (' + evidencias.length + ")</summary>",
      "    <ul>" + evidencias.map((evidencia) => "<li>" + escapar(evidencia) + "</li>").join("") + "</ul>",
      "  </details>",
      '  <p><b data-i18n="rescue.solution">Solução:</b> ' + escapar(problema.solucao) + "</p>",
      '  <div class="rescue-grade-info">',
      '    <span><b data-i18n="rescue.benefit">Benefício:</b> ' + escapar(problema.beneficio) + "</span>",
      '    <span><b data-i18n="rescue.risk">Risco:</b> ' + escapar(problema.risco) + "</span>",
      '    <span><b data-i18n="rescue.reversible">Reversível:</b> ' + (problema.reversivel ? "sim" : "não") + "</span>",
      "  </div>",
      blocoReparo,
      "</article>",
    ].join("\n");
  }

  function cardAcaoSegura(reparo) {
    const marcado = estado.selecionados.has(reparo.id);
    const detalhes = [
      ROTULOS_RISCO[reparo.risco] || reparo.risco,
      reparo.tempo_estimado,
      reparo.reversivel ? "reversível" : "não reversível",
      reparo.admin ? "admin" : null,
    ]
      .filter(Boolean)
      .join(" • ");
    return [
      '<article class="rescue-acao' + (marcado ? " is-selected" : "") + '">',
      '  <span class="rescue-acao__icon" aria-hidden="true">🛡</span>',
      '  <div class="rescue-acao__text">',
      "    <strong>" + escapar(reparo.nome) + "</strong>",
      "    <small>" + escapar(detalhes) + "</small>",
      "  </div>",
      '  <button type="button" class="rescue-btn rescue-btn--mini' + (marcado ? " is-on" : "") +
        '" data-acao-segura="' + escapar(reparo.id) + '" aria-pressed="' + marcado + '">' +
        (marcado ? "Selecionado" : "Selecionar") + "</button>",
      "</article>",
    ].join("\n");
  }

  function renderReparos() {
    const alvo = estado.raiz && estado.raiz.querySelector("#rescue-reparos");
    if (!alvo) return;
    const temProblemas = Boolean(estado.resultado && (estado.resultado.problemas || []).length > 0);
    const visivel = Boolean(estado.resultado) && estado.reparos.length > 0 &&
      (temProblemas || estado.selecionados.size > 0);
    alvo.hidden = !visivel;
    if (!visivel) {
      alvo.innerHTML = "";
      return;
    }
    const selecionados = Array.from(estado.selecionados).map(descritorReparo).filter(Boolean);
    const recomendados = Array.from(new Set((estado.resultado.problemas || []).map((problema) => problema.acao)))
      .map(descritorReparo)
      .filter((reparo) => reparo && (estado.modoReparo === "avancado" || reparo.modo !== "avancado"));
    const precisaAutorizacao = estado.modoReparo === "avancado" &&
      selecionados.some((reparo) => reparo.exige_autorizacao);
    const bloqueado = precisaAutorizacao && !estado.autorizar;
    const linhas = selecionados
      .map((reparo) => "<li>" + escapar(reparo.nome) + " <small>(" +
        escapar(ROTULOS_RISCO[reparo.risco] || reparo.risco) +
        (reparo.admin ? ", admin" : "") + (reparo.reversivel ? ", reversível" : "") + ")</small></li>")
      .join("");
    const seguros = estado.reparos.filter((reparo) => reparo.modo !== "avancado");
    alvo.innerHTML = [
      '<h2 data-i18n="rescue.recovery">Recuperação</h2>',
      '  <p class="rescue-meta">Escolha os reparos na lista acima ou use o modo automático abaixo.</p>',
      seguros.length
        ? '  <div class="rescue-seguras">' +
          '    <div class="rescue-seguras__head"><h3>Ações seguras</h3><span class="rescue-meta">Reparos que não exigem modo avançado.</span></div>' +
          '    <div class="rescue-seguras__grid">' + seguros.map(cardAcaoSegura).join("") + "</div>" +
          "  </div>"
        : "",
      '  <div class="rescue-modos">',
      '    <label class="rescue-modo">',
      '      <input type="radio" name="rescue-modo" value="inteligente" ' + (estado.modoReparo === "inteligente" ? "checked" : "") + ">",
      "      <span>",
      '        <b data-i18n="rescue.mode.smart">Recuperação inteligente</b>',
      '        <small data-i18n="rescue.mode.smart.desc">Só reparos seguros (temporários, DNS, plano de energia).</small>',
      "      </span>",
      "    </label>",
      '    <label class="rescue-modo">',
      '      <input type="radio" name="rescue-modo" value="avancado" ' + (estado.modoReparo === "avancado" ? "checked" : "") + ">",
      "      <span>",
      '        <b data-i18n="rescue.mode.advanced">Recuperação avançada</b>',
      '        <small data-i18n="rescue.mode.advanced.desc">Inclui reparos que exigem autorização explícita (serviços, Windows Update, DISM, SFC, Winsock).</small>',
      "      </span>",
      "    </label>",
      "  </div>",
      '  <div class="rescue-selecionados">',
      '    <b data-i18n="rescue.selected">Reparos selecionados:</b> ' + selecionados.length,
      selecionados.length
        ? "    <ul>" + linhas + "</ul>"
        : '    <span class="rescue-nota"> - marque um reparo na lista de problemas.</span>',
      "  </div>",
      precisaAutorizacao
        ? '  <label class="rescue-autorizacao"><input type="checkbox" id="rescue-autorizar" ' + (estado.autorizar ? "checked" : "") + ">" +
          '    <span data-i18n="rescue.authorize">Entendo os riscos e autorizo a execução dos reparos que exigem autorização.</span></label>'
        : "",
      '  <div class="rescue-acoes">',
      '    <button id="rescue-selecionar-recomendados" class="rescue-btn" ' + (recomendados.length ? "" : "disabled") + ">Selecionar reparos recomendados (" + recomendados.length + ")</button>",
      '    <button id="rescue-executar" class="rescue-btn rescue-btn-neon" ' + (!selecionados.length || bloqueado || estado.executando ? "disabled" : "") + ">",
      estado.executando ? "EXECUTANDO…" : escapar(t("rescue.run", "EXECUTAR REPAROS SELECIONADOS")),
      "    </button>",
      bloqueado ? '    <span class="rescue-nota">Autorize os reparos para continuar.</span>' : "",
      "  </div>",
    ].join("\n");
    aplicarI18n(alvo);
  }

  function renderExecucao() {
    const alvo = estado.raiz && estado.raiz.querySelector("#rescue-execucao");
    if (!alvo) return;
    const resposta = estado.resultadoReparos;
    alvo.hidden = !resposta;
    if (!resposta) {
      alvo.innerHTML = "";
      return;
    }
    const resultados = Array.isArray(resposta.resultados) ? resposta.resultados : [];
    const itens = resultados.map((resultado) => {
      const detalhes = resultado.detalhes && Object.keys(resultado.detalhes).length
        ? '<details class="rescue-detalhes"><summary>Detalhes</summary><pre>' +
          escapar(JSON.stringify(resultado.detalhes, null, 2)) + "</pre></details>"
        : "";
      const reiniciar = resultado.detalhes && resultado.detalhes.requer_reinicio
        ? '<p class="rescue-aviso">Reinício necessário para concluir.</p>'
        : "";
      const desfazer = resultado.desfazer
        ? '<button class="rescue-btn" data-desfazer="' + escapar(encodeURIComponent(JSON.stringify(resultado.desfazer))) + '">Desfazer</button>'
        : "";
      const snapshot = resultado.snapshot
        ? '<p class="rescue-nota">Snapshot do estado anterior: ' + escapar(resultado.snapshot) + "</p>"
        : "";
      return [
        '<article class="rescue-execucao-item">',
        "  <header>",
        '    <span class="rescue-status ' + escapar(resultado.status) + '">' + escapar(resultado.status) + "</span>",
        "    <h3>" + escapar(resultado.nome) + "</h3>",
        "  </header>",
        "  <p>" + escapar(resultado.mensagem) + "</p>",
        reiniciar,
        snapshot,
        '  <div class="rescue-acoes">' + desfazer + "</div>",
        detalhes,
        "</article>",
      ].join("");
    });
    alvo.innerHTML = [
      '<div class="rescue-painel">',
      "  <h2>Resultado dos reparos</h2>",
      '  <p class="rescue-meta">' + escapar(resposta.message || "") + " • modo " + escapar(resposta.modo_nome || resposta.modo || "") +
        " • admin: " + (resposta.admin ? "sim" : "não") + "</p>",
      itens.join(""),
      '  <div id="rescue-undo-msg" class="rescue-undo-msg"></div>',
      "</div>",
    ].join("");
  }

  function registrarHistorico(resultado) {
    if (!resultado) return;
    const chave = [
      resultado.gerado_em || "",
      resultado.nivel || "",
      (resultado.problemas || []).length,
    ].join("|");
    if (estado.historico.some((item) => item.chave === chave)) return;
    estado.historico.unshift({
      chave,
      quando: resultado.gerado_em || new Date().toLocaleString("pt-BR"),
      nivel: resultado.nivel_nome || resultado.nivel || "rápido",
      problemas: (resultado.problemas || []).length,
      duracao: resultado.duracao_s,
      resultado,
      reparos: Array.isArray(resultado.reparos_disponiveis) ? resultado.reparos_disponiveis : [],
    });
    estado.historico = estado.historico.slice(0, 5);
  }

  function abrirHistorico(indice) {
    if (estado.analisando) return;
    const item = estado.historico[indice];
    if (!item) return;
    estado.resultado = item.resultado;
    estado.reparos = item.reparos;
    estado.anterior = true;
    estado.resultadoReparos = null;
    estado.selecionados.clear();
    renderTudo();
  }

  function renderHistorico() {
    const alvo = estado.raiz && estado.raiz.querySelector("#rescue-historico");
    if (!alvo) return;
    alvo.hidden = !estado.historico.length;
    if (!estado.historico.length) {
      alvo.innerHTML = "";
      return;
    }
    alvo.innerHTML = [
      '<div class="rescue-painel">',
      '  <div class="rescue-historico__head">',
      '    <h2>Histórico</h2>',
      '    <span class="rescue-meta">Análises recentes</span>',
      "  </div>",
      '  <div class="rescue-historico">',
      estado.historico
        .map(
          (item, indice) =>
            '<article class="rescue-historico__item">' +
            '<span class="rescue-historico__dot" aria-hidden="true"></span>' +
            '<div class="rescue-historico__text">' +
            "<strong>" + escapar(item.problemas) + " problema(s) • nível " + escapar(item.nivel) + "</strong>" +
            "<small>" + escapar(item.quando) +
            (item.duracao !== undefined && item.duracao !== null ? " • " + escapar(item.duracao) + " s" : "") +
            "</small></div>" +
            '<button type="button" class="rescue-btn rescue-btn--mini" data-historico="' + indice + '">Abrir</button>' +
            "</article>"
        )
        .join(""),
      "  </div>",
      "</div>",
    ].join("\n");
  }

  function renderTudo() {
    renderErro();
    renderProgresso();
    renderResultado();
    renderReparos();
    renderExecucao();
    renderHistorico();
  }

  /* ------------------------------------------------------------------ */
  /* Ações                                                               */
  /* ------------------------------------------------------------------ */

  function falhar(erro) {
    estado.analisando = false;
    estado.executando = false;
    if (estado.timer) clearTimeout(estado.timer);
    estado.timer = null;
    estado.erro = erro instanceof Error ? erro.message : String(erro);
    renderTudo();
  }

  async function iniciarAnalise() {
    if (estado.analisando) return;
    estado.analisando = true;
    estado.erro = null;
    estado.resultado = null;
    estado.anterior = false;
    estado.resultadoReparos = null;
    estado.progresso = null;
    estado.selecionados.clear();
    estado.autorizar = false;
    const botao = estado.raiz.querySelector("#rescue-analisar");
    if (botao) botao.disabled = true;
    renderTudo();
    try {
      const resposta = await chamarAPI(ROTAS.analyze, { nivel: estado.nivel });
      estado.jobId = resposta.job_id;
      estado.iniciadoEm = Date.now();
      acompanharJob();
    } catch (erro) {
      const atual = estado.raiz && estado.raiz.querySelector("#rescue-analisar");
      if (atual) atual.disabled = false;
      falhar(erro);
    }
  }

  async function acompanharJob() {
    if (!estado.raiz) return;
    try {
      const status = await chamarAPI(ROTAS.progress, { job_id: estado.jobId });
      if (!estado.raiz) return;
      estado.progresso = status;
      renderProgresso();
      if (status.estado === "concluido") {
        estado.analisando = false;
        estado.resultado = status.resultado;
        estado.reparos = (status.resultado && status.resultado.reparos_disponiveis) || [];
        estado.progresso = null;
        registrarHistorico(estado.resultado);
        const botao = estado.raiz && estado.raiz.querySelector("#rescue-analisar");
        if (botao) botao.disabled = false;
        renderTudo();
        return;
      }
      if (status.estado === "erro") throw new Error(status.erro || "A análise falhou");
      estado.timer = setTimeout(acompanharJob, 600);
    } catch (erro) {
      const botao = estado.raiz && estado.raiz.querySelector("#rescue-analisar");
      if (botao) botao.disabled = false;
      falhar(erro);
    }
  }

  async function carregarUltimaAnalise() {
    try {
      const resposta = await chamarAPI(ROTAS.last);
      if (resposta && resposta.ok && resposta.analise && !estado.resultado) {
        estado.resultado = resposta.analise;
        estado.anterior = true;
        estado.reparos = resposta.analise.reparos_disponiveis || [];
        registrarHistorico(resposta.analise);
        renderResultado();
        renderReparos();
        renderHistorico();
      }
    } catch (_) {
      /* rota ainda não integrada: a página continua funcional */
    }
  }

  function selecionarRecomendados() {
    if (!estado.resultado) return;
    for (const problema of estado.resultado.problemas || []) {
      const reparo = descritorReparo(problema.acao);
      if (!reparo) continue;
      if (reparo.modo === "avancado" && estado.modoReparo === "inteligente") continue;
      estado.selecionados.add(reparo.id);
    }
    renderResultado();
    renderReparos();
  }

  async function executarReparos() {
    if (estado.executando || !estado.selecionados.size) return;
    estado.executando = true;
    estado.erro = null;
    estado.resultadoReparos = null;
    renderTudo();
    try {
      const resposta = await chamarAPI(ROTAS.run, {
        reparos: Array.from(estado.selecionados),
        modo: estado.modoReparo,
        autorizar: estado.autorizar === true,
      });
      estado.resultadoReparos = resposta;
      estado.executando = false;
      renderTudo();
    } catch (erro) {
      estado.executando = false;
      falhar(erro);
    }
  }

  async function desfazerReparo(codificado) {
    let desfazer;
    try {
      desfazer = JSON.parse(decodeURIComponent(codificado));
    } catch (_) {
      return;
    }
    if (!window.confirm("Desfazer este reparo e voltar ao estado anterior?")) return;
    try {
      const resposta = await chamarAPI(ROTAS.undo, { desfazer: desfazer });
      const alvo = estado.raiz && estado.raiz.querySelector("#rescue-undo-msg");
      if (alvo) alvo.textContent = resposta.message || (resposta.ok ? "Desfeito." : "Não foi possível desfazer.");
    } catch (erro) {
      falhar(erro);
    }
  }

  /* ------------------------------------------------------------------ */
  /* Montagem / desmontagem                                              */
  /* ------------------------------------------------------------------ */

  function montar(raiz) {
    if (!raiz) throw new Error("Resgate do PC: elemento raiz ausente");
    estado.raiz = raiz;
    estado.nivel = "rapido";
    estado.resultado = null;
    estado.resultadoReparos = null;
    estado.selecionados.clear();
    estado.reparos = [];
    estado.erro = null;
    estado.autorizar = false;
    estado.modoReparo = "inteligente";
    if (estado.timer) clearTimeout(estado.timer);
    estado.timer = null;
    injetarEstilos(raiz);
    raiz.innerHTML = template();
    aplicarI18n(raiz);

    raiz.addEventListener("click", (evento) => {
      const alvo = evento.target.closest("button");
      if (!alvo) return;
      if (alvo.id === "rescue-analisar") iniciarAnalise();
      else if (alvo.id === "rescue-selecionar-recomendados") selecionarRecomendados();
      else if (alvo.id === "rescue-executar") executarReparos();
      else if (alvo.dataset.acaoSegura) {
        const id = alvo.dataset.acaoSegura;
        if (estado.selecionados.has(id)) estado.selecionados.delete(id);
        else estado.selecionados.add(id);
        renderResultado();
        renderReparos();
      } else if (alvo.dataset.historico !== undefined) {
        abrirHistorico(Number(alvo.dataset.historico));
      } else if (alvo.dataset.desfazer) desfazerReparo(alvo.dataset.desfazer);
    });

    raiz.addEventListener("change", (evento) => {
      const alvo = evento.target;
      if (alvo.matches("[data-reparo]")) {
        const id = alvo.dataset.reparo;
        if (alvo.checked) estado.selecionados.add(id);
        else estado.selecionados.delete(id);
        renderReparos();
      } else if (alvo.matches("input[name='rescue-modo']")) {
        estado.modoReparo = alvo.value;
        estado.autorizar = false;
        if (estado.modoReparo === "inteligente") {
          Array.from(estado.selecionados).forEach((id) => {
            const reparo = descritorReparo(id);
            if (reparo && reparo.modo === "avancado") estado.selecionados.delete(id);
          });
        }
        renderResultado();
        renderReparos();
      } else if (alvo.matches("input[name='rescue-nivel']")) {
        estado.nivel = alvo.value;
      } else if (alvo.id === "rescue-autorizar") {
        estado.autorizar = alvo.checked;
        renderReparos();
      }
    });

    carregarUltimaAnalise();
  }

  function desmontar() {
    if (estado.timer) clearTimeout(estado.timer);
    estado.timer = null;
    estado.raiz = null;
  }

  const pagina = {
    id: "rescue",
    titulo: "Resgate do PC",
    tituloKey: "rescue.title",
    icone: "✚",
    render(host) {
      montar(host);
      return desmontar;
    },
    destroy: desmontar,
  };

  window.CarbonPages = window.CarbonPages || {};
  window.CarbonPages.rescue = {
    id: pagina.id,
    title: pagina.titulo,
    mount: montar,
    unmount: desmontar,
  };
  if (window.CP && typeof window.CP.registerPage === "function") {
    window.CP.registerPage(pagina);
  }
})();
