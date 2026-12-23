# 04 - Rotas HTTP (somente GET seguras)

- **Data:** 2026-12-23
- **Projeto:** CarbonPulse (`C:\Users\SnyX\Documents\Projeto Padrão\CarbonPulse`)
- **Comando:** `uv run --no-project --python 3.13 python src\server_http.py` (em segundo plano, encerrado ao final)
- **Servidor:** CarbonPulse/0.2 em `http://127.0.0.1:8765/` (primeira porta livre)
- **Rotas de módulos carregadas:** 77
- **Método:** somente GET nas rotas abaixo. Nenhum POST foi chamado. Header `X-Carbon` não foi enviado.
- **Cliente:** `System.Net.Http.HttpClient` (timeout de 60 s por requisição)

## Resultados

| # | Rota | Status HTTP | ok | Tempo (ms) | Observação |
|---|------|-------------|----|-----------:|------------|
| 1 | /api/pages | 200 | n/a | 75 | 14 páginas listadas; resposta não tem campo `ok` |
| 2 | /api/status | 200 | n/a | 7 | `{"isAdmin": true}`; resposta não tem campo `ok` |
| 3 | /api/system | 200 | true | 106 | Amostra de CPU/RAM/SO com cache de 3 s |
| 4 | /api/hardware | 200 | true | 7481 | Inventário completo; rota mais lenta |
| 5 | /api/edition | 200 | true | 6 | Edição atual: `supreme` |
| 6 | /api/network_status | 200 | true | 252 | Estado da rede lido do Windows |
| 7 | /api/cpu_info | 200 | true | 3382 | Dados via WMI |
| 8 | /api/cpu_turbo | 200 | true | 41 | Turbo desativado (`index: 0`) — estado real da máquina |
| 9 | /api/gpu_info | 200 | true | 3973 | 1 GPU (Intel Iris Xe) |
| 10 | /api/gpu_status | 200 | true | 5053 | 1 dispositivo, status OK |
| 11 | /api/about | 200 | true | 75 | Versão 0.2, autor @estais_bem_morto |
| 12 | /api/drivers | 200 | true | 3775 | Inventário PC/BIOS via WMI |
| 13 | /api/battery | 200 | true | 1960 | Bateria presente, 100%, na tomada |
| 14 | /api/thermal | 200 | true | 6392 | `cpu.temp_c: null`, `thermal_zones: []` — sem temperatura exposta |
| 15 | /api/startup | 200 | true | 344 | 55 entradas de inicialização |
| 16 | /api/processes | 200 | true | 390 | 162 processos |
| 17 | /api/ram_status | 200 | true | 4 | 7975 MB total, 63% em uso |

**Resumo:** 17/17 rotas com HTTP 200, 15/15 com `ok: true` (as 2 restantes não expõem o campo), 0 erros, 0 exceções, tempo total ≈ 33,3 s.

O log stderr do servidor registrou apenas as 17 linhas `"GET ... HTTP/1.1" 200` — nenhum traceback e nenhuma falha de import.

## Problemas encontrados

Nenhuma rota falhou. Pontos de atenção:

1. **Contrato de resposta inconsistente:** `/api/pages` e `/api/status` não retornam o campo `ok`, ao contrário das demais rotas. A UI não pode tratar todas as respostas da mesma forma.
2. **Latência alta em rotas de hardware (WMI):** `/api/hardware` (7,5 s), `/api/thermal` (6,4 s), `/api/gpu_status` (5,1 s), `/api/gpu_info` (4,0 s), `/api/drivers` (3,8 s) e `/api/cpu_info` (3,4 s). Essas rotas não têm cache (diferente de `/api/system` e `/api/status`), então chamadas repetidas custam o mesmo tempo novamente.
3. **`/api/thermal` sem leitura de temperatura:** responde `ok: true`, mas `cpu.temp_c` é `null` e `thermal_zones` está vazio. A rota "passa" sem entregar o dado principal em máquinas sem essa exposição (limitação do hardware/driver).
4. **Acentuação no console:** no terminal do Windows PowerShell 5.1 os acentos apareceram corrompidos ("Padrão" exibido como "Padr�o" até para o caminho real do projeto). É artefato de codificação do console, não do servidor, que envia `application/json; charset=utf-8` com `ensure_ascii=False`.

## Encerramento

O servidor foi encerrado ao final (`taskkill /PID ... /T /F` na árvore de processos); a porta 8765 ficou livre e nenhum processo remanescente do teste ficou em execução.
