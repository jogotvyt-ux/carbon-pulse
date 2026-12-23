# CARBON PULSE v0.2 — Plano de Atualização

**CARBON PULSE • @estais_bem_morto** — plano de trabalho. Nada é executado antes da aprovação.

---

## 1. Objetivo

Atualizar o Carbon Pulse de **v0.1 → v0.2** com:

1. O app **funcionando e testado no PC atual** (o v0.1 foi feito em outro PC, antes do
   format).
2. Novas funções reais que resolvem problemas já vividos com este notebook.
3. Documentação, testes e identidade (`@estais_bem_morto`) preservadas.

## 2. Estado atual (levantado em 21/12/2026)

| Item | Situação |
|---|---|
| `uv` / Python 3.13 | **Ausentes** neste PC (formatação recente) |
| `src/networking/` | **Vazio** — módulo nunca construído |
| TODOs/FIXME no código | **20** |
| Ocorrências de "0.1" | **83** (contrato, manual, UI, instalador, build) |
| Testes existentes | 14 arquivos em `Tests/` (ainda não executados neste PC) |
| Build do exe | `scripts/build.ps1` (uv + PyInstaller onefile, ~12 MB) |

## 3. Fases

### Fase A — Preparar o ambiente (sem mudar o app)
1. Instalar `uv` (winget: `astral-sh.uv`).
2. Rodar a suíte: `uv run --no-project --python 3.13 python Tests\test_geral.py`.
3. Registrar o relatório inicial (PASS/FAIL) em `Tests/RELATORIO-GERAL.md`.

### Fase B — Corrigir o que estiver quebrado
- Corrigir falhas de teste e bugs reais encontrados.
- Triagem dos 20 TODOs: corrigir os que afetam função; remover os disfarçados.

### Fase C — Novas funções (escopo a aprovar)
- **C1. Rede & Internet** (`src/networking/` + página `ui/pages/network.js`):
  - Teste de velocidade (download/ping) só com stdlib.
  - Diagnóstico TCP (janela de recebimento, RSC, timestamps) com **Corrigir**,
    snapshot e **Desfazer**.
  - Limpar cache DNS / info do Wi-Fi (velocidade do link, sinal).
- **C2. Turbo Boost no Otimizador**: ajuste "Turbo do processador" (ligar/desligar)
  com os mesmos padrões do catálogo (risco, admin, desfazer).
- **C3. "Reaplicar ajustes"**: botão que reaplica ajustes que o sistema reverteu
  (caso real: o SnyX OS volta a janela TCP e o turbo ao padrão).
- **C4. Página Sobre/Atualizações**: versão, changelog e "exportar relatório de
  diagnóstico" (hardware + ajustes + histórico).
- **C5. Polimento visual**: tema novo opcional e revisão dos textos.

### Fase D — Empacotar a v0.2
1. Bump de versão: `0.1 → 0.2` nas 83 ocorrências (contrato, manual, UI, instalador,
   `CarbonPulse.exe`).
2. `CHANGELOG.md` com o que mudou.
3. Rebuild: `scripts/build.ps1` → novo `CarbonPulse.exe`.
4. Rodar a suíte completa de novo e anexar o relatório.

## 4. Critérios de aceite

- [ ] Suíte de testes 100% PASS no PC atual.
- [ ] Todas as funções novas têm teste próprio em `Tests/` e passam.
- [ ] Toda ação nova que altera o Windows tem snapshot + histórico + Desfazer.
- [ ] Nenhuma regra inegociável do contrato violada (Defender/Firewall/Windows Update
      intactos; sem apagar arquivos pessoais; processos críticos protegidos).
- [ ] Identidade **CARBON PULSE • @estais_bem_morto** preservada na UI.
- [ ] `CarbonPulse.exe` v0.2 gerado e instalável (`Installer\Instalar.ps1`).
- [ ] Manual e arquitetura atualizados.

## 5. Riscos e cuidados

| Risco | Mitigação |
|---|---|
| Rebuild depende de internet para baixar PyInstaller/pywebview via uv | Baixar uma vez; depois cache local |
| Novas funções de rede/power mexem no Windows | Snapshot + histórico + desfazer, como no contrato |
| Ajustes revertidos pelo sistema customizado (SnyX OS) | C3 cobre isso explicitamente |
| Regressão em módulo antigo | Rodar a suíte antes e depois de cada fase |

## 6. Ordem de execução proposta

`A → B → (C1, C2, C3 conforme aprovação) → C4 → C5 → D`
