# 09 — Documentação (A-CHECK-DOCS)

**Projeto:** Carbon Pulse
**Data:** 23/12/2026
**Escopo:** `Documentation\MANUAL-PT-BR.md`, `Documentation\ARQUITETURA.md`, `LEIA-ME.txt`, `CONTRACT.md`
**Método:** cada afirmação dos quatro documentos foi comparada com o código atual (`src`, `ui`, `Installer`). Nenhum arquivo além deste relatório foi alterado.

---

## Veredito rápido

| Documento | Versão declarada | Situação |
|---|---|---|
| `Documentation\MANUAL-PT-BR.md` | **v0.15** | ❌ DESATUALIZADO — versão, identidade, lista de seções, tamanho do exe, texto "nunca abre a rede" |
| `Documentation\ARQUITETURA.md` | **v0.15** | ❌ DESATUALIZADO — versão, identidade, árvore de diretórios, tabela de módulos, tamanho do exe, versão do instalador |
| `LEIA-ME.txt` | **v0.2** | ⚠️ CORRETO na versão e no arroba; INCOMPLETO (não cita edições/limites nem as 200 otimizações) |
| `CONTRACT.md` | **v0.15** | ❌ DESATUALIZADO — versão na identidade e lista de donos de arquivos |

O arroba **@estais_bem_morto** está correto nos quatro documentos (confere com o código). Nenhum documento usa arroba antigo.

---

## 1. Fonte da verdade (código atual)

| Item | Valor atual | Evidência |
|---|---|---|
| Versão | **0.2** | `ui/js/app.js:163` (`CP.version = '0.2'`); `src/server_http.py:174` (`server_version = "CarbonPulse/0.2"`) e `:312`; `Installer/Instalar.ps1:40` (`$Version = "0.2"`); `Installer/setup.iss:7` (`#define AppVersion "0.2"`) |
| Rótulo visível | **v0.2 DEMO** + selo **BETA** | `ui/index.html:341-342` |
| Identidade | **CARBON PULSE v0.2 • @estais_bem_morto** | `ui/index.html:357` (rodapé fixo no canto inferior esquerdo) |
| Autor | **@estais_bem_morto** | `ui/index.html:9`; `Installer/Instalar.ps1:39` |
| Páginas do app | **14** (about, battery, cpu, dashboard, drivers, edition, gpu, network, optimizer, ram, rescue, settings, startup, storage) + aba **Reaplicar** no Otimizador | `ui/pages/*.js`; `src/server_http.py:229-232` |
| Otimizações | **200** | `catalog_a.py` 80 + `catalog_b.py` 68 + `catalog_c.py` 13 + `catalog_d.py` 13 + `catalog_e.py` 13 + `catalog_f.py` 13; união em `src/optimization/engine.py:487-504` |
| Perfis | **7** | `src/optimization/profiles.py:31` (gaming, ultra_leve, economia_bateria, equilibrado, alto_desempenho, silencioso, personalizado) |
| Edições | **5**: Grátis, Básico, Super, Extreme Premium, Supreme Carbon | `src/core/edition.py:101-128` |
| Limites de otimizações | **0 / 50 / 85 / 140 / 200** | `src/core/edition.py:132-138` |
| Recursos (features) | **13** | `src/core/edition.py:41-94` |
| Idiomas | **6** (pt, en, es, fr, de, it) | `src/localization/languages.json`; `ui/pages/settings.js:69-74` |
| Temas | **13** (padrão Blood Carbon) | `ui/js/themes.js:18`; `ui/pages/settings.js:52-64` |
| Tamanho do `CarbonPulse.exe` | **14,5 MB** | medição real do arquivo na raiz do projeto |

> Nuance sobre limites: `max_optimizations` é **exibido** na página de planos (`ui/pages/edition.js:96-99`), mas o bloqueio efetivo por página usa `PAGE_FEATURES` (`ui/js/app.js:21-29`: optimizer, network, battery, cpu, rescue, drivers, about). Não há contagem individual de otimizações bloqueada no motor. A documentação não deve prometer bloqueio por contagem.

---

## 2. Itens pedidos na auditoria

### 2.1 Versão (deve ser 0.2)

| Documento | Onde | Texto atual | Correção |
|---|---|---|---|
| MANUAL | `:1` | `# CARBON PULSE v0.15 — Manual do Usuário` | `# CARBON PULSE v0.2 — Manual do Usuário` |
| MANUAL | `:3` | `**CARBON PULSE v0.15 • @estais_bem_morto**` | `**CARBON PULSE v0.2 • @estais_bem_morto**` |
| MANUAL | `:9` | `> Este manual acompanha a versão **0.15**.` | `> Este manual acompanha a versão **0.2**.` |
| MANUAL | `:123` | `**CARBON PULSE v0.15 • @estais_bem_morto**.` | `**CARBON PULSE v0.2 • @estais_bem_morto**.` |
| MANUAL | `:309` | `**CARBON PULSE v0.15 • @estais_bem_morto** — identidade permanente...` | `**CARBON PULSE v0.2 • @estais_bem_morto** — identidade permanente...` |
| ARQUITETURA | `:1` | `# CARBON PULSE v0.15 — Arquitetura` | `# CARBON PULSE v0.2 — Arquitetura` |
| ARQUITETURA | `:3` | `**CARBON PULSE v0.15 • @estais_bem_morto**` | `**CARBON PULSE v0.2 • @estais_bem_morto**` |
| ARQUITETURA | `:260` | `**CARBON PULSE v0.15 • @estais_bem_morto** (nunca removida).` | `**CARBON PULSE v0.2 • @estais_bem_morto** (nunca removida).` |
| ARQUITETURA | `:274` | `... versão 0.15). Não exige administrador.` | `... versão 0.2). Não exige administrador.` |
| CONTRACT | `:1` | `# CARBON PULSE v0.15 — Contrato de Desenvolvimento` | `# CARBON PULSE v0.2 — Contrato de Desenvolvimento` |
| CONTRACT | `:4` | `Identidade permanente (NUNCA remover): **CARBON PULSE v0.15 • @estais_bem_morto** ...` | `Identidade permanente (NUNCA remover): **CARBON PULSE v0.2 • @estais_bem_morto** ...` |
| LEIA-ME | `:1`, `:71` | `CARBON PULSE v0.2` | ✔ correto |

### 2.2 Seções do app existentes

Páginas atuais (título que aparece na navegação): **Visão geral**, **Sobre e Atualizações**, **Bateria**, **Processador**, **Drivers**, **Planos e Edições**, **Placa de Vídeo**, **Rede e Internet**, **Otimizador** (abas Otimizações / Perfis / **Reaplicar**), **Memória RAM**, **Resgate do PC**, **Inicialização e Processos**, **Armazenamento**, **Configurações**.

| Seção pedida | Evidência no código | MANUAL | ARQUITETURA | LEIA-ME | CONTRACT |
|---|---|---|---|---|---|
| **Rede** | `ui/pages/network.js:837` ("Rede e Internet"); `src/networking/net_tools.py` | ❌ ausente | ⚠️ só "networking" dentro de "..." (`:137`) | ❌ ausente | ❌ ausente |
| **Processador** | `ui/pages/cpu.js:668` ("Processador"); `src/cpu/cpu_center.py` | ❌ ausente | ❌ ausente (nem `src/cpu` na árvore) | ❌ ausente | ❌ ausente |
| **Vídeo** | `ui/pages/gpu.js:992` ("Placa de Vídeo"); `src/gpu/gpu_center.py` | ❌ ausente | ❌ ausente (nem `src/gpu` na árvore) | ❌ ausente | ❌ ausente |
| **Edições** | `ui/pages/edition.js:999` ("Planos e Edições"); `src/core/edition.py` | ❌ ausente | ❌ ausente | ❌ ausente | ❌ ausente |
| **Sobre** | `ui/pages/about.js:471` ("Sobre e Atualizações"); `src/core/about_info.py` | ❌ ausente | ❌ ausente | ❌ ausente | ❌ ausente |
| **Reaplicar** | `ui/pages/optimizer.js:214` (aba "Reaplicar"); rotas `/api/reapply_check` e `/api/reapply` em `src/optimization/engine.py:1294-1295` | ❌ ausente | ❌ ausente | ❌ ausente | ❌ ausente |

A lista de seções do MANUAL (`:135-207`) descreve apenas: Início, Memória RAM, Armazenamento, Inicialização e Processos, Otimizador, Central de Drivers, Resgate do PC, Bateria e Temperatura, Configurações. Além das seis acima, faltam também **Visão geral** com o nome certo (o manual ainda diz "Início") e a página **Planos e Edições** é referenciada indiretamente pelo convite de desbloqueio.

### 2.3 Número de otimizações (200)

Nenhum dos quatro documentos cita o total. O valor real é **200** (6 catálogos: 80+68+13+13+13+13) e **7 perfis**. Documentos que devem ganhar o número: MANUAL (seção do Otimizador), ARQUITETURA (seção de módulos/otimização), LEIA-ME (resumo) e, opcionalmente, CONTRACT (regra de catálogo). Texto sugerido no item 3.1.

### 2.4 Edições e limites

| Edição | Otimizações (limite exibido) | Recursos que adiciona |
|---|---|---|
| Grátis | 0 | hardware, memória RAM, armazenamento, inicialização, configurações |
| Básico | 50 | otimizador |
| Super | 85 | rede, energia |
| Extreme Premium | 140 | jogos, temperatura |
| Supreme Carbon | 200 | resgate, Driver Center, relatórios |

Nenhum dos quatro documentos descreve o sistema de edições, os cinco planos ou os limites. Ver texto sugerido no item 3.1.

### 2.5 Arroba (@estais_bem_morto)

✔ Correto nos quatro documentos e no código (`ui/index.html:9`, `Installer/Instalar.ps1:39`, `src/server_http.py:312`). Nada a corrigir.

---

## 3. Por documento

### 3.1 `Documentation\MANUAL-PT-BR.md` ❌ DESATUALIZADO

| # | Linha | Problema | Correção sugerida |
|---|---|---|---|
| M1 | `:1`, `:3`, `:9`, `:123`, `:309` | Versão 0.15 em vez de 0.2 | Ver tabela 2.1 |
| M2 | `:63` | `~12 MB para o executável` — o exe atual tem 14,5 MB | `Pequeno (~15 MB para o executável, mais dados e backups)` |
| M3 | `:74-86` | Instruções de instalação omitem `-InstallDir`, `-Silent` e `-AcceptTerms`, que existem em `Installer\Instalar.ps1:27-34` | Acrescentar linhas na tabela de opções (texto abaixo) |
| M4 | `:137` | `### 6.1 Início` — a página se chama **Visão geral** (`ui/pages/dashboard.js:41`) | `### 6.1 Visão geral` |
| M5 | `:135-207` | Faltam as seções Processador, Placa de Vídeo, Rede e Internet, Planos e Edições e Sobre e Atualizações | Inserir as seções do bloco abaixo |
| M6 | `:171-178` | Otimizador não cita as 200 otimizações, os 7 perfis, as abas (Otimizações/Perfis) nem **Reaplicar** | Ver bloco abaixo |
| M7 | `:180` | `### 6.6 Central de Drivers` — o título da página é **Drivers** (`ui/pages/drivers.js:1460`) | `### 6.6 Drivers` |
| M8 | `:239` | `Nunca abre a rede: a API local escuta apenas em 127.0.0.1.` — o app faz acesso de saída para conferir chave de plano (`src/core/edition.py:35-37,166-194`) e no teste de velocidade (`src/networking/net_tools.py:52` → speed.cloudflare.com) | Ver bloco abaixo |
| M9 | `:245-253` | Privacidade não menciona os acessos à internet (ativação de chave e teste de velocidade) | Ver bloco abaixo |
| M10 | `:196-200` | `6.8 Bateria e Temperatura` — a página registra-se como "Bateria e Temperatura", mas hoje não entra na navegação (só expõe `window.CarbonPages.battery`; não chama `CP.registerPage`). Ver observação 4.1 | Manter o texto ou ajustar após decisão de UI |
| M11 | `:1-11` | Não menciona que a versão visível é **v0.2 DEMO (beta)** | `> A versão atual é a **0.2 DEMO** (beta).` |

**Texto sugerido (opções do instalador, acrescentar à tabela de `:90-94`):**

```markdown
| `-InstallDir "C:\caminho"` | Instala em outra pasta (padrão: `%LOCALAPPDATA%\Programs\Carbon Pulse`) |
| `-Silent` | Instala sem perguntas (termos e pasta) |
| `-AcceptTerms` | Aceita os termos sem perguntar (usado com `-Silent`) |
```

**Texto sugerido (novas seções do app, inserir em `:135-207`):**

```markdown
### 6.x Processador

- Mostra uso, núcleos e informações reais do processador.
- **Turbo do processador:** liga/desliga o Turbo Boost com aviso de risco,
  exigência de administrador quando necessário, snapshot e Desfazer.

### 6.x Placa de Vídeo

- Dados reais da GPU: modelo, fabricante, driver, data e memória (quando o
  Windows expõe).
- Sem dado real → **“Não disponível”**. Esta página só lê e atualiza dados.

### 6.x Rede e Internet

- Estado da conexão: link, Wi-Fi e DNS.
- Diagnóstico dos ajustes de rede do Windows, com **Corrigir** (snapshot +
  Desfazer).
- **Limpar cache de DNS.**
- **Medir velocidade:** baixa 2 MB de teste e mostra os Mbps medidos
  (usa a internet).

### 6.x Planos e Edições

O Carbon Pulse tem uma edição gratuita e quatro painéis pagos:

| Edição | Otimizações | Destaques |
|---|---|---|
| Grátis | 0 (sem otimizador) | Hardware, RAM, armazenamento, inicialização e configurações |
| Básico | até 50 | Adiciona o Otimizador |
| Super | até 85 | Adiciona Rede, Energia e Bateria |
| Extreme Premium | até 140 | Adiciona Jogos e Temperatura |
| Supreme Carbon | até 200 | Adiciona Resgate, Driver Center e Relatórios |

- A edição ativa fica salva no seu PC.
- Ferramenta fora do plano aparece com cadeado e o convite para desbloquear.
- A chave é conferida online; sem internet, o app avisa e não ativa.

### 6.x Sobre e Atualizações

- Versão atual, changelog (v0.2 DEMO e v0.15 BETA anterior), informações do
  sistema e do Python.
- **Exportar relatório de diagnóstico** (hardware + histórico + ajustes).
- Ainda não há verificação automática de atualizações.
```

**Texto sugerido (Otimizador, substituir/complementar `:171-178`):**

```markdown
### 6.5 Otimizador

- **200 otimizações** em 6 catálogos, cada uma com descrição, risco,
  exigência de administrador e possibilidade de desfazer.
- **7 perfis** prontos (jogos, ultra leve, economia de bateria, equilibrado,
  alto desempenho, silencioso e personalizado).
- Abas: **Otimizações** (catálogo), **Perfis** (aplicar um conjunto) e
  **Reaplicar**.
- Antes de aplicar, o Carbon Pulse tira um **snapshot** do estado original.
- **Reaplicar:** verifica ajustes que o Windows reverteu e permite reaplicá-los
  um a um ou todos, sempre com confirmação.
- Você também pode **reverter** ajustes pelo histórico.
```

**Texto sugerido (substituir `:239`):**

```markdown
- Nunca abre portas de rede no seu PC: a API local escuta apenas em
  `127.0.0.1`. O app só acessa a internet quando você ativa uma chave de plano
  ou mede a velocidade da conexão.
```

**Texto sugerido (acrescentar à privacidade `:245-253`):**

```markdown
- O Carbon Pulse acessa a internet somente quando necessário: conferir a chave
  de ativação de um plano e medir a velocidade da conexão. Nenhum dado pessoal
  é enviado.
```

---

### 3.2 `Documentation\ARQUITETURA.md` ❌ DESATUALIZADO

| # | Linha | Problema | Correção sugerida |
|---|---|---|---|
| A1 | `:1`, `:3`, `:260` | Versão 0.15 | Ver tabela 2.1 |
| A2 | `:90` | `O executável fica em torno de 12 MB` | `O executável fica em torno de 15 MB` |
| A3 | `:105-148` | Árvore de diretórios desatualizada (ver abaixo) | Substituir pelo bloco sugerido |
| A4 | `:131` | `optimization/ (catalog_a, catalog_b, engine, profiles)` | `optimization/ (catalog_a … catalog_f, engine, profiles)` |
| A5 | `:144` | `css/ (base, themes, ram, settings)` | `css/ (base, themes, ram, settings, natal)` |
| A6 | `:145` | `js/ (app, themes)` | `js/ (app, themes, natal)` |
| A7 | `:146-147` | `pages/ (ram, storage, startup, optimizer, drivers, rescue, battery, settings)` | Lista atual com 14 páginas |
| A8 | `:154-178` | Tabela de módulos não inclui `cpu`, `gpu`, `networking`, `edition`, `about_info`; catálogo citado só até `catalog_b` | Acrescentar linhas |
| A9 | `:274` | `versão 0.15` na chave HKCU | `versão 0.2` |
| A10 | (novo) | Não descreve o sistema de edições/limites nem as 200 otimizações | Inserir subseção "Edições e limites" |

**Árvore sugerida (substituir `:105-148`):**

```
Carbon Pulse/
├── CONTRACT.md
├── LEIA-ME.txt
├── CarbonPulse.exe                (artefato instalável)
├── assets/                      (logo, ícone e recursos visuais)
├── data/
│   └── carbonpulse.db           (SQLite, WAL; criado em execução)
├── Documentation/
│   ├── MANUAL-PT-BR.md
│   ├── ARQUITETURA.md
│   ├── SEGURANCA.md
│   ├── PLANO-V0.2.md
│   ├── V0.15-MUDANCAS.md
│   └── V0.2-CHECK/             (relatórios desta auditoria)
├── Installer/
│   ├── Instalar.ps1
│   ├── Desinstalar.ps1
│   ├── INSTALAR.txt
│   ├── TERMOS.txt
│   └── setup.iss
├── scripts/                     (auxiliares de build/execução)
├── src/
│   ├── app.py                   (entrada do app desktop)
│   ├── server_http.py           (roteador HTTP local)
│   ├── core/                    (paths, db, settings_store, regutil, history,
│   │                             first_run, edition, about_info)
│   ├── hardware/                (detect, monitor)
│   ├── cpu/                     (cpu_center)
│   ├── gpu/                     (gpu_center)
│   ├── memory/                  (ram_cleaner)
│   ├── storage/                 (disk_cleaner, files_tools)
│   ├── startup/                 (startup_manager)
│   ├── processes/               (process_manager)
│   ├── optimization/            (catalog_a..catalog_f, engine, profiles)
│   ├── drivers/                 (driver_center)
│   ├── networking/              (net_tools)
│   ├── rescue/                  (pc_rescue)
│   ├── battery/                 (battery_center)
│   ├── thermal/                 (temp_monitor)
│   ├── localization/            (i18n.py, languages.json)
│   └── ...                      (diagnostics, gaming, restoration)
├── Tests/
│   ├── test_<modulo>.py
│   ├── test_geral.py
│   └── RELATORIO-GERAL.md       (gerado pelo test_geral.py)
└── ui/
    ├── index.html
    ├── css/                     (base, themes, ram, settings, natal)
    ├── js/                      (app, themes, natal)
    └── pages/                   (about, battery, cpu, dashboard, drivers, edition,
                                  gpu, network, optimizer, ram, rescue, settings,
                                  startup, storage)
```

**Linhas sugeridas para a tabela de módulos (`:154-178`):**

```markdown
| CPU | `src/cpu/cpu_center.py` | Informações do processador e controle do Turbo Boost |
| GPU | `src/gpu/gpu_center.py` | Informações da placa de vídeo e do driver |
| Rede | `src/networking/net_tools.py` | Status TCP/DNS, correção segura, limpeza de DNS e teste de velocidade |
| Edições | `src/core/edition.py` | Planos, recursos liberados e limites |
| Sobre | `src/core/about_info.py` | Versão, ambiente e relatório de diagnóstico |
```

**Subseção sugerida (após a tabela de módulos):**

```markdown
### Edições e limites

- `src/core/edition.py` define **5 edições**: Grátis, Básico, Super,
  Extreme Premium e Supreme Carbon (13 recursos ao todo).
- Limites divulgados de otimizações: **0 / 50 / 85 / 140 / 200**.
- `ui/js/app.js` (`PAGE_FEATURES`) bloqueia as páginas: Otimizador, Rede,
  Bateria, Processador, Resgate, Drivers e Sobre.
- O Otimizador reúne **200 otimizações** em 6 catálogos
  (`catalog_a`..`catalog_f`) e **7 perfis** (`profiles.py`).
- A chave de ativação é conferida online contra uma lista de hashes; sem
  internet, a ativação é recusada com aviso.
```

---

### 3.3 `LEIA-ME.txt` ⚠️ PARCIALMENTE CORRETO

| # | Linha | Situação |
|---|---|---|
| L1 | `:1`, `:71` | ✔ `CARBON PULSE v0.2` e `@estais_bem_morto` corretos |
| L2 | `:2`, `:9-16` | ✔ Descrição geral confere |
| L3 | `:30-32` | ✔ Requisitos conferem |
| L4 | `:38-43` | ✔ Instalação confere (`Instalar.ps1`, `%LOCALAPPDATA%\Programs\Carbon Pulse`) |
| L5 | `:49-55` | ✔ Comandos de desenvolvimento conferem |
| L6 | `:72-74` | ✔ Tema e 6 idiomas conferem |
| L7 | — | ⚠️ Não cita as **200 otimizações**, os **7 perfis**, a aba **Reaplicar**, as **5 edições/limites** nem as novas páginas (Processador, Placa de Vídeo, Rede e Internet, Sobre e Atualizações, Planos e Edições) |

**Texto sugerido (acrescentar após `:16`):**

```
- Otimizacao: 200 ajustes em 6 catalogos e 7 perfis prontos, com
  "Reaplicar" para o que o Windows reverteu.
- Planos: Gratis, Basico (50), Super (85), Extreme Premium (140) e
  Supreme Carbon (200 otimizacoes). Ativacao em "Planos e Edicoes".
```

---

### 3.4 `CONTRACT.md` ❌ DESATUALIZADO

| # | Linha | Problema | Correção sugerida |
|---|---|---|---|
| C1 | `:1` | Título v0.15 | `# CARBON PULSE v0.2 — Contrato de Desenvolvimento` |
| C2 | `:4` | Identidade v0.15 | `**CARBON PULSE v0.2 • @estais_bem_morto**` |
| C3 | `:14` | `o executável fica ~12 MB` | `o executável fica ~15 MB` |
| C4 | `:42-57` | Lista de donos de arquivos não cobre os arquivos atuais (ver abaixo) | Incluir os itens faltantes |
| C5 | — | Não há regra sobre edições/limites | Opcional: acrescentar a regra abaixo |

**Arquivos atuais fora da lista de donos (`:42-57`):**

- `src/core/edition.py`, `src/core/about_info.py`
- `src/cpu/cpu_center.py`, `src/gpu/gpu_center.py`, `src/networking/net_tools.py`
- `src/optimization/catalog_c.py`, `catalog_d.py`, `catalog_e.py`, `catalog_f.py`
- `ui/pages/about.js`, `cpu.js`, `dashboard.js`, `edition.js`, `gpu.js`, `network.js`
- `ui/css/natal.css`, `ui/js/natal.js`
- `Documentation/PLANO-V0.2.md`, `Documentation/V0.15-MUDANCAS.md`, `Documentation/PLANO-V0.15.md`
- `Installer/setup.iss`, `Installer/TERMOS.txt`

> O dono real de cada um precisa ser confirmado pelo histórico dos agentes; a correção é incluir os arquivos e atribuir ao dono correspondente.

**Regra sugerida (opcional, após `:32`):**

```markdown
## Edições e limites
- 5 edições: Grátis, Básico (50), Super (85), Extreme Premium (140) e
  Supreme Carbon (200 otimizações).
- Página fora do plano mostra o convite para desbloquear; nunca liberar sem
  chave válida. Sem internet, a ativação é recusada com aviso.
```

---

## 4. Observações cruzadas (fora do escopo deste check)

1. `ui/pages/battery.js` e `ui/pages/drivers.js` **não chamam `CP.registerPage`** (só expõem `window.CarbonPages.battery` / `drivers`), então **Bateria** e **Drivers** não aparecem na navegação do shell. Se for intencional, o manual deve explicar como abri-las; se não, é correção de UI.
2. `Documentation\SEGURANCA.md` também declara **v0.15** (`:1`, `:3`, `:154`, `:199`) e diz `versão 0.15` na chave HKCU (`:154`). Fora do escopo desta tarefa, mas deve ser corrigido no mesmo lote.
3. `ui/pages/about.js:12` e `:381` apontam para `Documentation\V0.15-MUDANCAS.md` e `PLANO-V0.2.md`; existe também `PLANO-V0.15.md`. Nada errado, só confirma que a v0.15 é a versão anterior.

---

## 5. Checklist de correção (prioridade)

**P1 (crítico):**
- [ ] MANUAL: versão 0.15 → 0.2 em `:1`, `:3`, `:9`, `:123`, `:309`
- [ ] ARQUITETURA: versão 0.15 → 0.2 em `:1`, `:3`, `:260`, `:274`
- [ ] CONTRACT: versão 0.15 → 0.2 em `:1`, `:4`
- [ ] MANUAL: nova seção "Planos e Edições" + 200 otimizações/7 perfis + Reaplicar

**P2 (importante):**
- [ ] MANUAL: seções Processador, Placa de Vídeo, Rede e Internet, Sobre e Atualizações
- [ ] MANUAL: "Início" → "Visão geral"; "Central de Drivers" → "Drivers"
- [ ] MANUAL: corrigir "Nunca abre a rede" (`:239`) e privacidade (`:245-253`)
- [ ] ARQUITETURA: árvore de diretórios, tabela de módulos e catálogos A-F
- [ ] ARQUITETURA: subseção "Edições e limites"
- [ ] CONTRACT: lista de donos de arquivos

**P3 (polimento):**
- [ ] ~12 MB → ~15 MB (MANUAL `:63`, ARQUITETURA `:90`, CONTRACT `:14`)
- [ ] LEIA-ME: acrescentar 200 otimizações/perfis/edições
- [ ] MANUAL: opções `-InstallDir`, `-Silent`, `-AcceptTerms` do instalador
- [ ] MANUAL: citar "v0.2 DEMO (beta)"
- [ ] SEGURANCA.md (fora do escopo): versão 0.15 → 0.2
