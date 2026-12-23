# 10 — Limpeza (A-CHECK-LIMPEZA)

**Projeto:** Carbon Pulse v0.2 · `C:\Users\SnyX\Documents\Projeto Padrão\CarbonPulse`
**Data:** 23/12/2026
**Método:** varredura somente leitura (`Get-ChildItem -Force -Recurse` + SHA-256 por arquivo, busca de referências por ripgrep). **Nada foi apagado, movido ou editado** — este relatório é o único arquivo criado por esta auditoria.

## Resumo executivo

- **234 arquivos / 31,63 MB** no momento da varredura (o número sobe com os relatórios desta auditoria sendo gravados em `Documentation/V0.2-CHECK`).
- **Nenhuma pasta `build/` ou `dist/`** encontrada (o `scripts/build.ps1` já limpa ao final).
- **~1,05 MB de lixo regenerável**: `__pycache__/*.pyc` (944,6 KB) + `mobile/android/.gradle` (68 KB) + log (80 B).
- **150,6 KB em conteúdo duplicado** real (fora os `__init__.py` vazios legítimos).
- **3 assets sem nenhuma referência** (56,7 KB) + 1 script descartável (3,8 KB).
- `data/carbonpulse.db` e `carbonpulse.log` são **dados de execução** (não devem ser distribuídos).
- O pacote final (instalador) leva **apenas o `.exe` + desinstalador**; documentação não é instalada.

---

## 1. Tamanho por pasta (top 10)

| # | Pasta | Tamanho | Arquivos | Destaque |
|---|---|---|---|---|
| 1 | `(raiz)` | 14,50 MB | 4 | `CarbonPulse.exe` = 14,49 MB |
| 2 | `Historico/` | 13,70 MB | 1 | `CarbonPulse-v0.1-original.zip` |
| 3 | `src/` | 1,78 MB | 100 | 48 são `.pyc` de cache |
| 4 | `ui/` | 0,82 MB | 23 | interface real do app |
| 5 | `site/` | 0,32 MB | 41 | site estático (publicado à parte) |
| 6 | `mobile/` | 0,19 MB | 29 | PWA + wrapper Android |
| 7 | `Tests/` | 0,14 MB | 17 | 15 `test_*.py` + auxiliares |
| 8 | `assets/` | 0,08 MB | 4 | ícones/logo |
| 9 | `Documentation/` | 0,06 MB | 9 | inclui os relatórios desta auditoria |
| 10 | `data/` | 0,04 MB | 1 | `carbonpulse.db` |

Fora do top 10: `Installer/` 20,5 KB (5), `scripts/` 6,5 KB (3). **Total: 31,63 MB.**

---

## 2. Arquivos duplicados (mesmo SHA-256)

| Grupo | Tamanho | Cópias | Arquivos | Observação |
|---|---|---|---|---|
| A | 27.496 B | 4 | `assets/carbonpulse-natal.png` · `site/assets/carbonpulse-natal.png` · `mobile/icones/icone-512.png` · `mobile/android/app/src/main/assets/www/icones/icone-512.png` | a mesma imagem com nomes diferentes |
| B | 29.840 B | 2 | `assets/carbonpulse.ico` · `site/assets/carbonpulse.ico` | o site não referencia o seu `.ico` (sem favicon) |
| C | 16.503 B | 3 | `mobile/icones/icone-192.png` · `mobile/android/.../www/icones/icone-192.png` · `mobile/android/.../res/drawable/icone.png` | ícone 192 repetido |
| D | 7.704 B | 2 | `mobile/index.html` · `mobile/android/.../www/index.html` | PWA ↔ wrapper Android |
| E | 753 B | 2 | `mobile/sw.js` · `mobile/android/.../www/sw.js` | idem |
| F | 427 B | 2 | `mobile/manifest.webmanifest` · `mobile/android/.../www/manifest.webmanifest` | idem |
| G | 0 B | 21 | 18 `__init__.py` + 3 `gc.properties` do Gradle | **legítimos** (marcadores de pacote / cache) |

**Desperdício potencial:** ~150,6 KB se deduplicado. Na prática, os grupos D–F são sincronizações intencionais PWA→Android e o grupo G é legítimo; só os grupos A–C têm cópias realmente dispensáveis.

---

## 3. Temporários / lixo

| Item | Qtde | Tamanho | Seguro remover? | Motivo |
|---|---|---|---|---|
| `src/**/__pycache__/*.pyc` | 48 | 944,6 KB | **SIM** | cache do Python, regenerado |
| `mobile/android/.gradle/` | 10 | 68 KB | **SIM** | cache do Gradle |
| `carbonpulse.log` | 1 | 80 B | **SIM** | log de execução (recriado pelo app) |
| `data/carbonpulse.db` | 1 | 40 KB | **COM CUIDADO** | dados de execução (first-run, settings, histórico) — fazer backup antes |
| `mobile/android/local.properties` | 1 | 55 B | **SIM no pacote** | caminho do SDK desta máquina |
| `build/`, `dist/`, `*.spec` | 0 | — | — | **nenhum encontrado** |

---

## 4. Órfãos (nada referencia)

| Arquivo | Tamanho | Evidência | Recomendação |
|---|---|---|---|
| `assets/carbonpulse.png` | 5.077 B | só gerado por `scripts/make_icon_carbon.py`; nenhum código/HTML usa | remover (decisão do usuário) |
| `assets/carbonpulse-natal.png` | 27.496 B | idêntico a `site/assets/...`; o site usa a própria cópia | remover (decisão do usuário) |
| `assets/natal/carbonpulse-natal.png` | 24.199 B | conteúdo único, nenhuma referência no projeto | remover (decisão do usuário) |
| `scripts/fix_ram_limit_nav.py` | 3.813 B | script de mutação pontual já aplicado; nada o chama | arquivar ou remover |
| `Historico/CarbonPulse-v0.1-original.zip` | 13,7 MB | backup do v0.1, sem referência | **manter** (fora do pacote) |
| `site/conteudo/*.html` (34) + `REVISAO-TEXTOS.md` | ~0,1 MB | não são carregados por `site/index.html` (página única e autossuficiente); são material de origem revisado | **manter como fonte** |
| `mobile/` (sub-projeto) | 190 KB | PWA/Android independente, não referenciado pelo app desktop | manter separado |
| `src/gaming/__init__.py` | 0 B | pacote vazio, nunca importado | manter/decisão |
| `src/diagnostics/` e `src/restoration/` | 0 B | só `__init__.py`; `server_http.py` referencia `diagnostics.diag` e `restoration.restore`, que **não existem** | criar os módulos ou tirar da lista |

---

## 5. Pacote final: falta × sobra

**Pacote final hoje:** `CarbonPulse.exe` (onefile, embute `ui/` e `localization/`) + `Desinstalar.ps1` via `Installer/Instalar.ps1`, ou `Setup-CarbonPulse-v0.2.exe` (Inno Setup, licença `TERMOS.txt`).

### 5.1 Deveria estar e não está

| Item | Onde deveria | Situação |
|---|---|---|
| `CHANGELOG.md` | raiz ou `Documentation/` | planejado no `PLANO-V0.2.md` §Fase D — **não existe** |
| `src/diagnostics/diag.py`, `src/restoration/restore.py` | `src/` | referenciados em `server_http.py` (`ROUTE_MODULES`) mas **ausentes** |
| Documentação do usuário no pacote | instalador | `Instalar.ps1` copia só o exe + desinstalador; `MANUAL-PT-BR.md` e `LEIA-ME.txt` **não vão** para a instalação |
| Relatórios da auditoria | `Documentation/V0.2-CHECK/` | pasta criada agora (este relatório + os dos outros agentes) |
| `data/backups/`, `data/exports/` | runtime | OK: criados por `ensure_dirs()` na execução |

### 5.2 Está e não deveria ir no pacote

| Item | Tamanho | Motivo |
|---|---|---|
| `Tests/` | 140,6 KB | testes de desenvolvimento |
| `site/` | 330,5 KB | site separado (publicado no Netlify) |
| `mobile/` | 190,1 KB | sub-projeto PWA/Android |
| `Historico/` | 13,7 MB | backup histórico |
| `scripts/` | 6,5 KB | auxiliares de build/execução |
| `src/**/__pycache__/` | 944,6 KB | cache |
| `data/carbonpulse.db` | 40 KB | dados de execução/teste |
| `carbonpulse.log` | 80 B | log |
| `CONTRACT.md` | 4,4 KB | contrato de desenvolvimento |
| `assets/` (exceto `.ico` usado no build) | 56,7 KB | imagens sem uso em runtime |
| `mobile/android/.gradle/`, `local.properties` | 68 KB | cache/config de máquina |

---

## 6. O que pode ser removido com segurança (o usuário decide)

| Ordem | Item | Economia | Veredito |
|---|---|---|---|
| 1 | `src/**/__pycache__` (48 `.pyc`) | 944,6 KB | **Seguro** — regenerado |
| 2 | `mobile/android/.gradle/` | 68 KB | **Seguro** — regenerado |
| 3 | `carbonpulse.log` | 80 B | **Seguro** — recriado |
| 4 | `data/carbonpulse.db` | 40 KB | **Backup antes** — contém histórico/settings |
| 5 | `assets/carbonpulse.png` + `assets/carbonpulse-natal.png` + `assets/natal/` | 56,7 KB | **Decidir** — sem referência |
| 6 | `scripts/fix_ram_limit_nav.py` | 3,8 KB | **Decidir** — já cumpriu seu papel |
| 7 | `mobile/android/local.properties` | 55 B | **Decidir** — só no pacote |
| 8 | `Historico/CarbonPulse-v0.1-original.zip` | 13,7 MB | **Decidir** — excluir só se o v0.1 não precisar mais existir |

**Totais:** seguro ≈ **1,01 MB** · seguro + órfãos ≈ **1,07 MB** · incluindo o histórico ≈ **14,8 MB**.

---

## 7. Observações

- `data/carbonpulse.db` contém um first-run já concluído (23/12/2026), `edition=supreme`, `key_server_url=https://files.catbox.moe/inb71k.json` e chaves de teste `teste:core:*`. **Não distribuir** — um usuário novo pularia o first-run.
- `site/assets/keys.json` guarda **50 hashes SHA-256** de chaves de licença (versão 4, 22/12/2026). Não é lixo (o site publicado e o `Tests/test_edition_keys.py` usam), mas exige cuidado ao compartilhar o projeto.
- `Documentation/ARQUITETURA.md` está desatualizado em relação à árvore real (não cita `catalog_c..f`, as páginas `about/edition/network/cpu/gpu`, nem `mobile/`/`site/`).
- As duplicatas entre `mobile/` e `mobile/android/.../www/` são sincronizações intencionais PWA→wrapper; deduplicar exigiria um passo de build no sub-projeto Android.
