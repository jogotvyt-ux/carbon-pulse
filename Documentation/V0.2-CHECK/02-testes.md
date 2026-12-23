# 02 — Testes

**CARBON PULSE v0.2 • @estais_bem_morto**

- **Data da verificação:** 2026-12-23 (madrugada, horário local -0300)
- **Projeto:** `C:\Users\SnyX\Documents\Projeto Padrão\CarbonPulse`
- **Python:** 3.13.18 (`C:\Users\SnyX\AppData\Roaming\uv\python\cpython-3.13-windows-x86_64-none\python.exe`, via `uv run --no-project --python 3.13`)
- **Plataforma:** Windows-11-10.0.26300-SP0
- **uv:** 0.14.0 (`C:\Users\SnyX\AppData\Local\Microsoft\WinGet\Links\uv.exe`)

## Comandos executados

```text
uv run --no-project --python 3.13 python Tests\test_geral.py        (cwd: raiz do projeto)
uv run --no-project --python 3.13 python Tests\test_edition_keys.py (cwd: raiz do projeto)
uv run --no-project --python 3.13 python Tests\test_net_cpu_gpu.py  (cwd: raiz do projeto)
```

## Suíte completa (`Tests\test_geral.py`)

Descoberta: `Tests/test_*.py` (exceto `test_geral.py`), timeout de 180 s por teste. O próprio `test_geral.py` regenera `Tests/RELATORIO-GERAL.md` como saída prevista do projeto.

| Arquivo | Resultado | Tempo | Observação |
|---|---|---|---|
| `Tests/test_battery_thermal.py` | PASS | 22.17 s | Código de saída 0. 2º mais lento da suíte. |
| `Tests/test_catalog_b.py` | PASS | 0.06 s | Código de saída 0. |
| `Tests/test_core.py` | PASS | 0.29 s | Código de saída 0. |
| `Tests/test_drivers.py` | PASS | 5.69 s | Código de saída 0. |
| `Tests/test_edition_keys.py` | PASS | 2.79 s | Código de saída 0. 13 asserções PASS. Também rodado individualmente 2x (ver abaixo). |
| `Tests/test_engine.py` | PASS | 0.24 s | Código de saída 0. |
| `Tests/test_first_run.py` | PASS | 0.39 s | Código de saída 0. |
| `Tests/test_hardware.py` | PASS | 6.86 s | Código de saída 0. |
| `Tests/test_net_cpu_gpu.py` | PASS | 10.69 s | Código de saída 0. Interno: 15 PASS / 0 FAIL / 0 SKIP. Rotas POST que alteram o sistema são encontradas mas NÃO chamadas (segurança). Também rodado individualmente 2x (ver abaixo). |
| `Tests/test_ram.py` | PASS | 0.11 s | Código de saída 0. |
| `Tests/test_rescue.py` | PASS | 24.18 s | Código de saída 0. Mais lento da suíte. |
| `Tests/test_startup_processes.py` | PASS | 3.10 s | Código de saída 0. |
| `Tests/test_storage.py` | PASS | 0.75 s | Código de saída 0. |
| `Tests/test_themes_i18n.py` | PASS | 0.08 s | Código de saída 0. |

**Total da suíte: PASS 14 | FAIL 0 | SKIP 0** — resultado geral **PASS**. Soma dos tempos ≈ 77 s.

## Testes individuais (executados fora da suíte)

| Arquivo | Execução | Resultado | Tempo | Observação |
|---|---|---|---|---|
| `Tests/test_edition_keys.py` | 1ª | PASS | 2.93 s | 13 passaram, 0 falharam. Servidor HTTP local respondeu `GET /keys.json` 200 quatro vezes. |
| `Tests/test_edition_keys.py` | 2ª | PASS | 3.58 s | Repetição de estabilidade: mesmo resultado (13 passaram, 0 falharam). |
| `Tests/test_net_cpu_gpu.py` | 1ª | PASS | 11.09 s | Interno: PASS 15 / FAIL 0 / SKIP 0. |
| `Tests/test_net_cpu_gpu.py` | 2ª | PASS | 13.95 s | Repetição de estabilidade: mesmo resultado (PASS 15 / FAIL 0 / SKIP 0). |

## Totais

| Conjunto | PASS | FAIL | SKIP |
|---|---|---|---|
| Suíte completa (14 arquivos) | 14 | 0 | 0 |
| Individuais (2 testes × 2 execuções) | 4 | 0 | 0 |
| **Total geral** | **18** | **0** | **0** |

## Testes pulados ou instáveis

- **Nenhum teste pulado** (SKIP 0 na suíte e nos testes individuais).
- **Nenhum teste instável:** `test_edition_keys.py` e `test_net_cpu_gpu.py` foram repetidos 2x com o mesmo resultado PASS. Os demais, comparados com a execução anterior registrada no repositório (`Tests/RELATORIO-GERAL.md` de 2026-12-22 22:28: PASS 14/14), também se mantêm PASS.
- Variação de tempo entre execuções (ex.: `test_net_cpu_gpu.py` 10.69 s na suíte vs 11.09 s / 13.95 s individuais) é esperada por carga do sistema e não indica instabilidade.
- Testes mais lentos, candidatos a observação futura de timeout: `test_rescue.py` (24.18 s) e `test_battery_thermal.py` (22.17 s) — ambos bem abaixo do timeout de 180 s.
