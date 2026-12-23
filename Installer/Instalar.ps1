<#
.SYNOPSIS
    Instala o Carbon Pulse para o usuário atual (sem administrador).

.DESCRIPTION
    Copia CarbonPulse.exe para %LOCALAPPDATA%\Programs\Carbon Pulse, cria atalhos
    (Área de Trabalho e Menu Iniciar) e registra a desinstalação em HKCU com
    DisplayName "Carbon Pulse", Publisher "@estais_bem_morto" e versão 0.1.

    Nenhuma configuração do sistema é alterada fora de HKCU e da pasta do
    usuário. Este script NÃO deve ser executado sem querer: ele é o instalador.

.PARAMETER SourceExe
    Caminho do CarbonPulse.exe. Se omitido, procura na pasta do script, na raiz
    do projeto e em .\dist.

.PARAMETER Force
    Reinstala mesmo se o aplicativo estiver aberto (encerra antes de copiar).

.PARAMETER NoShortcuts
    Não cria atalhos.

.EXAMPLE
    powershell -NoProfile -ExecutionPolicy Bypass -File .\Instalar.ps1
#>
[CmdletBinding()]
param(
    [string]$SourceExe = "",
    [switch]$Force,
    [switch]$NoShortcuts,
    [string]$InstallDir = "",
    [switch]$Silent,
    [switch]$AcceptTerms
)

$ErrorActionPreference = "Stop"

$AppName         = "Carbon Pulse"
$Publisher       = "@estais_bem_morto"
$Version         = "0.2"
$ExeName         = "CarbonPulse.exe"
$ProcessName     = [System.IO.Path]::GetFileNameWithoutExtension($ExeName)
$UninstallKey    = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\CarbonPulse"
$ScriptRoot      = $PSScriptRoot
if ($ScriptRoot -match '(?i)v(\d+\.\d+)$') { $Version = $Matches[1] }
$UninstallerSrc  = Join-Path $ScriptRoot "Desinstalar.ps1"

function Write-Step { param([string]$Text) Write-Host "[Carbon Pulse] $Text" -ForegroundColor Cyan }
function Write-Ok   { param([string]$Text) Write-Host "[  OK  ] $Text" -ForegroundColor Green }
function Write-Warn { param([string]$Text) Write-Host "[AVISO ] $Text" -ForegroundColor Yellow }

function Test-SamePath {
    param([string]$A, [string]$B)
    if (-not $A -or -not $B) { return $false }
    try {
        $fa = [System.IO.Path]::GetFullPath($A)
        $fb = [System.IO.Path]::GetFullPath($B)
        return [string]::Equals($fa, $fb, [StringComparison]::OrdinalIgnoreCase)
    } catch {
        return $false
    }
}

if (-not $env:LOCALAPPDATA) {
    throw "A variável de ambiente LOCALAPPDATA não está definida. Instalação impossível."
}

# ---------------------------------------------------------------- localizar exe
if (-not $SourceExe) {
    $candidates = @(
        (Join-Path $ScriptRoot $ExeName),
        (Join-Path (Split-Path $ScriptRoot -Parent) $ExeName),
        (Join-Path (Split-Path $ScriptRoot -Parent) "dist\$ExeName")
    )
    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
            $SourceExe = $candidate
            break
        }
    }
}

if (-not $SourceExe -or -not (Test-Path -LiteralPath $SourceExe -PathType Leaf)) {
    throw "CarbonPulse.exe não encontrado. Coloque-o na raiz do projeto ou use -SourceExe `"C:\caminho\CarbonPulse.exe`"."
}
$SourceExe = (Resolve-Path -LiteralPath $SourceExe).Path

if (-not (Test-Path -LiteralPath $UninstallerSrc -PathType Leaf)) {
    throw "Desinstalar.ps1 não encontrado em: $ScriptRoot"
}

# ------------------------------------------- termos de uso e pasta (interativo)
if (-not $InstallDir) { $InstallDir = Join-Path $env:LOCALAPPDATA "Programs\$AppName" }
if (-not $Silent) {
    Write-Host ""
    Write-Host "  ================ CARBON PULSE v$Version ================" -ForegroundColor Red
    Write-Host "  TERMOS DE USO (resumo)" -ForegroundColor Yellow
    Write-Host "  - Voce pode instalar e usar o app no seu computador."
    Write-Host "  - Nao redistribua nem venda sem autorizacao do @estais_bem_morto."
    Write-Host "  - O app e fornecido 'como esta': faca backup antes de"
    Write-Host "    otimizacoes arriscadas (o proprio app avisa e permite desfazer)."
    Write-Host "  - Nenhum dado seu sai do seu PC."
    Write-Host "  ========================================================" -ForegroundColor Red
    Write-Host ""
    if (-not $AcceptTerms) {
        $resposta = Read-Host "  Aceita os termos? Digite S para sim ou N para cancelar"
        if ($resposta -notmatch '^(?i)s') {
            Write-Host "  Instalacao cancelada." -ForegroundColor Yellow
            exit 1
        }
    }
    $entrada = Read-Host "  Onde instalar? (Enter = $InstallDir)"
    if ($entrada -and $entrada.Trim()) {
        $InstallDir = [Environment]::ExpandEnvironmentVariables($entrada.Trim().Trim('"'))
        if (-not [System.IO.Path]::IsPathRooted($InstallDir)) {
            $InstallDir = Join-Path (Get-Location).Path $InstallDir
        }
    }
    Write-Host ""
}
$TargetExe = Join-Path $InstallDir $ExeName
$UninstallerDst  = Join-Path $InstallDir "Desinstalar.ps1"

Write-Step "Instalando $AppName v$Version para $env:USERNAME"
Write-Step "Origem:  $SourceExe"
Write-Step "Destino: $InstallDir"

# ------------------------------------------------------- fechar app se aberto
$running = @(Get-Process -Name $ProcessName -ErrorAction SilentlyContinue)
if ($running.Count -gt 0) {
    if (-not $Force) {
        throw "$AppName está aberto (PID: $($running.Id -join ', ')). Feche-o ou execute com -Force."
    }
    Write-Warn "Encerrando $AppName em execução (PID: $($running.Id -join ', '))..."
    $running | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 800
}

# --------------------------------------------------------------- copiar files
New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
if (Test-SamePath $SourceExe $TargetExe) {
    Write-Ok "Executável já está no destino: $TargetExe"
} else {
    Copy-Item -LiteralPath $SourceExe -Destination $TargetExe -Force
    Write-Ok "Executável instalado: $TargetExe"
}

if (-not (Test-SamePath $UninstallerSrc $UninstallerDst)) {
    Copy-Item -LiteralPath $UninstallerSrc -Destination $UninstallerDst -Force
    Write-Ok "Desinstalador instalado: $UninstallerDst"
}

# ------------------------------------------------------------------- atalhos
if (-not $NoShortcuts) {
    $shell = New-Object -ComObject WScript.Shell
    $desktop = [Environment]::GetFolderPath("Desktop")
    if (-not $desktop) { $desktop = Join-Path $env:USERPROFILE "Desktop" }
    $programs = [Environment]::GetFolderPath("Programs")
    if (-not $programs) { $programs = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs" }

    $shortcutPaths = @(
        (Join-Path $desktop  "$AppName.lnk"),
        (Join-Path $programs "$AppName.lnk")
    )
    foreach ($linkPath in $shortcutPaths) {
        $parent = Split-Path -Parent $linkPath
        if (-not (Test-Path -LiteralPath $parent)) {
            New-Item -ItemType Directory -Path $parent -Force | Out-Null
        }
        $shortcut = $shell.CreateShortcut($linkPath)
        $shortcut.TargetPath       = $TargetExe
        $shortcut.WorkingDirectory = $InstallDir
        $shortcut.IconLocation     = "$TargetExe,0"
        $shortcut.Description      = "$AppName v$Version"
        $shortcut.Save()
        Write-Ok "Atalho criado: $linkPath"
    }
}

# -------------------------------------------------------- chave de desinstalação
New-Item -Path $UninstallKey -Force | Out-Null

$uninstallCmd = 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "' + $UninstallerDst + '"'
$quietCmd     = $uninstallCmd + ' -Force'
$sizeKb       = [int][Math]::Ceiling((Get-Item -LiteralPath $TargetExe).Length / 1KB)
$installDate  = Get-Date -Format "yyyyMMdd"

$stringProps = [ordered]@{
    DisplayName     = $AppName
    DisplayVersion  = $Version
    Publisher       = $Publisher
    InstallLocation = $InstallDir
    DisplayIcon     = $TargetExe
    UninstallString = $uninstallCmd
    QuietUninstallString = $quietCmd
    InstallDate     = $installDate
}
$dwordProps = [ordered]@{
    EstimatedSize = $sizeKb
    NoModify      = 1
    NoRepair      = 1
}

foreach ($name in $stringProps.Keys) {
    New-ItemProperty -Path $UninstallKey -Name $name -Value $stringProps[$name] -PropertyType String -Force | Out-Null
}
foreach ($name in $dwordProps.Keys) {
    New-ItemProperty -Path $UninstallKey -Name $name -Value $dwordProps[$name] -PropertyType DWord -Force | Out-Null
}
Write-Ok "Registro de desinstalação criado: $UninstallKey"

Write-Host ""
Write-Host "$AppName v$Version instalado com sucesso." -ForegroundColor Green
Write-Host "Abra pelo atalho '$AppName' ou por: $TargetExe"
Write-Host "Desinstalar: $UninstallerDst (ou Configurações > Aplicativos)."
exit 0
