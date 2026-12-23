# CARBON PULSE v0.15 — Arquitetura

**CARBON PULSE v0.15 • @estais_bem_morto** — documento técnico interno.

Este documento descreve a organização do código, o caminho de uma ação desde a
interface até o sistema operacional e a justificativa da stack escolhida no
`CONTRACT.md`.

---

## 1. Visão geral

O Carbon Pulse é um aplicativo desktop para Windows com duas camadas:

1. **Interface (UI):** HTML, CSS e JavaScript renderizados dentro de um
   **WebView2** (motor do Microsoft Edge), em uma janela desktop nativa.
2. **Backend:** um processo **Python 3.13** que:
   - sobe um **servidor HTTP local** escutando exclusivamente em
     `127.0.0.1`;
   - serve a UI;
   - expõe uma API JSON em `/api/...`;
   - executa as ações reais no Windows via **PowerShell, WMI e registro**
     (`winreg`) sempre que a biblioteca padrão do Python não cobre a tarefa;
   - persiste estado, configurações e histórico em **SQLite**.

O aplicativo é distribuído para o usuário final como `CarbonPulse.exe` e
instalado em `%LOCALAPPDATA%\Programs\Carbon Pulse`.

```
┌──────────────────────────────────────────────────────────────────────┐
│  WebView2 (janela desktop)                                            │
│  ui/index.html + ui/css/*.css + ui/js/*.js + ui/pages/*.js            │
└───────────────────────────────┬──────────────────────────────────────┘
                                │ fetch HTTP (JSON)
                                ▼
┌──────────────────────────────────────────────────────────────────────┐
│  Servidor HTTP local  —  src/server_http.py                           │
│  • bind exclusivo em 127.0.0.1                                        │
│  • POST exige header  X-Carbon: 1                                     │
│  • roteia /api/<nome> para o módulo dono                              │
└───────────────────────────────┬──────────────────────────────────────┘
                                │ routes() -> {"/api/<nome>": callable}
                                ▼
┌──────────────────────────────────────────────────────────────────────┐
│  Módulos de ferramenta (src/<area>/*.py)                              │
│  • recebem payload dict (POST) ou nada (GET)                          │
│  • validam, medem, decidem, registram histórico                       │
└───────────────┬───────────────────────────────┬──────────────────────┘
                │                               │
                ▼                               ▼
┌───────────────────────────────┐   ┌──────────────────────────────────┐
│  SQLite (data/carbonpulse.db)  │   │  Sistema operacional Windows     │
│  WAL, histórico, ajustes      │   │  PowerShell • WMI/CIM • Registro  │
└───────────────────────────────┘   └──────────────────────────────────┘
```

---

## 2. Stack

| Camada | Tecnologia | Observação |
|---|---|---|
| Backend | Python 3.13 via `uv` | Somente biblioteca padrão; `--with` apenas quando indispensável |
| Servidor | `http.server` (stdlib) | Escuta só em `127.0.0.1` |
| Interface | HTML/CSS/JS | Sem Electron; renderizada no WebView2 |
| Janela desktop | WebView2 + `.exe` | Runtime presente no Windows 11 e na maioria dos Windows 10 |
| Banco | SQLite (`sqlite3`) | `data/carbonpulse.db` em modo WAL |
| Acesso ao Windows | PowerShell, WMI/CIM, `winreg` | Executados pelo backend, nunca pelo navegador |
| Distribuição | `CarbonPulse.exe` + `Installer\Instalar.ps1` | Instalação por usuário (HKCU), sem exigir admin |

---

## 3. Justificativa da stack (por que não Tauri)

Esta decisão foi tomada a partir do ambiente real de desenvolvimento e está
registrada no `CONTRACT.md`:

- **Tauri exige Rust e Git**, e este PC **não tem Rust nem Git** instalados.
  Sem a toolchain Rust não há como compilar o shell Tauri, e sem Git o fluxo
  de dependências e atualização fica inviável.
- **Node existe**, mas **sem permissão para executar scripts** neste ambiente
  (política de execução do PowerShell/Windows aplicada ao `npm`/`node`), o
  que inviabiliza o ecossistema de build front-end que normalmente acompanha
  Tauri (e também inviabiliza Electron).
- **O runtime do WebView2 já está instalado**, então a mesma tecnologia de
  renderização que o Tauri usaria no Windows pode ser aproveitada diretamente,
  com uma janela hospedando a UI.
- **Python 3.13 está disponível via `uv`**, com toda a biblioteca padrão
  necessária (HTTP local, SQLite, subprocess, `winreg`, JSON).
- **O executável fica em torno de 12 MB e consome pouca RAM**, atendendo à
  regra de baixo consumo do contrato: nada de Electron (centenas de MB),
  nada de servidor externo, nada de processos em segundo plano além do
  necessário.

Resumo: a stack escolhida entrega o mesmo resultado visual e funcional de um
app desktop moderno no Windows, com o ambiente que este PC realmente possui,
sem depender de Rust, Git ou de um runtime pesado.

---

## 4. Estrutura de diretórios e donos

O `CONTRACT.md` define a divisão de arquivos entre os agentes. Estrutura final:

```
Carbon Pulse/
├── CONTRACT.md
├── LEIA-ME.txt
├── CarbonPulse.exe                (artefato instalável)
├── assets/                      (logo e recursos visuais)
├── data/
│   └── carbonpulse.db           (SQLite, WAL; criado em execução)
├── Documentation/
│   ├── MANUAL-PT-BR.md
│   ├── ARQUITETURA.md
│   └── SEGURANCA.md
├── Installer/
│   ├── Instalar.ps1
│   ├── Desinstalar.ps1
│   └── INSTALAR.txt
├── scripts/                     (auxiliares de build/execução)
├── src/
│   ├── app.py                   (entrada do app desktop)
│   ├── server_http.py           (roteador HTTP local)
│   ├── core/                    (paths, db, settings_store, regutil, history, first_run)
│   ├── hardware/                (detect, monitor)
│   ├── memory/                  (ram_cleaner)
│   ├── storage/                 (disk_cleaner, files_tools)
│   ├── startup/                 (startup_manager)
│   ├── processes/               (process_manager)
│   ├── optimization/            (catalog_a, catalog_b, engine, profiles)
│   ├── drivers/                 (driver_center)
│   ├── rescue/                  (pc_rescue)
│   ├── battery/                 (battery_center)
│   ├── thermal/                 (temp_monitor)
│   ├── localization/            (i18n, languages.json)
│   └── ...                      (restoration, diagnostics, gaming, networking)
├── Tests/
│   ├── test_<modulo>.py
│   ├── test_geral.py
│   └── RELATORIO-GERAL.md       (gerado pelo test_geral.py)
└── ui/
    ├── index.html
    ├── css/                     (base, themes, ram, settings)
    ├── js/                      (app, themes)
    └── pages/                   (ram, storage, startup, optimizer, drivers,
                                  rescue, battery, settings)
```

---

## 5. Módulos e responsabilidades

| Módulo | Arquivos | Responsabilidade |
|---|---|---|
| Núcleo | `src/core/paths.py` | Caminhos base (`BASE`, `DB_FILE`, `BACKUP_DIR`, `EXPORT_DIR`, `UI_DIR`) e `ensure_dirs()` |
| Núcleo | `src/core/db.py` | Conexão SQLite (WAL), `get_setting`/`set_setting`, `add_history`, `query` |
| Núcleo | `src/core/settings_store.py` | Preferências do usuário (tema, idioma, etc.) |
| Núcleo | `src/core/regutil.py` | `reg_get`, `reg_set`, `reg_del`, `snapshot`, `restore_snapshot`, `backup_reg` |
| Núcleo | `src/core/history.py` | Histórico de alterações e operações de desfazer |
| Núcleo | `src/core/first_run.py` | Detecção de primeira execução e configuração inicial |
| Hardware | `src/hardware/detect.py` | Detecção de CPU, memória, discos, GPU e sistema |
| Hardware | `src/hardware/monitor.py` | Medições ao vivo (uso, temperatura quando disponível) |
| Memória | `src/memory/ram_cleaner.py` | Liberação segura de memória de trabalho |
| Armazenamento | `src/storage/disk_cleaner.py` | Análise e limpeza de temporários/cache |
| Armazenamento | `src/storage/files_tools.py` | Ferramentas de arquivos (nunca em pastas pessoais) |
| Inicialização | `src/startup/startup_manager.py` | Itens de inicialização do Windows |
| Processos | `src/processes/process_manager.py` | Listagem e encerramento seguro de processos |
| Otimização | `src/optimization/catalog_a.py`, `catalog_b.py` | Catálogo de ajustes com explicação, risco e desfazer |
| Otimização | `src/optimization/engine.py` | Aplicação/validação/reversão dos ajustes |
| Otimização | `src/optimization/profiles.py` | Perfis prontos (agrupamentos de ajustes) |
| Drivers | `src/drivers/driver_center.py` | Diagnóstico e manutenção de drivers |
| Resgate | `src/rescue/pc_rescue.py` | Ferramentas de recuperação e reparo do PC |
| Bateria | `src/battery/battery_center.py` | Estado e saúde da bateria |
| Térmica | `src/thermal/temp_monitor.py` | Sensores de temperatura |
| Localização | `src/localization/i18n.py` + `languages.json` | 6 idiomas; PT-BR padrão |
| UI | `ui/index.html`, `ui/js/app.js` | Shell, navegação e chaves `data-i18n` |
| Temas | `ui/css/themes.css`, `ui/js/themes.js` | Tema padrão Blood Carbon e demais temas |

---

## 6. Fluxo de uma ação (UI → HTTP local → módulo → Windows)

Exemplo: o usuário clica em **“Limpar memória RAM”**.

1. **UI** (`ui/pages/ram.js`) monta um `fetch` para
   `POST http://127.0.0.1:<porta>/api/ram_clean`, com corpo JSON e o header
   `X-Carbon: 1`.
2. **Servidor** (`src/server_http.py`):
   - confere se a requisição vem de `127.0.0.1` e, em POST, se `X-Carbon: 1`
     está presente;
   - localiza a rota no dicionário unificado de `routes()` dos módulos;
   - chama `ram_cleaner.routes()["/api/ram_clean"](payload)`.
3. **Módulo** (`src/memory/ram_cleaner.py`):
   - valida o `payload`;
   - mede o estado atual (WMI/PowerShell quando necessário);
   - aplica a limpeza respeitando a lista de processos críticos;
   - grava no histórico SQLite o que foi feito (com snapshot quando há
     alteração de estado);
   - devolve `{"ok": true, "message": "...", ...dados}`.
4. **Servidor** serializa a resposta em JSON.
5. **UI** atualiza números e mensagens; nada é inventado: se a medição não
   estiver disponível, mostra **“Não disponível”**.

Acesso ao Windows acontece **somente no backend**. A UI nunca tem permissão
para executar comandos, tocar no registro ou abrir processos.

---

## 7. Contratos entre módulos

Definidos no `CONTRACT.md`:

- **Rotas:** cada módulo de ferramenta expõe
  `def routes() -> dict[str, callable]`, mapeando `"/api/<nome>"` para funções
  que recebem `payload: dict` (POST) ou nenhum argumento (GET).
- **Resposta JSON:** `{"ok": bool, "message": str, ...dados}`.
- **Persistência:** use sempre `src/core/db.py`:
  `get_setting(k, default)`, `set_setting(k, v)`,
  `add_history(action, detail, undo_json, status)`, `query(sql, params)`.
- **Caminhos:** use sempre `src/core/paths.py`:
  `BASE`, `DB_FILE`, `BACKUP_DIR`, `EXPORT_DIR`, `UI_DIR`, `ensure_dirs()`.
- **Registro:** use sempre `src/core/regutil.py`:
  `reg_get`, `reg_set`, `reg_del`, `snapshot`, `restore_snapshot`, `backup_reg`.
- **Documentação:** cada módulo tem docstring em PT-BR e testes em
  `Tests/test_<modulo>.py` escritos e executados pelo próprio agente dono.

---

## 8. Persistência

- Banco único: `data/carbonpulse.db` (SQLite, modo **WAL**).
- Tabelas de configurações e de histórico compartilhadas por todos os módulos.
- Antes de alterar algo no sistema, o módulo salva um **snapshot do estado
  original**; o histórico guarda o suficiente para **desfazer** quando possível.
- Backups de registro e arquivos vão para `BACKUP_DIR`; exportações do usuário
  vão para `EXPORT_DIR` (ambos definidos em `src/core/paths.py`).
- Não há nuvem, conta ou sincronização: o banco é local ao usuário.

---

## 9. Segurança de rede

- O servidor HTTP faz **bind explícito em `127.0.0.1`** (loopback). Nenhuma
  interface de rede externa é exposta.
- **POST exige o header `X-Carbon: 1`**, o que reduz requisições acidentais de
  páginas abertas em outros contextos do navegador.
- Sem TLS porque não há tráfego saindo da máquina; o canal é o loopback.
- A UI é servida pelo mesmo servidor local; não há CDN nem recurso remoto
  obrigatório.

Detalhes de princípios de segurança em `Documentation/SEGURANCA.md`.

---

## 10. Interface, identidade e localização

- Janela única com navegação lateral e área de conteúdo.
- Identidade permanente no canto inferior esquerdo:
  **CARBON PULSE v0.15 • @estais_bem_morto** (nunca removida).
- Tema padrão **Blood Carbon** (preto/AMOLED, vermelho-sangue, vermelho neon,
  cinza metálico); temas adicionais em `ui/css/themes.css`.
- UI em PT-BR com chaves i18n (`data-i18n`); 6 idiomas em
  `src/localization/languages.json`.
- Logo original preservada, sem deformação.

---

## 11. Instalação e testes

- `Installer\Instalar.ps1`: copia `CarbonPulse.exe` para
  `%LOCALAPPDATA%\Programs\Carbon Pulse`, cria atalhos (Desktop e Menu Iniciar)
  e a chave de desinstalação em HKCU (`DisplayName` = Carbon Pulse,
  `Publisher` = @estais_bem_morto, versão 0.15). Não exige administrador.
- `Installer\Desinstalar.ps1`: remove atalhos, chave HKCU e a pasta de
  instalação, com guarda de caminho e opção `-Force`.
- `Tests\test_geral.py`: descobre todos os `Tests\test_*.py`, executa em
  sequência com timeout e gera `Tests\RELATORIO-GERAL.md` com PASS/FAIL por
  teste. Um teste individual falhando não interrompe a suíte.

---

## 12. Limitações conhecidas

- Depende do **WebView2 Runtime** no Windows.
- Sensores (temperatura, saúde da bateria) dependem do hardware e do driver;
  quando não expõem dados, o app mostra **“Não disponível”**.
- Algumas ações exigem **administrador**; nesse caso a própria ação informa
  `admin: true` e o Windows mostra o UAC.
- Sem Rust/Git neste ambiente, a stack Tauri está fora de cogitação
  (ver seção 3).
