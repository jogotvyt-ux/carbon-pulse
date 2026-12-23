# 07 - Instalador e build (A-CHECK-INSTALADOR)

Auditoria da v0.2 do Carbon Pulse. Escopo: `Installer\setup.iss`,
`Installer\Instalar.ps1`, `Installer\Desinstalar.ps1` e `scripts\build.ps1`.
Nenhum arquivo do projeto foi alterado além deste relatório.

**O que foi feito:** leitura integral dos 4 arquivos, verificação de caminhos
relativos, checagem de codificação/line endings, cruzamento com
`src\core\edition.py`, `src\core\paths.py` e documentação, e execução de
`powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build.ps1 -DryRun`.
**O que NÃO foi feito (por instrução):** instalar/desinstalar de verdade,
compilar o `setup.iss` com ISCC ou rodar um build real.

Legenda: **ALTO** = quebra fluxo documentado / perde dados ou coerência;
**MÉDIO** = comportamento errado em cenário plausível ou informação incorreta;
**BAIXO** = polimento/robustez; **INFO** = observação; **OK** = conferido e correto.

---

## 1. Comando de build (DryRun)

Comando executado a partir da raiz do projeto:

```
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build.ps1 -DryRun
```

Saída obtida:

```
uv run --no-project --python 3.13 --with pywebview --with pyinstaller python -m PyInstaller --noconfirm --clean --onefile --windowed --name CarbonPulse --icon assets\carbonpulse.ico --add-data ui;ui --add-data src/localization;localization --collect-all webview --collect-all clr_loader --hidden-import webview.platforms.edgechromium src\app.py
```

**OK** - o `-DryRun` imprime o comando e não executa nada (retorna antes do
`& uv`). O comando é coerente com o descrito em `Documentation\PLANO-V0.2.md`
(uv + PyInstaller onefile) e todos os caminhos citados existem em relação à
raiz do projeto:

| Caminho no comando | Existe? |
|---|---|
| `assets\carbonpulse.ico` | sim |
| `ui` (pasta) | sim |
| `src/localization` (pasta) | sim |
| `src\app.py` | sim |

`uv 0.14.0` está instalado nesta máquina. Separador `;` em `--add-data` é o
correto para Windows.

---

## 2. Coerência da versão (0.2)

| Arquivo | Onde | Valor | Situação |
|---|---|---|---|
| `Installer\setup.iss` | `AppVersion` padrão (L7) | `0.2` | OK |
| `Installer\setup.iss` | `OutputBaseFilename` (L33) | `Setup-CarbonPulse-v0.2` | OK |
| `Installer\Instalar.ps1` | `$Version` (L40) | `0.2` | OK |
| `Installer\Instalar.ps1` | ajuda `.DESCRIPTION` (L8) | "versão **0.1**" | **MÉDIO - incorreto** |
| `Installer\Desinstalar.ps1` | - | não cita versão | OK |
| `scripts\build.ps1` | comentário (L3) | "v0.2" | OK |
| `CarbonPulse.exe` (raiz) | `VersionInfo` | vazio (sem FileVersion/ProductVersion) | **MÉDIO - ver 5.2** |

Fora do escopo, mas afeta a mesma coerência (registrar para o bump):

- `Documentation\SEGURANCA.md:154` e `Documentation\ARQUITETURA.md:274` dizem
  que o instalador registra a versão **0.15** (o código grava `0.2`).
- `ui\pages\settings.js:1075` exporta config com `version: "0.1"`.
- `Documentation\MANUAL-PT-BR.md:63` fala em ~12 MB de executável; o
  `CarbonPulse.exe` atual tem 15.195.110 bytes (~14,5 MB).

---

## 3. `Installer\setup.iss` (Inno Setup)

### 3.1 Achados

**A1 - MÉDIO - `edition.txt` não é removido no desinstalar (e a pasta sobra).**
`edition.txt` é criado pelo `[Code]` (L59-64), não pelo `[Files]`. O
desinstalador do Inno só remove o que instalou; `edition.txt` (e a pasta
`data`) permanecem, então `{app}` nunca fica vazia e não é apagada.
*Correção:* adicionar
`[UninstallDelete]` com `Type: files; Name: "{app}\edition.txt"` (e decidir
explicitamente o que fazer com `{app}\data` - hoje ela é preservada em
silêncio, o que é aceitável, mas deveria ser documentado).

**A2 - MÉDIO - dois instaladores disputam a mesma pasta com chaves de
desinstalação diferentes.** `DefaultDirName={localappdata}\Programs\Carbon
Pulse` (L28) é idêntico ao destino de `Instalar.ps1`, mas o Inno cria a própria
entrada em "Aplicativos" (AppId, L23), enquanto o `.ps1` cria
`HKCU\...\Uninstall\CarbonPulse` (Instalar L43). Se os dois forem usados:
duas entradas "Carbon Pulse" na lista, arquivos misturados, e o
`Desinstalar.ps1` apaga a pasta inteira deixando a entrada do Inno órfã (e
vice-versa). Também diferem nos atalhos (Inno cria a subpasta
`Menu Iniciar\Carbon Pulse\`, o `.ps1` cria `Menu Iniciar\Carbon Pulse.lnk`).
*Correção:* eleger UM instalador oficial (ou pastas/AppIds distintos) e
documentar; se os dois continuarem, cada desinstalador deve limpar a chave do
outro.

**A3 - MÉDIO - `Edition` e `EditionLabel` são independentes.** Passar
`/DEdition=basico` sem `/DEditionLabel` gera `AppVerName` terminando em
"- Gratis" (L18-19, L26). Os ids válidos do app são
`gratis|basico|super|extreme|supreme` (`src\core\edition.py:101-128`), sem
nenhuma validação no `.iss` - um typo em `/DEdition` cai silenciosamente na
edição grátis ao abrir o app (`get_edition` normaliza e descarta desconhecido).
*Correção:* mapear id -> rótulo dentro do `.iss` (`#if Edition == "basico"` ...)
ou exigir sempre os dois parâmetros e validar contra a lista.

**A4 - BAIXO - `AppId` não é GUID.** `{{C4rb0n-Pu1se-2026-N4t41}` (L23) é uma
string arbitrária (o Inno aceita), mas a recomendação oficial é GUID e strings
não-GUID são mais sujeitas a colisão/erro de digitação. *Correção:* usar
`AppId={{GUID-real}` e nunca mais mudar.

**A5 - BAIXO - retorno de `SaveStringToFile` ignorado.** (L63) Se o arquivo
estiver bloqueado/somente leitura, a gravação falha sem aviso e o `edition.txt`
fica com conteúdo antigo. *Correção:*
`if not SaveStringToFile(..., '{!Edition perdeu: avisar') then MsgBox(...)`.

**A6 - BAIXO - `setup.iss` é essencialmente invisível na documentação.**
`INSTALAR.txt`, `MANUAL-PT-BR.md` e `LEIA-ME.txt` só falam do `Instalar.ps1`;
nada explica como compilar o Inno (o cabeçalho L2 é a única referência).
*Correção:* documentar (ou criar `scripts\build_installer.ps1`).

**A7 - INFO - sem automação de build do instalador.** Nenhum script chama o
ISCC. O ISCC existe nesta máquina em
`%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe`. Um script lendo uma fonte
única de versão (ver 5.4) evitaria `0.2` duplicado em `setup.iss`,
`Instalar.ps1` e comentário do `build.ps1`.

### 3.2 O que está correto (OK)

- Caminhos relativos existem (relativos à pasta do `.iss`): `TERMOS.txt`,
  `..\assets\carbonpulse.ico` e o `SourceExe` padrão `..\CarbonPulse.exe`.
- `PrivilegesRequired=lowest` + `DefaultDirName={localappdata}\...` coerente
  com instalação por usuário, sem admin.
- `edition.txt` é gravado em `{app}\edition.txt`, exatamente onde o app
  congelado lê (`paths.BASE` = pasta do exe, `src\core\paths.py:15-16`;
  leitura em `src\core\edition.py:201-215`). Conteúdo `gratis` sem quebra de
  linha é aceito (`.strip()` + `_normalize`). A gravação em `ssPostInstall`
  acontece antes do `[Run]` abrir o app - ordem correta.
- Marcador por `mtime` no banco (`edition_bundle_applied`) garante que o
  instalador vence UMA vez, sem sobrescrever escolha posterior do usuário -
  lógica correta (observação: cada reinstalação reaplica a edição se o banco
  já existir; é o comportamento documentado).
- `OutputBaseFilename` com a versão, `Compression=lzma2`, `WizardStyle=modern`,
  `DisableProgramGroupPage=yes`, atalho de desktop opcional via `[Tasks]`,
  `[Run]` com `skipifsilent` - tudo válido para Inno 6.

### 3.3 Codificação (aplicável a `.iss`, `TERMOS.txt` e `.ps1`)

Os arquivos são **UTF-8 sem BOM**. O Inno Setup 6 lê `.iss`/licença como ANSI
sem BOM (cp1252 neste Windows), então "Área de Trabalho" (L46) e os acentos de
`TERMOS.txt` podem aparecer corrompidos ("Ãrea"). O Windows PowerShell 5.1
tem o mesmo problema com `Instalar.ps1`/`Desinstalar.ps1` (mensagens com
"instalação", "usuário" etc.). *Correção:* salvar com BOM UTF-8 (ou manter
100% ASCII). `scripts\build.ps1` já é ASCII puro e não tem o problema.

---

## 4. `Installer\Instalar.ps1`

### 4.1 Achados

**B1 - ALTO - `-InstallDir` personalizado torna o app não desinstalável.**
O parâmetro existe (L31) e o desinstalador copiado é registrado no registro
(L183, L194-195) apontando para `$InstallDir\Desinstalar.ps1`, mas
`Desinstalar.ps1` sempre usa `%LOCALAPPDATA%\Programs\Carbon Pulse` fixo
(Desinstalar L36) e a guarda de caminho (L43-71) aborta para qualquer outra
pasta. Resultado: instalou em `D:\Apps\Carbon Pulse` -> "Desinstalar" nas
Configurações falha com "Guarda de caminho ... Abortando" e a pasta fica.
*Correção:* `Desinstalar.ps1` deve aceitar `-InstallDir` (ou ler
`InstallLocation` da chave HKCU) e aplicar a guarda sobre o valor informado,
mantendo as regras de segurança relativas.

**B2 - MÉDIO - ajuda desatualizada: "versão 0.1"** (L8) enquanto
`$Version = "0.2"` (L40). *Correção:* trocar para 0.2 (e de preferência não
repetir o número na ajuda).

**B3 - MÉDIO - o instalador PowerShell não escreve `edition.txt`.**
O empacotamento de edição só existe no `setup.iss`. Como o app lê
`{app}\edition.txt`, um arquivo antigo deixado por uma instalação Inno na
mesma pasta continua valendo após reinstalar pelo `.ps1` (cenário: usuário
apaga o banco, ou o marcador muda). Também não há como distribuir uma edição
paga pelo caminho documentado (`INSTALAR.txt`/MANUAL). *Correção:* adicionar
`-Edition` validado contra `gratis|basico|super|extreme|supreme`, gravar
`edition.txt` no destino (e remover/avisar sobre um `edition.txt` pré-existente
quando nenhuma edição for passada).

**B4 - BAIXO - parâmetros sem documentação.** `-InstallDir`, `-Silent` e
`-AcceptTerms` existem (L31-33) mas não estão na ajuda do script nem em
`INSTALAR.txt`/`MANUAL-PT-BR.md` (que listam só `-SourceExe`, `-Force`,
`-NoShortcuts`). Além disso, `-Silent` pula a pergunta dos termos sem avisar -
equivale a aceitá-los. *Correção:* documentar (e exigir `-AcceptTerms` no modo
silencioso, se quiser rigor).

**B5 - BAIXO - sem validação do `-InstallDir` na instalação.** Grava em
qualquer caminho digitado (inclusive raiz de disco: `Join-Path 'D:\' exe`
funciona); a guarda só aparece depois, no desinstalar (B1).
*Correção:* avisar/validar na entrada (ex.: exigir pasta dedicada).

**B6 - INFO - `-NoShortcuts` desliga os dois atalhos;** o Inno torna o de
desktop opcional e o do menu obrigatório. Diferença menor de comportamento.

### 4.2 O que está correto (OK)

- `$Version = "0.2"` padrão, com override opcional por pasta `...vX.Y`.
- Localização do exe: pasta do script -> raiz -> `dist`; encontra
  `CarbonPulse.exe` na raiz deste projeto.
- `Desinstalar.ps1` é exigido na pasta do script e copiado ao destino (L88-90,
  L148-151).
- Fechar o app em execução com `-Force` e erro claro sem `-Force`.
- Registro HKCU completo e coerente: `DisplayName`, `DisplayVersion`,
  `Publisher`, `InstallLocation`, `DisplayIcon`, `UninstallString`,
  `QuietUninstallString`, `InstallDate`, `EstimatedSize`, `NoModify`,
  `NoRepair`.
- Atalhos com destino, diretório de trabalho e ícone corretos; `Test-SamePath`
  evita copiar sobre si mesmo; `LOCALAPPDATA` ausente falha com mensagem clara.

---

## 5. `Installer\Desinstalar.ps1`

### 5.1 Achados

**C1 - ALTO - pasta de instalação fixa (mesma causa de B1).** Não há
parâmetro; instalação feita com `-InstallDir` personalizado nunca é removida
(a guarda aborta antes de qualquer remoção). Ver B1 para a correção.

**C2 - BAIXO - entrada do Inno fica órfã.** Se o app foi instalado pelo
`setup.iss`, este script apaga a pasta (inclusive `unins000.exe`) mas não a
chave de desinstalação do Inno, deixando uma entrada quebrada em
"Aplicativos". *Correção:* detectar/chave do Inno (AppId) e remover com
confirmação, ou documentar que os dois fluxos não devem se misturar (A2).

**C3 - INFO - `-KeepData` copia `{app}\data` para
`%LOCALAPPDATA%\Carbon Pulse-Data\data`.** Correto: `paths.DATA_DIR =
BASE\data` (`src\core\paths.py:22`). É um backup, não restauração - não há
caminho automático para trazer os dados de volta; documentado apenas como
"preserva o histórico". *Correção recomendada:* citar no `INSTALAR.txt` como
restaurar (copiar de volta para `{app}\data`).

### 5.2 O que está correto (OK)

- Guarda de caminho sólida: exige `%LOCALAPPDATA%\Programs\<Carbon Pulse>`,
  rejeita raiz, `Programs` pura, `..` (via `GetFullPath`), caminho vazio e
  `LOCALAPPDATA` indefinido.
- Só remove atalhos que apontam para a instalação (ou quebrados com o nome certo).
- Só remove a chave HKCU se `DisplayName` for exatamente "Carbon Pulse".
- `-Force` e `-KeepData` implementados como documentados.
- Fallback assíncrono (`ping` + `rmdir`) para arquivo em uso preserva o
  próprio script durante a limpeza.

---

## 6. `scripts/build.ps1`

### 6.1 Achados

**D1 - MÉDIO - o executável gerado não carrega a versão 0.2.** O PyInstaller
roda sem `--version-file` (L17-30), então `CarbonPulse.exe` não tem
FileVersion/ProductVersion (conferido no exe atual: `VersionInfo` vazio). A
versão 0.2 existe só nos scripts/instaladores. *Correção:* gerar um
`version_info.txt` (ou usar `--version-file`) com `filevers/prodvers = (0,2,0,0)`
e os nomes Carbon Pulse / @estais_bem_morto.

**D2 - BAIXO - `$Args` é variável automática do PowerShell.** (L17) A
atribuição funciona, mas é sombreamento de automática
(`PSAvoidAssignmentToAutomaticVariable`) e confunde quem lê.
*Correção:* renomear para `$uvArgs`.

**D3 - BAIXO - erro pouco amigável quando `uv` não está no PATH.** `& uv @Args`
(L37) lança `CommandNotFoundException` genérica. *Correção:*
`if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { throw "uv não encontrado. Instale: winget install astral-sh.uv" }`.

**D4 - INFO - não constrói o instalador.** Só gera o exe. Poderia ter um
`-Installer` que chamasse o ISCC (A7).

### 6.2 O que está correto (OK)

- `-DryRun` verificado: imprime e sai sem executar (e o `finally` restaura o
  diretório).
- `$Root` calculado a partir de `$PSScriptRoot` e `Push-Location` - funciona
  de qualquer diretório.
- Encerra o app antes de sobrescrever o exe, checa `$LASTEXITCODE`, copia
  `dist\CarbonPulse.exe` para a raiz e limpa `build`, `dist` e
  `CarbonPulse.spec` (nome do spec confere com `--name CarbonPulse`).
- `--no-project` é adequado: não há `pyproject.toml` na raiz.

---

## 7. Parametros documentados x implementados

| Script | Documentado | Implementado | Situação |
|---|---|---|---|
| `Instalar.ps1` | `-SourceExe`, `-Force`, `-NoShortcuts` | + `-InstallDir`, `-Silent`, `-AcceptTerms` | 3 sem documentação (B4) |
| `Desinstalar.ps1` | `-Force`, `-KeepData` | idêntico | OK |
| `build.ps1` | `-DryRun` | idêntico | OK (testado) |
| `setup.iss` | `/DAppVersion`, `/DSourceExe`, `/DOutputDir` (cabeçalho L2) | + `/DEdition`, `/DEditionLabel` | 2 sem documentação (A3) |

---

## 8. Resumo das correções recomendadas (ordem)

1. **B1/C1 (ALTO):** alinhar `Desinstalar.ps1` ao `-InstallDir` usado na instalação
   (parâmetro explícito ou `InstallLocation` do registro, mantendo a guarda).
2. **A2 (MÉDIO):** decidir entre Inno e PowerShell como instalador oficial (ou
   separar pastas/chaves e limpar a do outro).
3. **A1 (MÉDIO):** `[UninstallDelete]` para `edition.txt` (e decisão documentada
   sobre `data`).
4. **B3 (MÉDIO):** `-Edition` no `Instalar.ps1` gravando/limpando `edition.txt`.
5. **A3 (MÉDIO):** validar `/DEdition` e derivar `EditionLabel` no `setup.iss`.
6. **B2 + codificação (MÉDIO):** corrigir "versão 0.1" na ajuda e salvar
   `.iss`/`.ps1`/`TERMOS.txt` com BOM UTF-8 (ou ASCII).
7. **D1 (MÉDIO):** embutir versão 0.2 no exe via `--version-file`.
8. **A7/D4 (INFO):** script único de release com fonte única de versão para
   exe + Inno + `.ps1`.
9. **B4/A6/3.1-A5:** documentar parâmetros restantes, compilar o Inno e checar
   o retorno de `SaveStringToFile`.

O que já está sólido: guarda de caminho e escopo do desinstalador, registro HKCU,
posição/conteúdo do `edition.txt` e a lógica de "aplicar uma vez", caminhos
relativos do `.iss` e do build, e o comando de build do `-DryRun`.
