# V0.2 — Check 05: Segurança

**Projeto:** Carbon Pulse
**Revisor:** A-CHECK-SEGURANCA
**Data:** 22/12/2026
**Escopo:** revisão de código de `src/optimization/engine.py`, `src/drivers/driver_center.py`,
`src/cpu/cpu_center.py`, `src/networking/net_tools.py`, `src/core/edition.py`,
`src/core/regutil.py` e `src/rescue/pc_rescue.py`.
**Referências:** `CONTRACT.md` (regras inegociáveis) e `Documentation/SEGURANCA.md`
(princípios e fluxo obrigatório: snapshot → alteração mínima → `add_history` → desfazer).

---

## 1. Método

Cada ação que altera o sistema foi conferida em seis critérios:

- **a** — snapshot do estado antes da mudança;
- **b** — registro no histórico via `add_history` (SQLite);
- **c** — desfazer quando viável;
- **d** — nunca desativar Defender, Firewall, Windows Update ou serviços essenciais;
- **e** — admin só quando necessário, avisado (`admin: true`);
- **f** — validação da entrada do usuário (payloads).

Legenda: ✔ atende · ◐ parcial · ✘ não atende · – não se aplica.

Ações somente-leitura (análise do resgate, inventário de drivers, `netsh show`,
speedtest, relatórios) não entram na tabela; quando relevantes são citadas em observações.

---

## 2. Resumo dos achados

- **Nenhum fluxo normal dos módulos revisados desativa Defender, Firewall ou Windows Update.**
  Pelo contrário: `pc_rescue.py` tem listas de proteção e restaura o `wuauserv` em vez de desativá-lo.
- **1 falha crítica (P0):** a rota de desfazer do resgate (`undo` → `parar_servicos`) aceita nomes de
  serviços vindos do payload e para qualquer serviço, inclusive `windefend`, `mpssvc` e `wuauserv`.
- **2 falhas graves de dados (P0):** a limpeza de temporários cai para a pasta do usuário quando
  `TEMP` não existe; e a limpeza prossegue mesmo se o snapshot falhar.
- **Backdoor de licença (P0):** `edition.py` aceita a chave fixa `DEV` para liberar qualquer plano pago.
- **Desfazer parcial (P1):** no otimizador o desfazer vive só na memória da sessão e o `undo_json`
  gravado não é consumível por `src/core/history.py`; ações com script sem `undo_script` relatam
  "Desfeito" sem nada desfazer.
- **Pontos fortes:** o Centro de Drivers faz snapshot (export) antes de restaurar drivers e aborta se o
  export falhar; o resgate valida ids de reparo/modo/autorização; `regutil` recusa apagar raízes do registro.

---

## 3. Tabelas por módulo

### 3.1 `src/optimization/engine.py`

| Ação | a | b | c | d | e | f | Problema |
|---|---|---|---|---|---|---|---|
| `apply()` — gravar pares de registro | ✔ | ✔ | ◐ | ◐ | ✔ | ✔ | Snapshot por valor (existed/value/type) + `regutil.snapshot` antes de escrever. Histórico é gravado, mas `_record_history` engole qualquer erro em silêncio: a mudança pode ficar sem histórico. Desfazer só na sessão. Sem guarda central contra catálogo que desative Defender/Firewall/WU. |
| `apply()` — executar script do catálogo | ◐ | ✔ | ✘ | ◐ | ✔ | ◐ | Nenhum snapshot do efeito do script. Se a ação não declara `undo_script`, `undo()` restaura zero entradas e **retorna sucesso** ("Desfeito"), sem nada ter sido desfeito. Falha do script não roda o `undo_script`. `_run_script` usa `shell=True` quando o texto começa com powershell/cmd. |
| `apply()` — falha no meio → rollback | ✔ | ✔ | ◐ | – | – | – | Os pares já gravados são restaurados, mas efeitos parciais do script não são (o `undo_script` não roda após a falha). |
| `undo()` / `undo_all()` | – | ✔ | ◐ | – | – | ✔ | Usa apenas o registro em memória `_UNDO`: após reiniciar o app não há desfazer, embora o histórico guarde `entries`/`snapshots`. O `undo_json` gravado não está no formato que `core.history.undo` entende (`kind: registry` + `snapshots`). |
| `reaplicar()` | ✔ | ✔ | ◐ | ◐ | ✔ | ✔ | Reaproveita `apply` (com snapshot e histórico). `confirm=bool(payload.get("confirm"))` aceita a string `"false"` como confirmação; ids são validados contra o catálogo. |

### 3.2 `src/drivers/driver_center.py`

| Ação | a | b | c | d | e | f | Problema |
|---|---|---|---|---|---|---|---|
| `backup_drivers` (`pnputil /export-driver`) | ✔ | ✔ | – | – | ✔ | – | O próprio backup é o snapshot. Exige admin e devolve `admin: true`. Histórico em JSONL + banco central. Sem entrada de payload. |
| `restore_point` (`Checkpoint-Computer`) | – | ✔ | – | – | ✔ | ✔ | Ação protetiva (não altera estado funcional). Exige `confirm=True` estrito e admin. `description` é sanitizada (aspas dobradas, 120 chars). Histórico registrado. |
| `restore_drivers` (`pnputil /add-driver /install`) | ✔ | ✔ | ◐ | – | ✔ | ✔ | Excelente: tenta ponto de restauração e exporta os drivers atuais para `pre-restore-*`; aborta se o export falhar. Porém: falha do ponto de restauração **não** impede a instalação; não há rota de desfazer (seria reaplicar o backup anterior); o snapshot `pre-restore-*` não é gravado na tabela `driver_backups`. `confirm=True` estrito; nome do backup validado contra path traversal (`resolve().relative_to`). |

### 3.3 `src/cpu/cpu_center.py`

| Ação | a | b | c | d | e | f | Problema |
|---|---|---|---|---|---|---|---|
| `set_turbo` (`powercfg PERFBOOSTMODE`) | ◐ | ✔ | ✘ | – | ◐ | ✔ | Lê CA/CC antes, mas **continua mesmo se a leitura falhar** (só avisa na mensagem). Se o segundo `powercfg` falhar, o primeiro não é revertido (sem rollback parcial). Não há função/rota de desfazer: o `undo_json` gravado não é consumido por ninguém. Quando não elevado, devolve `admin: false` (deveria sinalizar que a ação exige admin). `_as_bool` valida `enabled`; o índice alvo é fixo (0/2). |

### 3.4 `src/networking/net_tools.py`

| Ação | a | b | c | d | e | f | Problema |
|---|---|---|---|---|---|---|---|
| `fix_tcp_settings` (restaura padrões TCP) | ✔ | ✔ | ◐ | ✔ | ◐ | ✔ | Lê o estado antes e grava `before`/`after`/comandos de desfazer no histórico. Mas: sem rollback se um comando falhar e outros já tiverem sido aplicados; os comandos de desfazer não são executáveis por rota nem por `history.undo` (só manualmente); quando `_tcp_token` não reconhece o rótulo localizado, o desfazer fica incompleto (documentado no código); retorna `admin: false` no ramo "precisa de admin". O payload é ignorado e os comandos são fixos (sem injeção). |
| `flush_dns_cache` (`ipconfig /flushdns`) | – | ✔ | – | ✔ | ✔ | ✔ | Operação de baixo impacto, não exige admin (correto), histórico registrado. O cache se refaz sozinho: desfazer não se aplica. Nada a corrigir. |

### 3.5 `src/core/edition.py`

| Ação | a | b | c | d | e | f | Problema |
|---|---|---|---|---|---|---|---|
| `edition_set` / `set_edition` (troca de plano) | ✔ | ✔ | ◐ | – | – | ◐ | Lê a edição anterior (`previous`) e registra no histórico, inclusive recusas. Mas: **a chave fixa `DEV` libera qualquer edição paga** (backdoor embutida); `_fetch_keys` baixa `keys.json` de URL remota **sem assinatura/verificação** e com fallback para terceiros (`catbox.moe`); `key_server_url` vindo do banco não tem validação de esquema/host (aceita `http://` → MITM). O `undo_json` é `None` (a reversão é manual). Há uma docstring morta entre `raise` e `def edition_ids` (linhas 194–197). |

### 3.6 `src/core/regutil.py` (infraestrutura usada pelos demais)

| Ação | a | b | c | d | e | f | Problema |
|---|---|---|---|---|---|---|---|
| `reg_set` | – | – | – | – | – | ◐ | Primitiva: snapshot/histórico são responsabilidade do chamador. Usa `KEY_ALL_ACCESS` onde bastaria `KEY_SET_VALUE` (privilégio mínimo). Sem validação de nome/tipo; sem checagem de admin (o erro do SO vaza como exceção). |
| `reg_del` (valor ou árvore) | – | – | – | – | – | ✔ | Recusa apagar raiz (`_delete_tree`). Operação destrutiva sem confirmação própria — depende do chamador. |
| `restore_snapshot` | – | – | – | – | – | ✔ | Valida caminho/raiz; reconcilia valores e subchaves. Documentar que remove subchaves criadas após o snapshot (é o comportamento desejado). |
| `backup_reg` | – | – | – | – | – | ◐ | `subprocess.run` **sem timeout** (pode travar a UI); `file_path` arbitrário confiado ao chamador. Argumentos em lista (sem shell), bom. |
| `snapshot(recursive=True)` | – | – | – | – | – | ✔ | Recusa raízes. Sem limite de profundidade/tamanho: chaves enormes podem consumir memória — o chamador decide. |

### 3.7 `src/rescue/pc_rescue.py`

| Ação | a | b | c | d | e | f | Problema |
|---|---|---|---|---|---|---|---|
| `limpar_temp` (temporários do usuário) | ✔ | ✔ | ✘ | – | – | – | Manifesto JSON antes de apagar e recusa de reparse points/path fora da raiz: bom. Porém: **se `TEMP` não existir cai para `~` (perfil do usuário) e apaga recursivamente qualquer arquivo com mais de 24 h** — viola a regra de nunca apagar arquivos pessoais; e **segue apagando mesmo se `_snapshot` falhar** (retorno não verificado). Não reversível (declarado com honestidade). |
| `limpar_temp_windows` | ✔ | ✔ | ✘ | – | ✔ | – | Mesmo fallback para `~` e mesma falta de checagem do snapshot; exige admin (descritor) e o `run_repairs` bloqueia sem elevação. |
| `flush_dns` | – | ✔ | – | ✔ | – | – | Baixo impacto; histórico registrado. Nada a corrigir. |
| `iniciar_servicos_auto` | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | Snapshot do estado de cada serviço, histórico, e desfazer (`parar_servicos`). Exclui `SERVICOS_PROTEGIDOS_REPARO` (inclui `windefend`, `mpssvc`, `wuauserv`, `bits`). Exige admin + autorização. Ver a linha do desfazer. |
| `restaurar_windows_update` | ✔ | ✔ | – | ✔ | ✔ | – | Guarda o estado antes, reinicia `wuauserv` em Manual. **Não** oferece desfazer de propósito (nunca desativar de novo) — correto e documentado. |
| `plano_energia_equilibrado` | ✔ | ✔ | ✔ | – | ✔ | ✔ | Guarda o plano atual, registra no histórico e devolve desfazer com GUID validado por regex. |
| `dism_restorehealth` | ◐ | ✔ | – | – | ✔ | – | Snapshot é mínimo (só a versão do CBS) e a operação não é reversível (declarado). Exige admin + autorização. É um reparo oficial do Windows. |
| `sfc_scannow` | ◐ | ✔ | – | – | ✔ | – | Snapshot apenas informativo; não reversível (declarado). Exige admin + autorização. |
| `reset_winsock` | ◐ | ✔ | – | – | ✔ | – | O "snapshot" é o catálogo textual (não restaura nada); não reversível (declarado), risco alto, exige autorização e reinício. Aceitável por ser declarado, mas o usuário precisa de aviso destacado. |
| `undo` — `parar_servicos` | – | ✔ | – | ✘ | ◐ | ✘ | **CRÍTICO:** o payload manda a lista de serviços a parar; o código valida apenas o formato do nome (`[A-Za-z0-9_.-]`), **não** contra `SERVICOS_PROTEGIDOS_REPARO`/`PROCESSOS_CRITICOS` nem contra o que o app realmente iniciou. Um POST (header `X-Carbon` não é barreira) pode parar Defender, Firewall, Windows Update etc. Não verifica admin antes. |
| `undo` — `plano_energia` | – | ✔ | – | – | – | ✔ | GUID validado por regex; falha do `powercfg` é reportada. |

---

## 4. Correções recomendadas (por prioridade)

### P0 — corrigir antes de qualquer release

1. **`pc_rescue.py` → `undo()` (`parar_servicos`) e `_rota_desfazer`**
   Nunca aceitar a lista de serviços do payload como fonte de verdade. Persistir no servidor os
   serviços que o app iniciou (sessão/arquivo) e só permitir parar esses. Bloquear sempre
   `SERVICOS_PROTEGIDOS_REPARO` (e `windefend`, `mpssvc`, `wuauserv`, `bits`…) e exigir admin para
   parar qualquer serviço. Sem isso, a regra "nunca desativar Defender/Firewall/Windows Update"
   é burlável pela rota de desfazer.

2. **`pc_rescue.py` → `_rep_limpar_temp`, `_rep_limpar_temp_windows` e `_limpar_temporarios`**
   Remover o fallback `or os.path.expanduser("~")`. Se `TEMP` não existir, abortar com mensagem.
   Validar que cada escopo é uma pasta de temporários conhecida (`%TEMP%`, `%WINDIR%\Temp`) antes
   de qualquer remoção. **Abortar a limpeza se `_snapshot()` retornar `None`** (snapshot obrigatório
   antes da mudança, princípio 1 de `SEGURANCA.md`).

3. **`edition.py` → ativação de planos**
   Remover a chave fixa `DEV` do build de produção (ou deixá-la só atrás de uma flag de
   desenvolvimento). Verificar a assinatura/checksum do `keys.json` publicado. Validar
   `key_server_url` (somente `https://` e host allowlist). Sem isso, qualquer pessoa (ou um
   `keys.json` comprometido) libera os planos pagos.

### P1 — alto impacto

4. **`engine.py` → `undo()`/`apply()`**
   Só registrar em `_UNDO` quando houver algo realmente desfazível; se `entries` estiver vazio e
   `undo_script` for `None`, não relatar "Desfeito". Rodar `undo_script` também no rollback de falha
   do script. Persistir o desfazer de forma utilizável após reinício: gravar `undo_json` no formato
   de `core.history` (`kind: registry`, `snapshots: [...]`) ou criar rota própria que leia o histórico.

5. **`engine.py` → guarda central de segurança**
   Antes de aplicar qualquer par/script, recusar alvos que desativem Defender, Firewall,
   Windows Update ou serviços essenciais (denylist de caminhos/nomes/comandos). Não confiar só nos
   catálogos. Derivar a exigência de admin dos hives alvo (`HKLM`/`HKU`/`HKCR`), não apenas do campo
   `admin` declarado pelo catálogo.

6. **`engine.py` → `_record_history()`**
   Não engolir falhas: devolver o erro e incluir aviso no resultado da ação (a mudança não pode
   ficar sem histórico silenciosamente).

7. **`cpu_center.py` → `set_turbo()`**
   Abortar quando `_read_turbo_indices()` falhar (sem estado anterior não há snapshot).
   Reverter o valor CA se o DC falhar. Oferecer rota de desfazer que use o `undo` gravado.
   Devolver `admin: true` no ramo "precisa de admin".

8. **`net_tools.py` → `fix_tcp_settings()`**
   Reverter os comandos já aplicados se algum falhar (usar os tokens lidos antes).
   Devolver `admin: true` no ramo "precisa de admin". Opcional: rota de desfazer que execute
   `undo["commands"]`.

### P2 — médio impacto / robustez

9. **`engine.py` → `_api_apply` e `reaplicar`**
   Trocar `bool(payload.get("confirm"))` por `payload.get("confirm") is True` (a string `"false"`
   hoje confirma risco alto).

10. **`driver_center.py` → `restore_drivers()`**
    Exigir ponto de restauração bem-sucedido (ou pedir confirmação extra para continuar sem ele).
    Registrar o snapshot `pre-restore-*` na tabela `driver_backups` (`add_driver_backup`).
    Opcional: rota de desfazer que reinstale o snapshot mais recente.

11. **`regutil.py` → `backup_reg()` e `reg_set()`**
    Adicionar `timeout` ao `subprocess.run` (o resto do projeto usa timeout em todo subprocesso).
    Usar `KEY_SET_VALUE` em vez de `KEY_ALL_ACCESS` quando só se grava valor.

12. **`edition.py` → limpeza**
    Remover a docstring morta entre `raise` e `def edition_ids` (linhas 194–197) e gravar
    `undo_json` com a edição anterior em `set_edition`.

### P3 — observações

13. **`pc_rescue.py`**: usar caminho absoluto do PowerShell (`%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe`)
    em vez de `"powershell"` no PATH; funções de reparo não se auto-protegem (a checagem de admin
    fica só em `run_repairs`) — defesa em profundidade.
14. **`engine.py`**: revisar o `shell=True` em `_run_script` para textos que começam com powershell/cmd.
15. **Padronizar o campo `admin`** nas respostas: quando a ação exige elevação e o app não está
    elevado, devolver `admin: true` (indicando a exigência) e não `false` (`cpu_center`, `net_tools`).
16. **Fora do escopo deste check:** `src/optimization/catalog_*.py` não foram revisados aqui; a
    guarda central do item 5 existe justamente para não depender apenas deles.

---

## 5. Conclusão

O desenho geral está alinhado ao `SEGURANCA.md`: os módulos declaram honestamente o que não é
reversível, protegem serviços essenciais nas listas do resgate e o Centro de Drivers faz snapshot
real antes de mexer em drivers. As correções P0 são localizadas e tratam de buracos concretos:
a rota de desfazer dos serviços, o fallback da limpeza de temporários, a obrigatoriedade do
snapshot, e o backdoor da chave `DEV`.

**CARBON PULSE v0.15 • @estais_bem_morto**
