# Relatório Geral de Testes — Carbon Pulse

**CARBON PULSE v0.2 • @estais_bem_morto**

- **Gerado em:** 2026-12-23 11:39:03 -0300
- **Projeto:** `C:\Users\SnyX\Documents\Projeto Padrão\CarbonPulse`
- **Python:** 3.13.18 (`C:\Users\SnyX\AppData\Roaming\uv\python\cpython-3.13-windows-x86_64-none\python.exe`)
- **Plataforma:** Windows-11-10.0.26300-SP0
- **Padrão descoberto:** `Tests/test_*.py` (exceto `test_geral.py`)
- **Timeout por teste:** 180 s
- **Testes executados:** 14

## Resumo

| Status | Quantidade |
|---|---|
| PASS | 14 |
| FAIL | 0 |
| **Total** | **14** |

**Resultado geral:** **PASS**

## Resultados

| # | Teste | Status | Duração | Detalhe |
|---|---|---|---|---|
| 1 | `Tests/test_battery_thermal.py` | PASS | 23.53 s | código de saída 0 |
| 2 | `Tests/test_catalog_b.py` | PASS | 0.06 s | código de saída 0 |
| 3 | `Tests/test_core.py` | PASS | 0.24 s | código de saída 0 |
| 4 | `Tests/test_drivers.py` | PASS | 2.93 s | código de saída 0 |
| 5 | `Tests/test_edition_keys.py` | PASS | 5.77 s | código de saída 0 |
| 6 | `Tests/test_engine.py` | PASS | 0.23 s | código de saída 0 |
| 7 | `Tests/test_first_run.py` | PASS | 0.36 s | código de saída 0 |
| 8 | `Tests/test_hardware.py` | PASS | 6.43 s | código de saída 0 |
| 9 | `Tests/test_net_cpu_gpu.py` | PASS | 9.84 s | código de saída 0 |
| 10 | `Tests/test_ram.py` | PASS | 0.10 s | código de saída 0 |
| 11 | `Tests/test_rescue.py` | PASS | 19.65 s | código de saída 0 |
| 12 | `Tests/test_startup_processes.py` | PASS | 1.65 s | código de saída 0 |
| 13 | `Tests/test_storage.py` | PASS | 1.10 s | código de saída 0 |
| 14 | `Tests/test_themes_i18n.py` | PASS | 0.08 s | código de saída 0 |

## Observações

- Cada teste roda em um subprocesso isolado, em sequência, com timeout.
- Uma falha individual **não** interrompe a suíte: este relatório registra o resultado.
- O código de saída do próprio `test_geral.py` é 0 mesmo com testes FAIL (o relatório é a fonte da verdade).
