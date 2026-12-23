# 03 - Catálogo de otimizações (catalog_a..f)

- **Data:** 2026-12-23
- **Escopo:** `src/optimization/catalog_a.py` a `catalog_f.py`, `engine.py` (`available_actions()`) e `profiles.py`
- **Script de validação:** `%TEMP%\opencode\check_catalogo.py` (executado com CPython 3.13 do uv)
- **Resultado geral: APROVADO COM RESSALVAS** - estrutura, contagem, ids, sintaxe e engine corretos; **2 itens desativam o SysMain** (regra proibida) e há 3 pontos de atenção/observação.

## Contagem

| Verificação | Resultado |
|---|---|
| Total de itens nos 6 catálogos | **200** (esperado: 200) |
| `engine.available_actions()` | **200** (esperado: 200) |
| Ids únicos (sem repetição entre arquivos) | **200** |
| Ids duplicados | 0 |
| Ids no catálogo ausentes no engine / no engine ausentes do catálogo | 0 / 0 |

Por arquivo: `catalog_a` 80, `catalog_b` 68, `catalog_c` 13, `catalog_d` 13, `catalog_e` 13, `catalog_f` 13 (soma 200).

## Checagens executadas

| # | Checagem | Resultado |
|---|---|---|
| 1 | Total exato de 200 itens | OK |
| 2 | Ids únicos, sem repetição entre arquivos | OK |
| 3 | Campos obrigatórios completos em todos os itens (`id, cat, title, desc, tech, benefit, risk, admin, compat, undoable, undoHow, kind`) | OK (200/200) |
| 4 | Estrutura por tipo: `reg` com `pairs`, `ps` com `script`, `info` sem `pairs`; hives, tipos de valor e `status_check` válidos | OK |
| 5 | Sintaxe PowerShell de scripts e undo-scripts (parser AST do PowerShell) | OK - 0 erros em 161 strings (108 `script` + 53 `undo_script`) |
| 6 | Scripts sem `\n` literal (raw string mal escapada) | OK - 0 |
| 7 | Nenhum item desativando Defender / Firewall / Windows Update / SysMain | **FALHOU - 2 violações de SysMain** (detalhes abaixo) |
| 8 | `engine.available_actions()` retorna 200 | OK |
| 9 | `profiles.py` aponta só para ids existentes | OK - todos os ids exatos existem; os 4 padrões glob casam (7, 2, 1, 3 ids) |

## Problemas encontrados

### 1. [Regra proibida] Desativação do SysMain - `ram_sysmain_off` (`catalog_a.py`, linha ~300)
- Título: "Desativar o SysMain (Superfetch)".
- Script: `Stop-Service -Name 'SysMain' -Force ...` + `Set-Service -Name 'SysMain' -StartupType Disabled`.
- Viola a regra "sem itens que desativem ... SysMain".

### 2. [Regra proibida] Desativação do SysMain - `reg_sysmain_off` (`catalog_b.py`, linha ~1076)
- Título: "Desativar o serviço SysMain (Superfetch)".
- Altera `HKLM\SYSTEM\CurrentControlSet\Services\SysMain` valor `Start` para `4` (Disabled).
- Viola a regra "sem itens que desativem ... SysMain".

### 3. [Atenção] Prefetcher desligado - `disk_prefetcher` (`catalog_a.py`, linha ~742)
- Altera `...\Memory Management\PrefetchParameters` `EnablePrefetcher` para `0`.
- Não desativa o serviço SysMain em si, mas mexe no pré-carregamento (função do SysMain). Revisar se o projeto considera isso dentro da regra.

### 4. [Atenção] Drivers via Windows Update - `reg_driver_search_off` (`catalog_b.py`, linha ~703)
- Altera `...\DriverSearching` `SearchOrderConfig` para `0` (nunca instalar drivers pelo Windows Update).
- O próprio texto do item afirma que "o Windows Update continua funcionando para atualizações do sistema", então não é uma desativação do Windows Update; mesmo assim, bloqueia a entrega de drivers por ele. Revisar se está dentro da regra.

### 5. [Observação] Itens `info` sem conteúdo executável - `catalog_b.py`
- `info_measure_game_performance`, `info_driver_update_manual`, `info_memory_diagnostic` são apenas explicativos: sem `pairs` e sem `script` (por desenho, `undoable: False`, "N/A: item apenas informativo").
- Campos obrigatórios estão completos; no engine eles aparecem como não aplicáveis (a prévia avisa que não há mudança executável). Não é erro de estrutura, só uma observação.

## Evidências

- Parser PowerShell: `[System.Management.Automation.Language.Parser]::ParseInput()` sobre cada `script`/`undo_script` - nenhum erro de sintaxe retornado.
- Proibidos: varredura recursiva de todo o texto dos itens por `SysMain|Superfetch|PrefetchParameters`, `Defender|WinDefend|MsMpEng|...`, `Firewall|advfirewall|mpssvc`, `wuauserv|Windows Update|UsoSvc|...`. Só houve ocorrências de SysMain (itens 1-3) e da menção a Windows Update (item 4).
- Perfis: `gaming` (glob `*game*` -> 7 ids), `ultra_leve` (`*visual*` -> 2), `economia_bateria` (`*battery*` -> 1), `alto_desempenho` (`*performance*` -> 3); nenhum id exato inexistente e nenhum glob sem correspondência.

## Conclusão

Os catálogos estão íntegros: **200 itens exatos, 200 ids únicos, campos completos, nenhum script PowerShell com sintaxe quebrada, engine devolvendo 200 ações e perfis consistentes**. Para cumprir a regra de segurança do projeto, remover ou reclassificar os 2 itens que desativam o SysMain (`ram_sysmain_off` e `reg_sysmain_off`) e revisar os 2 itens de atenção (`disk_prefetcher`, `reg_driver_search_off`).

Nenhum arquivo do projeto foi alterado além deste relatório.
