# CARBON PULSE v0.15 BETA — O que entra nesta versão

**CARBON PULSE • @estais_bem_morto** — beta da v0.2. A v0.2 continua planejada em
`PLANO-V0.2.md`; esta versão concentra tudo o que foi feito até agora.

## App
- **Tema de Natal** (`christmas`) como padrão: neve caindo, pisca-pisca,
  janelinhas com neve acumulada (`ui/css/natal.css` + `ui/js/natal.js`).
- **Aba Rede e Internet** (`src/networking/net_tools.py` + `ui/pages/network.js`):
  estado da conexão, ajuste da janela TCP com botão de consertar (com
  histórico/desfazer), limpar cache DNS, medir velocidade.
- **Aba Processador** (`src/cpu/cpu_center.py` + `ui/pages/cpu.js`):
  informações da CPU e ligar/desligar o turbo com confirmação.
- **Aba Placa de Vídeo** (`src/gpu/gpu_center.py` + `ui/pages/gpu.js`):
  informações reais da GPU, driver, resolução e status.
- **Primeira execução mais elaborada** (`src/core/first_run.py`): perguntas
  extras com explicações simples (uso do PC, objetivo, tema, dicas, experiência).
- **Versão 0.15** em toda a identidade do app.

## Site (`site/`)
- Landing page natalina animada (neve, pisca-pisca, Papai Noel passando a cada
  10 s atrás das frases, janelinhas com neve).
- Seções: visão geral, história das versões, v0.1 em detalhe, novidades da
  v0.15, futuro v0.2, segurança, como funciona, FAQ, explicação para crianças,
  bastidores, como comprar e o Natal dentro do app.
- Textos revisados (relatório em `site/conteudo/REVISAO-TEXTOS.md`).

## Pendências conhecidas
- Convite real do Discord nos botões "Compre agora" (hoje: link de exemplo).
- Rebuild do `CarbonPulse.exe` e cópia para `Downloads\Carbon Pulse Versões\v0.15`.
