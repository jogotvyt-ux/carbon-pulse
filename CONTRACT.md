# CARBON PULSE v0.15 — Contrato de Desenvolvimento

App Windows: centro de otimização, manutenção, diagnóstico e recuperação.
Identidade permanente (NUNCA remover): **CARBON PULSE v0.15 • @estais_bem_morto** no canto
inferior esquerdo. Dono: @estais_bem_morto.

## Stack (decidida pelo ambiente)
- Backend: **Python 3.13** (rodado por `uv`, só biblioteca padrão; `--with` quando
  precisar), servidor HTTP local em **127.0.0.1**.
- Interface: **HTML/CSS/JS** num WebView2 (app desktop `.exe`). Sem Electron.
- Banco: **SQLite** (`sqlite3` da stdlib), arquivo `data/carbonpulse.db` (WAL).
- Justificativa (registrar em Documentation/ARQUITETURA.md): este PC NÃO tem
  Rust nem Git (Tauri exige os dois); Node existe mas sem permissão de scripts;
  WebView2 runtime está instalado; o executável fica ~12 MB e consome pouca RAM.

## Regras inegociáveis
1. NADA de função falsa, botão decorativo ou número inventado. Sem dado real →
   `"Não disponível"` (nunca chute).
2. Toda alteração no sistema: snapshot do estado original antes, registro no
   histórico (SQLite) e Desfazer quando possível.
3. NUNCA desativar Defender, Firewall, Windows Update ou serviços essenciais.
4. NUNCA apagar arquivos pessoais (Documentos, Fotos, Vídeos, Downloads).
5. Processos críticos protegidos (`csrss, winlogon, wininit, services, lsass,
   smss, fontdrvhost, dwm, audiodg`).
6. Admin só quando necessário; a ação informa `admin: true`.
7. Baixo consumo: carregar sob demanda, pausar quando a janela estiver oculta,
   sem tarefas/processos em segundo plano desnecessários.
8. UI em **PT-BR** com chaves i18n (`data-i18n`), 6 idiomas em
   `src/localization/languages.json`.
9. Tema padrão **Blood Carbon** (preto/AMOLED + vermelho-sangue + vermelho neon +
   cinza metálico). Logo original preservada (sem deformar).
10. Não marcar como pronto o que não funciona; sem TODOs disfarçados.

## Como rodar (na raiz do projeto)
- Código: `uv run --no-project --python 3.13 python ...`
- Testes de módulo: `uv run --no-project --python 3.13 python Tests\test_<modulo>.py`
- Servidor dev: `uv run --no-project --python 3.13 python src\server_http.py`

## Estrutura e donos de arquivos
Cada agente é dono SOMENTE dos arquivos da sua tarefa; nunca edite arquivos de outro.

- `src/app.py`, `src/server_http.py` (roteador) → agente principal
- `src/core/paths.py`, `db.py`, `settings_store.py`, `regutil.py`, `history.py` → A1
- `src/hardware/detect.py`, `monitor.py` → A2
- `ui/index.html`, `ui/css/base.css`, `ui/js/app.js` (shell, navegação) → A3
- `src/memory/ram_cleaner.py`, `ui/pages/ram.js`, `ui/css/ram.css` → A4
- `src/storage/disk_cleaner.py`, `src/storage/files_tools.py`, `ui/pages/storage.js` → A5
- `src/startup/startup_manager.py`, `src/processes/process_manager.py`, `ui/pages/startup.js` → A6
- `src/optimization/catalog_a.py` → A7
- `src/optimization/catalog_b.py` → A8
- `src/optimization/engine.py`, `src/optimization/profiles.py`, `ui/pages/optimizer.js` → A9
- `src/drivers/driver_center.py`, `ui/pages/drivers.js` → A10
- `src/rescue/pc_rescue.py`, `ui/pages/rescue.js` → A11
- `src/battery/battery_center.py`, `src/thermal/temp_monitor.py`, `ui/pages/battery.js` → A12
- `ui/css/themes.css`, `ui/js/themes.js`, `src/localization/languages.json`, `src/localization/i18n.py` → A13
- `src/core/first_run.py`, `ui/pages/settings.js`, `ui/css/settings.css` → A14
- `Documentation/*`, `Installer/*`, `Tests/test_geral.py` → A15

## Contratos entre módulos
- Todo módulo de ferramenta expõe `def routes()` -> `dict[str, callable]` mapeando
  `"/api/<nome>"` para funções que recebem `payload: dict` (POST) ou `()` (GET).
  O roteador final (src/server_http.py, dono: agente principal) integra tudo.
- Persistência: use `src/core/db.py` (A1): `get_setting(k, default)`,
  `set_setting(k, v)`, `add_history(action, detail, undo_json, status)`,
  `query(sql, params)`.
- Caminhos: use `src/core/paths.py` (A1): `BASE`, `DB_FILE`, `BACKUP_DIR`,
  `EXPORT_DIR`, `UI_DIR`, `ensure_dirs()`.
- Registro: `src/core/regutil.py` (A1): `reg_get`, `reg_set`, `reg_del`,
  `snapshot`, `restore_snapshot`, `backup_reg`.
- Cada módulo tem docstring PT-BR e testes em `Tests/test_<modulo>.py` que o
  próprio agente escreve e EXECUTA antes de reportar.

## API local
- Só 127.0.0.1.
- POST exige o header `X-Carbon: 1`.
- JSON de entrada/saída: `{"ok": bool, "message": str, ...dados}`.
