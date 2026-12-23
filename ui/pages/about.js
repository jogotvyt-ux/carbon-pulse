/* Carbon Pulse - página "Sobre e Atualizações" (A-SOBRE)
 *
 * Interface esperada pelo shell:
 *   CP.registerPage({ id: "about", titulo: "Sobre e Atualizações", icone: "ℹ", render })
 *
 * API local usada (somente 127.0.0.1):
 *   GET  /api/about         -> versão, autor, banco, build do exe e Windows
 *   POST /api/about_export  -> gera o relatório de diagnóstico em txt
 *
 * Nenhum número é inventado: tudo vem da API; campo ausente vira
 * "Não disponível". O changelog abaixo é um resumo fiel da documentação do
 * projeto (Documentation\V0.15-MUDANCAS.md e Documentation\PLANO-V0.2.md).
 */
(function () {
  "use strict";

  const STYLE_ID = "cp-about-style";

  const state = {
    root: null,
    data: null,
    loading: false,
    exporting: false,
    exportResult: null,
    exportError: null,
  };

  /* Resumo honesto da documentação: v0.2 DEMO é a atual; v0.15 é anterior. */
  const CHANGELOG = [
    {
      titulo: "v0.2 DEMO (versão atual)",
      nota: "Resumo do que já está funcionando nesta versão.",
      itens: [
        "200 otimizações catalogadas e 7 perfis prontos, com prévia, riscos, snapshot e desfazer.",
        "Sistema de edições: versão grátis com limites e os painéis Básico (50), Super (85), Extreme Premium (140) e Supreme Carbon (200). Ferramentas fora do plano mostram o convite para desbloquear.",
        "Novas abas: Rede e Internet, Processador (turbo ligar/desligar) e Placa de Vídeo.",
        "Driver Center com fontes oficiais dos fabricantes, relatório e ponto de restauração.",
        "Reaplicar ajustes que o Windows reverteu, página Sobre e exportação de diagnóstico.",
        "Tema de Natal (neve, pisca-pisca e janelinhas) e primeira execução com perguntas simples e modo SUPER LOW-END automático.",
        "Interface renovada e textos em linguagem simples.",
      ],
    },
    {
      titulo: "v0.15 BETA (versão anterior)",
      nota: "Beta de teste publicada antes da v0.2.",
      itens: [
        "Primeiro tema de Natal e as abas Rede, Processador e Vídeo.",
        "Primeira execução mais completa, 148 otimizações e correções variadas.",
      ],
    },
  ];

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
    const value = Number(bytes);
    if (!bytes || !isFinite(value) || value <= 0) return null;
    const units = ["B", "KB", "MB", "GB", "TB"];
    let number = value;
    let index = 0;
    while (number >= 1024 && index < units.length - 1) {
      number /= 1024;
      index += 1;
    }
    return (index === 0 ? Math.round(number) : number.toFixed(1)) + " " + units[index];
  }

  function row(label, value) {
    const text =
      value === null || value === undefined || value === "" ? "Não disponível" : String(value);
    return (
      '<div class="about-row"><dt>' + esc(label) + "</dt><dd>" + esc(text) + "</dd></div>"
    );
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

  function showAlert(kind, message) {
    const alert = el("about-alert");
    if (!alert) return;
    alert.hidden = false;
    alert.className = "about-alert is-" + kind;
    alert.innerHTML =
      '<span class="about-alert-text">' +
      esc(message) +
      "</span>" +
      '<button type="button" class="about-alert-close" aria-label="Fechar" data-action="dismiss-alert">&times;</button>';
  }

  function hideAlert() {
    const alert = el("about-alert");
    if (alert) {
      alert.hidden = true;
      alert.innerHTML = "";
    }
  }

  /* ------------------------------------------------------------------- estilos */

  function injectStyles() {
    if (document.getElementById(STYLE_ID)) return;
    const style = document.createElement("style");
    style.id = STYLE_ID;
    style.textContent = `
.about-page {
  --about-bg: var(--cp-bg, #0a0a0b);
  --about-surface: var(--cp-surface, #121214);
  --about-surface-2: var(--cp-surface-2, #1a1a1e);
  --about-border: var(--cp-border, #2a2a31);
  --about-text: var(--cp-text, #ececef);
  --about-muted: var(--cp-muted, #9b9ba4);
  --about-red: var(--cp-red, #d21f2b);
  background: var(--about-bg);
  color: var(--about-text);
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 18px;
  min-height: 100%;
  box-sizing: border-box;
  font-size: 14px;
}
.about-page *, .about-page *::before, .about-page *::after { box-sizing: border-box; }
.about-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 14px; flex-wrap: wrap; }
.about-title { margin: 0; font-size: 22px; letter-spacing: .3px; }
.about-sub { margin: 5px 0 0; color: var(--about-muted); font-size: 13px; max-width: 70ch; }
.about-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.about-btn {
  background: var(--about-surface-2); color: inherit; border: 1px solid var(--about-border);
  border-radius: 8px; padding: 8px 12px; cursor: pointer; font: inherit; font-size: 13px;
  transition: border-color .15s ease, background .15s ease;
}
.about-btn:hover:not(:disabled) { border-color: var(--about-red); }
.about-btn:disabled { opacity: .45; cursor: not-allowed; }
.about-btn-primary { background: var(--about-red); border-color: transparent; color: #fff; }
.about-btn-primary:hover:not(:disabled) { background: #b51824; }
.about-alert {
  display: flex; justify-content: space-between; align-items: center; gap: 10px;
  padding: 10px 12px; border-radius: 8px; border: 1px solid var(--about-border);
  background: var(--about-surface); font-size: 13px;
}
.about-alert[hidden] { display: none; }
.about-alert.is-error { border-color: rgba(210, 31, 43, .55); background: rgba(210, 31, 43, .1); }
.about-alert-close { background: none; border: 0; color: inherit; font-size: 18px; cursor: pointer; line-height: 1; }
.about-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
.about-card {
  border: 1px solid var(--about-border); border-radius: 12px; background: var(--about-surface);
  padding: 16px; min-width: 0;
}
.about-card-wide { grid-column: 1 / -1; }
.about-eyebrow {
  display: block; text-transform: uppercase; letter-spacing: .12em; font-size: 10px;
  color: var(--about-red); font-weight: 700; margin-bottom: 6px;
}
.about-card h3 { margin: 0 0 10px; font-size: 16px; }
.about-version { margin: 0 0 12px; font-size: 24px; letter-spacing: .3px; }
.about-version span { color: var(--about-red); }
.about-rows {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 10px 18px; margin: 0;
}
.about-row { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.about-row dt {
  font-size: 10px; text-transform: uppercase; letter-spacing: .08em; color: var(--about-muted);
}
.about-row dd { margin: 0; font-size: 13px; overflow-wrap: anywhere; }
.about-muted { color: var(--about-muted); }
.about-small { font-size: 11px; }
.about-change { margin-bottom: 12px; }
.about-change:last-of-type { margin-bottom: 6px; }
.about-change h4 { margin: 0 0 4px; font-size: 14px; }
.about-change ul { margin: 6px 0 0; padding-left: 20px; display: flex; flex-direction: column; gap: 4px; font-size: 13px; }
.about-result {
  display: flex; flex-direction: column; gap: 6px; margin-top: 10px; padding: 10px 12px;
  border-radius: 8px; border: 1px solid var(--about-border);
  background: var(--about-surface-2); font-size: 13px;
}
.about-result.is-ok { border-color: rgba(63, 185, 80, .5); background: rgba(63, 185, 80, .08); }
.about-result.is-error { border-color: rgba(210, 31, 43, .55); background: rgba(210, 31, 43, .1); }
.about-path {
  font-family: Consolas, "Cascadia Mono", monospace; font-size: 12px; overflow-wrap: anywhere;
}
@media (max-width: 900px) {
  .about-grid { grid-template-columns: 1fr; }
  .about-card-wide { grid-column: auto; }
}
`;
    document.head.appendChild(style);
  }

  /* ------------------------------------------------------------------ template */

  function pageTemplate() {
    return `
<section class="about-page">
  <header class="about-head">
    <div>
      <h1 class="about-title">Sobre e Atualizações</h1>
      <p class="about-sub">Versão instalada, o que mudou e o que ainda está planejado. Os dados abaixo vêm do próprio aplicativo.</p>
    </div>
    <div class="about-actions">
      <button type="button" class="about-btn about-btn-primary" id="about-export" data-action="export">Exportar relatório de diagnóstico</button>
    </div>
  </header>

  <div class="about-alert" id="about-alert" role="status" hidden></div>

  <div class="about-grid">
    <article class="about-card about-card-wide" id="about-version">
      <span class="about-eyebrow">Aplicativo</span>
      <p class="about-muted">Carregando informações reais do aplicativo...</p>
    </article>
    <article class="about-card about-card-wide" id="about-changelog"></article>
    <article class="about-card" id="about-export-card"></article>
    <article class="about-card" id="about-credits"></article>
  </div>
</section>`;
  }

  /* ------------------------------------------------------------------ renderização */

  function renderVersion() {
    const target = el("about-version");
    if (!target) return;
    if (!state.data) {
      target.innerHTML =
        '<span class="about-eyebrow">Aplicativo</span>' +
        '<p class="about-muted">' +
        (state.loading
          ? "Carregando informações reais do aplicativo..."
          : "Não foi possível carregar as informações do aplicativo.") +
        "</p>";
      return;
    }
    const data = state.data;
    const exe = data.executable || {};
    const windows = data.windows || {};
    const versao = data.version ? "v" + data.version : "Não disponível";
    target.innerHTML =
      '<span class="about-eyebrow">Aplicativo</span>' +
      '<h2 class="about-version">' +
      esc(data.app || "Carbon Pulse") +
      " <span>" +
      esc(versao) +
      "</span></h2>" +
      '<dl class="about-rows">' +
      row("Autor", data.author) +
      row("Origem da versão", data.version_source) +
      row("Windows", windows.description) +
      row("Python", data.python) +
      row("Modo", data.frozen ? "Executável empacotado" : "Código-fonte (desenvolvimento)") +
      row("Executável", exe.exists ? exe.path : "Não encontrado nesta pasta") +
      row(
        "Data do build do exe",
        exe.build_date
          ? exe.build_date + (exe.build_date_source ? " (" + exe.build_date_source + ")" : "")
          : null
      ) +
      row("Tamanho do exe", formatBytes(exe.size_bytes)) +
      row(
        "Banco de dados",
        data.database
          ? data.database + (data.database_exists ? " (existe)" : " (ainda não criado)")
          : null
      ) +
      row("Pasta de exportação", data.export_dir) +
      "</dl>";
  }

  function renderExport() {
    const target = el("about-export-card");
    if (!target) return;
    const button = el("about-export");
    if (button) {
      button.disabled = state.exporting;
      button.textContent = state.exporting
        ? "Gerando relatório..."
        : "Exportar relatório de diagnóstico";
    }
    let html =
      '<span class="about-eyebrow">Diagnóstico</span>' +
      "<h3>Relatório do PC</h3>" +
      '<p class="about-muted">Gera um arquivo .txt com a versão do Windows, o hardware resumido, os ajustes do histórico e a contagem de itens. O arquivo fica na pasta de exportação do app; nada sai do seu PC.</p>';
    if (state.exportError) {
      html +=
        '<div class="about-result is-error">Não foi possível gerar o relatório: ' +
        esc(state.exportError) +
        "</div>";
    } else if (state.exportResult) {
      html +=
        '<div class="about-result is-ok"><strong>' +
        esc(state.exportResult.message || "Relatório gerado.") +
        "</strong>" +
        '<code class="about-path">' +
        esc(state.exportResult.path || "Não disponível") +
        "</code>" +
        '<span class="about-muted about-small">' +
        esc(formatBytes(state.exportResult.size_bytes) || "") +
        (state.exportResult.generated_at
          ? " • " + esc(state.exportResult.generated_at)
          : "") +
        "</span></div>";
    } else if (state.exporting) {
      html +=
        '<div class="about-result">Gerando o relatório... isso pode demorar enquanto o hardware é lido.</div>';
    }
    target.innerHTML = html;
  }

  function renderChangelog() {
    const target = el("about-changelog");
    if (!target) return;
    target.innerHTML =
      '<span class="about-eyebrow">O que mudou</span>' +
      "<h3>Changelog resumido</h3>" +
      CHANGELOG.map(function (bloco) {
        return (
          '<section class="about-change">' +
          "<h4>" +
          esc(bloco.titulo) +
          "</h4>" +
          (bloco.nota
            ? '<p class="about-muted about-small">' + esc(bloco.nota) + "</p>"
            : "") +
          "<ul>" +
          bloco.itens
            .map(function (item) {
              return "<li>" + esc(item) + "</li>";
            })
            .join("") +
          "</ul></section>"
        );
      }).join("") +
      '<p class="about-muted about-small">Não há verificação automática de atualizações nesta versão. Para o detalhe completo, leia Documentation\\V0.15-MUDANCAS.md e Documentation\\PLANO-V0.2.md no projeto.</p>';
  }

  function renderCredits() {
    const target = el("about-credits");
    if (!target) return;
    target.innerHTML =
      '<span class="about-eyebrow">Créditos</span>' +
      "<h3>CARBON PULSE • @estais_bem_morto</h3>" +
      '<p class="about-muted">Feito com Python (biblioteca padrão) e interface web (HTML/CSS/JS) no WebView2. O servidor local roda em 127.0.0.1 e os dados ficam no seu PC.</p>' +
      '<p class="about-muted about-small">Obrigado por usar o Carbon Pulse. Quando algo aparece como "Não disponível", é porque o Windows não expôs aquele dado.</p>';
  }

  /* -------------------------------------------------------------------- ações */

  async function load() {
    if (state.loading) return;
    state.loading = true;
    renderVersion();
    try {
      state.data = await apiGet("/api/about");
    } catch (error) {
      showAlert(
        "error",
        "Não foi possível carregar as informações do aplicativo: " + error.message
      );
    } finally {
      state.loading = false;
      renderVersion();
    }
  }

  async function exportReport() {
    if (state.exporting) return;
    state.exporting = true;
    state.exportResult = null;
    state.exportError = null;
    renderExport();
    try {
      const result = await apiPost("/api/about_export", {});
      if (!result || result.ok === false) {
        throw new Error((result && result.message) || "A API não gerou o relatório.");
      }
      state.exportResult = result;
      hideAlert();
    } catch (error) {
      state.exportError = error.message;
    } finally {
      state.exporting = false;
      renderExport();
    }
  }

  function handleClick(event) {
    const target = event.target.closest("[data-action]");
    if (!target || !state.root || !state.root.contains(target)) return;
    const action = target.getAttribute("data-action");
    if (action === "export") exportReport();
    else if (action === "dismiss-alert") hideAlert();
  }

  /* --------------------------------------------------------------------- ciclo */

  function mount(root) {
    if (!root) throw new Error("CarbonPages.about.mount: elemento inválido.");
    injectStyles();
    state.root = root;
    root.innerHTML = pageTemplate();
    root.onclick = handleClick;
    renderChangelog();
    renderCredits();
    renderExport();
    load();
  }

  function unmount() {
    if (state.root) {
      state.root.onclick = null;
      state.root.innerHTML = "";
    }
    state.root = null;
    state.data = null;
    state.loading = false;
    state.exporting = false;
    state.exportResult = null;
    state.exportError = null;
  }

  const page = {
    id: "about",
    titulo: "Sobre e Atualizações",
    icone: "ℹ",
    mount: mount,
    render: mount,
    unmount: unmount,
    destroy: unmount,
  };

  window.CarbonPages = window.CarbonPages || {};
  window.CarbonPages.about = page;

  if (window.CP && typeof window.CP.registerPage === "function") {
    window.CP.registerPage({
      id: "about",
      titulo: "Sobre e Atualizações",
      icone: "ℹ",
      render: mount,
      destroy: unmount,
    });
  }

  // Auto-montagem quando o shell já criou o contêiner da página.
  function autoMount() {
    const container = document.getElementById("page-about");
    if (container) mount(container);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", autoMount);
  } else {
    autoMount();
  }
})();
