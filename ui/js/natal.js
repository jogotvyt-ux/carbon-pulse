/*
  CARBON PULSE • natal.js
  Decoração do tema de Natal como script independente (IIFE).

  O que faz:
  - Quando <html data-theme="christmas">, cria flocos de neve (.cp-natal-floco),
    um pisca-pisca no topo (.cp-natal-pisca) e janelinhas no rodapé da barra
    lateral (.cp-natal-janela, com neve acumulada em .cp-natal-neve-tampa).
    Fora do tema, remove tudo.
  - Liga/desliga pelos eventos 'cp:themechange', 'carbon:theme' e 'cp:theme'
    (reemissão feita pelo shell), sempre lendo document.documentElement.dataset.theme.

  O que respeita:
  - body.motion-full / motion-reduced / motion-off  → neve só em "full";
  - body.super-low-end                              → sem neve, sem brilho;
  - prefers-reduced-motion: reduce                   → sem animação;
  - document.hidden                                 → pausa (classe cp-natal-pausado),
                                                      retomando ao voltar.

  Consumo:
  - Nenhum laço de requestAnimationFrame: toda a animação é CSS, apenas com
    transform/opacity, rodando no compositor;
  - o JS monta os enfeites uma vez e só reage a tema, movimento e visibilidade;
  - o brilho das luzes e das janelas usa animações declarativas com atrasos
    sorteados, em vez de reescrever estilos a cada quadro.

  Observação sobre #ambient: app.js recria os filhos de #ambient (replaceChildren)
  a cada mudança de movimento, Super Low-End ou resize. Por isso a neve usa uma
  camada própria, com as mesmas convenções (fixa, aria-hidden, pointer-events:
  none), em vez de disputar #ambient.
*/
(() => {
  'use strict';

  const TEMA_NATAL = 'christmas';
  const MAX_FLOCOS = 40;          // teto pedido para os flocos
  const MIN_FLOCOS = 10;
  const ESTILO_ID = 'cp-natal-style';
  const CLASS_PAUSA = 'cp-natal-pausado';

  const estado = {
    ativo: false,
    neve: null,              // camada dos flocos
    pisca: null,             // barra do pisca-pisca
    janelas: null            // caixa das janelinhas
  };

  // Preferência do sistema (o app também a considera em app.js).
  const reduzidoSistema = window.matchMedia
    ? window.matchMedia('(prefers-reduced-motion: reduce)')
    : { matches: false, addEventListener: null, addListener: null };

  /* ---------- utilidades ---------- */

  function criar(tag, classe) {
    const no = document.createElement(tag);
    if (classe) no.className = classe;
    return no;
  }

  function temaAtualEhNatal() {
    return document.documentElement.dataset.theme === TEMA_NATAL;
  }

  // Só anima com movimento "full", sem Super Low-End, sem redução do sistema
  // e com a aba visível.
  function podeAnimar() {
    if (document.hidden) return false;
    const corpo = document.body;
    if (!corpo) return false;
    if (corpo.classList.contains('super-low-end')) return false;
    if (corpo.classList.contains('motion-off') || corpo.classList.contains('motion-reduced')) return false;
    if (reduzidoSistema.matches) return false;
    return true;
  }

  /* ---------- estilo (injetado: o script é independente) ---------- */

  function garantirEstilo() {
    if (document.getElementById(ESTILO_ID)) return;
    const estilo = document.createElement('style');
    estilo.id = ESTILO_ID;
    estilo.textContent = `
/* neve: camada própria, atrás do conteúdo (mesmo papel do #ambient) */
#cp-natal-neve {
  position: fixed;
  inset: 0;
  z-index: 0;
  overflow: hidden;
  pointer-events: none;
  contain: layout paint;
}

/* céu: estrelas fixas + camada que cintila devagar */
#cp-natal-neve::before,
#cp-natal-neve::after {
  content: "";
  position: absolute;
  inset: 0;
  pointer-events: none;
}

#cp-natal-neve::before {
  background-image:
    radial-gradient(1.6px 1.6px at 7% 11%, rgba(255, 255, 255, .75), transparent),
    radial-gradient(1.2px 1.2px at 16% 26%, rgba(216, 243, 255, .6), transparent),
    radial-gradient(2px 2px at 24% 6%, rgba(255, 255, 255, .5), transparent),
    radial-gradient(1.4px 1.4px at 35% 18%, rgba(255, 255, 255, .65), transparent),
    radial-gradient(1.1px 1.1px at 46% 8%, rgba(255, 223, 227, .55), transparent),
    radial-gradient(1.8px 1.8px at 58% 23%, rgba(255, 255, 255, .55), transparent),
    radial-gradient(1.3px 1.3px at 67% 10%, rgba(216, 243, 255, .6), transparent),
    radial-gradient(1.7px 1.7px at 79% 20%, rgba(255, 255, 255, .7), transparent),
    radial-gradient(1.2px 1.2px at 89% 5%, rgba(255, 255, 255, .5), transparent),
    radial-gradient(1.5px 1.5px at 96% 26%, rgba(255, 207, 77, .45), transparent);
  opacity: .85;
}

#cp-natal-neve::after {
  background-image:
    radial-gradient(1.6px 1.6px at 11% 5%, rgba(255, 255, 255, .9), transparent),
    radial-gradient(1.3px 1.3px at 22% 16%, rgba(255, 207, 77, .7), transparent),
    radial-gradient(1.8px 1.8px at 40% 7%, rgba(216, 243, 255, .8), transparent),
    radial-gradient(1.2px 1.2px at 53% 14%, rgba(255, 255, 255, .7), transparent),
    radial-gradient(1.5px 1.5px at 65% 4%, rgba(255, 223, 227, .75), transparent),
    radial-gradient(1.3px 1.3px at 74% 17%, rgba(255, 255, 255, .8), transparent),
    radial-gradient(1.7px 1.7px at 85% 9%, rgba(255, 207, 77, .6), transparent),
    radial-gradient(1.2px 1.2px at 93% 15%, rgba(216, 243, 255, .75), transparent);
  animation: cp-natal-js-cintilar 6.5s ease-in-out infinite;
}

@keyframes cp-natal-js-cintilar {
  0%, 100% { opacity: .1; }
  50% { opacity: .65; }
}

/* flocos: queda em zigue-zague suave (só transform/opacity) */
.cp-natal-floco {
  position: absolute;
  top: -6vh;
  left: var(--cp-floco-x, 50%);
  width: var(--cp-floco-tam, 4px);
  height: var(--cp-floco-tam, 4px);
  border-radius: 50%;
  background: radial-gradient(circle, rgba(255, 255, 255, .98) 0%, rgba(244, 247, 251, .7) 46%, rgba(244, 247, 251, 0) 72%);
  opacity: 0;
  animation: cp-natal-js-queda var(--cp-floco-dur, 12s) linear var(--cp-floco-delay, 0s) infinite;
  will-change: transform, opacity;
}

.cp-natal-floco.cp-natal-floco--po {
  background: radial-gradient(circle, rgba(255, 255, 255, .9) 0%, rgba(244, 247, 251, 0) 70%);
}

.cp-natal-floco.cp-natal-floco--cristal {
  border-radius: 0;
  background: radial-gradient(circle, #fff 0%, rgba(216, 243, 255, .9) 55%, rgba(216, 243, 255, 0) 100%);
  clip-path: polygon(50% 0%, 61% 39%, 100% 50%, 61% 61%, 50% 100%, 39% 61%, 0% 50%, 39% 39%);
}

@keyframes cp-natal-js-queda {
  0% {
    transform: translate3d(0, 0, 0) rotate(0deg);
    opacity: 0;
  }
  8% {
    opacity: var(--cp-floco-opacidade, .85);
  }
  30% {
    transform: translate3d(calc(var(--cp-floco-deriva, 24px) * .35), 33vh, 0) rotate(calc(var(--cp-floco-giro, 0deg) * .3));
  }
  55% {
    transform: translate3d(calc(var(--cp-floco-deriva, 24px) * -.2), 60vh, 0) rotate(calc(var(--cp-floco-giro, 0deg) * .55));
  }
  80% {
    transform: translate3d(calc(var(--cp-floco-deriva, 24px) * .55), 88vh, 0) rotate(calc(var(--cp-floco-giro, 0deg) * .8));
    opacity: var(--cp-floco-opacidade, .85);
  }
  100% {
    transform: translate3d(var(--cp-floco-deriva, 24px), 112vh, 0) rotate(var(--cp-floco-giro, 0deg));
    opacity: 0;
  }
}

/* pisca-pisca: fio de luzes no topo da janela */
.cp-natal-pisca {
  position: fixed;
  top: 0;
  right: 0;
  left: 0;
  z-index: 40;
  display: flex;
  justify-content: space-evenly;
  align-items: flex-start;
  height: 16px;
  overflow: hidden;
  pointer-events: none;
}

.cp-natal-pisca::before {
  content: "";
  position: absolute;
  top: 0;
  right: 0;
  left: 0;
  height: 1px;
  background: linear-gradient(90deg, transparent, rgba(255, 255, 255, .2) 12%, rgba(255, 207, 77, .28) 50%, rgba(255, 255, 255, .2) 88%, transparent);
}

/* brilho que corre pelo fio, bem devagar */
.cp-natal-pisca::after {
  content: "";
  position: absolute;
  top: 0;
  bottom: 0;
  left: -28%;
  width: 28%;
  background: linear-gradient(90deg, transparent, rgba(255, 207, 77, .16), transparent);
  opacity: 0;
  animation: cp-natal-js-fio 9s ease-in-out infinite;
  pointer-events: none;
}

@keyframes cp-natal-js-fio {
  0%, 55% {
    transform: translate3d(0, 0, 0);
    opacity: 0;
  }
  62% {
    opacity: 1;
  }
  100% {
    transform: translate3d(460%, 0, 0);
    opacity: 0;
  }
}

/* luzinhas com halo macio */
.cp-natal-lampada {
  position: relative;
  flex: 0 0 auto;
  width: 7px;
  height: 10px;
  margin-top: 2px;
  border-radius: 50% 50% 46% 46%;
  background: radial-gradient(circle at 35% 28%, rgba(255, 255, 255, .8), transparent 42%), var(--lampada, #ff4d5a);
  box-shadow: 0 0 5px var(--lampada, #ff4d5a), 0 0 12px var(--lampada, #ff4d5a);
  transform-origin: 50% 0;
  animation: cp-natal-js-lampada 2.6s ease-in-out var(--atraso, 0s) infinite;
  will-change: opacity, transform;
}

.cp-natal-lampada::before {
  content: "";
  position: absolute;
  top: 55%;
  left: 50%;
  width: 22px;
  height: 22px;
  margin: -11px 0 0 -11px;
  border-radius: 50%;
  background: radial-gradient(circle, var(--lampada, #ff4d5a) 0%, transparent 62%);
  opacity: .3;
  animation: cp-natal-js-halo 2.6s ease-in-out var(--atraso, 0s) infinite;
  pointer-events: none;
}

@keyframes cp-natal-js-lampada {
  0%, 100% {
    opacity: 1;
    transform: scale(1);
  }
  50% {
    opacity: .34;
    transform: scale(.93);
  }
}

@keyframes cp-natal-js-halo {
  0%, 100% {
    opacity: .32;
    transform: scale(1);
  }
  50% {
    opacity: .08;
    transform: scale(.7);
  }
}

.cp-natal-lampada[data-cor="vermelho"] { --lampada: #ff4d5a; }
.cp-natal-lampada[data-cor="verde"] { --lampada: #3ddc84; }
.cp-natal-lampada[data-cor="dourado"] { --lampada: #ffd166; }
.cp-natal-lampada[data-cor="gelo"] { --lampada: #9fe8ff; }
.cp-natal-lampada[data-cor="doce"] { --lampada: #ffc2cf; }

/* janelinhas: rodapé da barra lateral, com neve acumulada */
.cp-natal-janelas {
  display: flex;
  justify-content: center;
  gap: 9px;
  padding: 10px 4px 2px;
  pointer-events: none;
}

.cp-natal-janela {
  position: relative;
  width: 26px;
  height: 30px;
  min-height: 0;
  border: 2px solid rgba(255, 236, 210, .28);
  border-radius: 7px 7px 3px 3px;
  background:
    linear-gradient(90deg, transparent calc(50% - 1px), rgba(60, 26, 6, .9) calc(50% - 1px), rgba(60, 26, 6, .9) calc(50% + 1px), transparent calc(50% + 1px)),
    linear-gradient(0deg, transparent calc(50% - 1px), rgba(60, 26, 6, .9) calc(50% - 1px), rgba(60, 26, 6, .9) calc(50% + 1px), transparent calc(50% + 1px)),
    radial-gradient(circle at 50% 22%, #ffe6ae, #ffb347 58%, #a63e16 100%);
  box-shadow: 0 0 10px rgba(255, 179, 71, .35), inset 0 0 8px rgba(255, 214, 130, .5);
  opacity: .9;
}

/* marquise vermelha sob a neve */
.cp-natal-janela::before {
  content: "";
  position: absolute;
  top: -6px;
  right: -4px;
  left: -4px;
  height: 5px;
  border-radius: 3px 3px 0 0;
  background: linear-gradient(180deg, rgba(214, 31, 44, .95), rgba(120, 14, 20, .95));
}

/* brilho quente da janela respirando bem devagar */
.cp-natal-janela::after {
  content: "";
  position: absolute;
  inset: -2px;
  border-radius: inherit;
  box-shadow: 0 0 14px rgba(255, 179, 71, .55), inset 0 0 10px rgba(255, 214, 130, .4);
  opacity: .35;
  animation: cp-natal-js-janela 5.5s ease-in-out var(--atraso, 0s) infinite;
  pointer-events: none;
}

@keyframes cp-natal-js-janela {
  0%, 100% { opacity: .25; }
  50% { opacity: .6; }
}

/* neve acumulada na janelinha (mesma classe da versão grande) */
.cp-natal-janela .cp-natal-neve-tampa {
  position: absolute;
  top: -10px;
  right: -6px;
  left: -6px;
  height: 8px;
  border-radius: 999px;
  pointer-events: none;
  filter: none;
  background:
    radial-gradient(5px 5px at 18% 100%, #f4f7fb 60%, transparent 62%),
    radial-gradient(7px 6px at 48% 100%, #f4f7fb 60%, transparent 62%),
    radial-gradient(5px 5px at 78% 100%, #f4f7fb 60%, transparent 62%),
    linear-gradient(180deg, #f4f7fb, #d8f3ff);
}

/* pingentes curtos de gelo */
.cp-natal-janela .cp-natal-neve-tampa::after {
  content: "";
  position: absolute;
  top: 70%;
  right: 8%;
  left: 8%;
  height: 6px;
  background:
    radial-gradient(2px 6px at 12% 0, #f4f7fb 55%, transparent 58%),
    radial-gradient(1.5px 4px at 38% 0, #f4f7fb 55%, transparent 58%),
    radial-gradient(2px 7px at 64% 0, #f4f7fb 55%, transparent 58%),
    radial-gradient(1.5px 4px at 86% 0, #f4f7fb 55%, transparent 58%);
  background-repeat: no-repeat;
  opacity: .8;
}

/* barra lateral recolhida: sem espaço para as janelinhas */
@media (min-width: 861px) {
  body.sidebar-collapsed .cp-natal-janelas { display: none; }
}

/* pausa (aba em segundo plano): sem perder o quadro atual */
body.cp-natal-pausado .cp-natal-floco,
body.cp-natal-pausado .cp-natal-lampada,
body.cp-natal-pausado .cp-natal-lampada::before,
body.cp-natal-pausado .cp-natal-janela::after,
body.cp-natal-pausado .cp-natal-pisca::after,
body.cp-natal-pausado #cp-natal-neve::after,
body.is-hidden .cp-natal-floco,
body.is-hidden .cp-natal-lampada,
body.is-hidden .cp-natal-lampada::before,
body.is-hidden .cp-natal-janela::after,
body.is-hidden .cp-natal-pisca::after,
body.is-hidden #cp-natal-neve::after {
  animation-play-state: paused;
}

/* movimento desligado: tudo aceso, nada piscando */
body.motion-off .cp-natal-floco,
body.motion-off .cp-natal-lampada,
body.motion-off .cp-natal-lampada::before,
body.motion-off .cp-natal-janela::after,
body.motion-off .cp-natal-pisca::after,
body.motion-off #cp-natal-neve::after {
  animation: none;
}

body.motion-off #cp-natal-neve {
  display: none;
}

body.motion-off .cp-natal-lampada {
  opacity: .9;
  will-change: auto;
}

body.motion-off .cp-natal-lampada::before {
  opacity: .15;
}

body.motion-off .cp-natal-pisca:not(:empty)::after {
  opacity: 0;
}

/* movimento reduzido: brilho bem mais lento (a neve nem é montada) */
body.motion-reduced .cp-natal-floco {
  animation-duration: calc(var(--cp-floco-dur, 12s) * 1.8);
}

body.motion-reduced .cp-natal-lampada,
body.motion-reduced .cp-natal-lampada::before {
  animation-duration: 4.4s;
}

body.motion-reduced .cp-natal-janela::after {
  animation-duration: 9s;
}

body.motion-reduced .cp-natal-pisca::after {
  animation-duration: 16s;
}

/* Super Low-End: sem brilhos caros */
body.super-low-end #cp-natal-neve {
  display: none;
}

body.super-low-end .cp-natal-lampada {
  animation: none;
  opacity: .9;
  box-shadow: none;
  will-change: auto;
}

body.super-low-end .cp-natal-lampada::before {
  display: none;
}

body.super-low-end .cp-natal-janela {
  box-shadow: none;
}

body.super-low-end .cp-natal-janela::after {
  display: none;
}

body.super-low-end .cp-natal-janela .cp-natal-neve-tampa {
  background: #f4f7fb;
}

body.super-low-end .cp-natal-janela .cp-natal-neve-tampa::after {
  display: none;
}

body.super-low-end .cp-natal-pisca:not(:empty)::after {
  display: none;
}

/* Preferência do sistema por menos movimento. */
@media (prefers-reduced-motion: reduce) {
  #cp-natal-neve {
    display: none;
  }

  .cp-natal-floco,
  .cp-natal-lampada,
  .cp-natal-lampada::before,
  .cp-natal-janela::after,
  .cp-natal-pisca::after {
    animation: none;
    will-change: auto;
  }

  .cp-natal-lampada {
    opacity: .9;
  }

  .cp-natal-lampada::before {
    opacity: .15;
  }
}
`;
    document.head.appendChild(estilo);
  }

  /* ---------- montagem dos enfeites ---------- */

  const CORES_LAMPADA = ['vermelho', 'verde', 'dourado', 'gelo', 'doce'];

  function montarPisca() {
    const barra = criar('div', 'cp-natal-pisca');
    barra.setAttribute('aria-hidden', 'true');

    // A quantidade acompanha a largura, com teto para não pesar.
    const total = Math.min(30, Math.max(14, Math.round((window.innerWidth || 1024) / 56)));
    const fragmento = document.createDocumentFragment();
    for (let i = 0; i < total; i += 1) {
      const lampada = criar('span', 'cp-natal-lampada');
      lampada.dataset.cor = CORES_LAMPADA[i % CORES_LAMPADA.length];
      // Atraso escalonado: as luzes piscam fora de compasso, sem custo de JS.
      lampada.style.setProperty('--atraso', ((i % 7) * 0.37).toFixed(2) + 's');
      fragmento.appendChild(lampada);
    }
    barra.appendChild(fragmento);
    document.body.appendChild(barra);
    estado.pisca = barra;
  }

  function montarJanelas() {
    const barraLateral = document.getElementById('sidebar');
    if (!barraLateral) return;
    const caixa = criar('div', 'cp-natal-janelas');
    caixa.setAttribute('aria-hidden', 'true');
    for (let i = 0; i < 3; i += 1) {
      const janela = criar('span', 'cp-natal-janela');
      janela.style.setProperty('--atraso', (i * 1.4).toFixed(1) + 's');
      janela.appendChild(criar('span', 'cp-natal-neve-tampa'));
      caixa.appendChild(janela);
    }
    // Rodapé da barra lateral: depois das ferramentas rápidas.
    barraLateral.appendChild(caixa);
    estado.janelas = caixa;
  }

  // Um floco com profundidade: os maiores (perto) caem mais rápido e são
  // mais opacos; os pequenos (longe) ficam lentos e apagados. Isso dá
  // sensação de camadas sem custo nenhum de JS durante a animação.
  function criarFloco() {
    const el = criar('span', 'cp-natal-floco');
    const profundidade = Math.random();          // 0 = longe, 1 = perto
    const sorteio = Math.random();

    if (sorteio > 0.86) el.classList.add('cp-natal-floco--cristal');
    else if (sorteio > 0.56) el.classList.add('cp-natal-floco--po');

    const tam = 2 + profundidade * 7 + Math.random() * 2;      // 2–11 px
    const dur = 19 - profundidade * 10 + Math.random() * 5;    // perto cai mais rápido
    const opac = 0.28 + profundidade * 0.58;
    const deriva = Math.random() * 90 - 45;
    const giro = el.classList.contains('cp-natal-floco--cristal')
      ? 160 + Math.random() * 200
      : 0;

    el.style.setProperty('--cp-floco-x', (Math.random() * 100).toFixed(2) + '%');
    el.style.setProperty('--cp-floco-tam', tam.toFixed(1) + 'px');
    el.style.setProperty('--cp-floco-dur', dur.toFixed(1) + 's');
    el.style.setProperty('--cp-floco-delay', (-Math.random() * dur).toFixed(1) + 's');
    el.style.setProperty('--cp-floco-deriva', deriva.toFixed(0) + 'px');
    el.style.setProperty('--cp-floco-opacidade', opac.toFixed(2));
    el.style.setProperty('--cp-floco-giro', giro.toFixed(0) + 'deg');
    return el;
  }

  function montarNeve() {
    if (estado.neve) return;
    const largura = window.innerWidth || 1024;

    const camada = criar('div');
    camada.id = 'cp-natal-neve';
    camada.setAttribute('aria-hidden', 'true');

    const total = Math.min(MAX_FLOCOS, Math.max(MIN_FLOCOS, Math.round(largura / 48)));
    const fragmento = document.createDocumentFragment();
    for (let i = 0; i < total; i += 1) {
      fragmento.appendChild(criarFloco());
    }
    camada.appendChild(fragmento);
    document.body.appendChild(camada);
    estado.neve = camada;
  }

  function limparNeve() {
    if (estado.neve) {
      estado.neve.remove();
      estado.neve = null;
    }
  }

  function sincronizarAnimacao() {
    if (!estado.ativo) return;

    // Aba escondida: pausa sem desmontar; as animações CSS param na hora.
    document.body.classList.toggle(CLASS_PAUSA, document.hidden);
    if (document.hidden) return;

    // Fora de "full", "reduced" ou com redução do sistema: sem neve animada.
    if (podeAnimar()) montarNeve();
    else limparNeve();
  }

  /* ---------- ligar/desligar pelo tema ---------- */

  function ativar() {
    if (estado.ativo) return;
    garantirEstilo();
    estado.ativo = true;
    montarPisca();
    montarJanelas();
    sincronizarAnimacao();
  }

  function desativar() {
    if (!estado.ativo) return;
    estado.ativo = false;
    limparNeve();
    document.body.classList.remove(CLASS_PAUSA);
    if (estado.pisca) {
      estado.pisca.remove();
      estado.pisca = null;
    }
    if (estado.janelas) {
      estado.janelas.remove();
      estado.janelas = null;
    }
  }

  function sincronizarTema() {
    if (temaAtualEhNatal()) ativar();
    else desativar();
  }

  /* ---------- eventos ---------- */

  function ligarEventos() {
    const aoTrocarTema = () => sincronizarTema();
    document.addEventListener('cp:themechange', aoTrocarTema);
    document.addEventListener('carbon:theme', aoTrocarTema);
    document.addEventListener('cp:theme', aoTrocarTema); // reemissão do shell
    document.addEventListener('cp:motion', sincronizarAnimacao);
    document.addEventListener('cp:lowend', sincronizarAnimacao);
    document.addEventListener('visibilitychange', sincronizarAnimacao);
    if (reduzidoSistema.addEventListener) reduzidoSistema.addEventListener('change', sincronizarAnimacao);
    else if (reduzidoSistema.addListener) reduzidoSistema.addListener(sincronizarAnimacao);
  }

  /* ---------- inicialização ---------- */

  function iniciar() {
    ligarEventos();
    sincronizarTema();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', iniciar, { once: true });
  } else {
    iniciar();
  }
})();
