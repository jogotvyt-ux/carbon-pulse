<#
.SYNOPSIS
    Desinstala o Carbon Pulse do usuário atual.

.DESCRIPTION
    Remove atalhos criados pelo instalador, a chave HKCU de desinstalação e a
    pasta %LOCALAPPDATA%\Programs\Carbon Pulse.

    Segurança:
      * Guarda de caminho: só remove a pasta se ela for exatamente
        %LOCALAPPDATA%\Programs\Carbon Pulse (caminho resolvido).
      * Só remove a chave de registro HKCU do próprio Carbon Pulse.
      * Nunca toca em Program Files, no perfil do usuário ou em outros apps.

.PARAMETER Force
    Não pergunta nada: encerra o aplicativo se estiver aberto e prossegue.

.PARAMETER KeepData
    Preserva o histórico/banco copiando a pasta data para
    %LOCALAPPDATA%\Carbon Pulse-Data antes de remover a instalação.

.EXAMPLE
    powershell -NoProfile -ExecutionPolicy Bypass -File .\Desinstalar.ps1 -Force
#>
[CmdletBinding()]
param(
    [switch]$Force,
    [switch]$KeepData
)

$ErrorActionPreference = "Stop"

$AppName      = "Carbon Pulse"
$ExeName      = "CarbonPulse.exe"
$ProcessName  = [System.IO.Path]::GetFileNameWithoutExtension($ExeName)
$InstallDir   = Join-Path $env:LOCALAPPDATA "Programs\$AppName"
$UninstallKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\CarbonPulse"

function Write-Step { param([string]$Text) Write-Host "[Carbon Pulse] $Text" -ForegroundColor Cyan }
function Write-Ok   { param([string]$Text) Write-Host "[  OK  ] $Text" -ForegroundColor Green }
function Write-Warn { param([string]$Text) Write-Host "[AVISO ] $Text" -ForegroundColor Yellow }

function Assert-SafeInstallDir {
    param([string]$Path)

    if ([string]::IsNullOrWhiteSpace($Path)) {
        throw "Guarda de caminho: caminho de instalação vazio. Abortando."
    }
    if (-not $env:LOCALAPPDATA) {
        throw "Guarda de caminho: LOCALAPPDATA não definido. Abortando."
    }

    $full = [System.IO.Path]::GetFullPath($Path)
    $programsRoot = [System.IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA "Programs"))
    $comparison = [StringComparison]::OrdinalIgnoreCase

    if (-not $full.StartsWith($programsRoot + [System.IO.Path]::DirectorySeparatorChar, $comparison)) {
        throw "Guarda de caminho: '$full' não está dentro de '$programsRoot'. Abortando."
    }
    if ($full -eq $programsRoot) {
        throw "Guarda de caminho: '$full' é a própria pasta Programs. Abortando."
    }
    if ((Split-Path -Leaf $full) -ne $AppName) {
        throw "Guarda de caminho: a pasta deve se chamar '$AppName'. Abortando."
    }
    if ((Split-Path -Leaf (Split-Path -Parent $full)) -ne "Programs") {
        throw "Guarda de caminho: a pasta pai deve ser 'Programs'. Abortando."
    }

    return $full
}

$InstallDir = Assert-SafeInstallDir $InstallDir
Write-Step "Desinstalando $AppName de: $InstallDir"

# ------------------------------------------------------- encerrar se necessário
$running = @(Get-Process -Name $ProcessName -ErrorAction SilentlyContinue)
if ($running.Count -gt 0) {
    if (-not $Force) {
        Write-Warn "$AppName está aberto (PID: $($running.Id -join ', '))."
        $answer = Read-Host "Fechar agora? (s/N)"
        if ($answer -notmatch '^(s|y)') {
            throw "Desinstalação cancelada. Feche o $AppName e tente novamente (ou use -Force)."
        }
    }
    Write-Step "Encerrando $AppName (PID: $($running.Id -join ', '))..."
    $running | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 800
}

# --------------------------------------------------------------------- atalhos
$desktop  = [Environment]::GetFolderPath("Desktop")
$programs = [Environment]::GetFolderPath("Programs")
if (-not $desktop)  { $desktop  = Join-Path $env:USERPROFILE "Desktop" }
if (-not $programs) { $programs = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs" }

$shortcutPaths = @(
    (Join-Path $desktop  "$AppName.lnk"),
    (Join-Path $programs "$AppName.lnk")
)

$shell = $null
foreach ($linkPath in $shortcutPaths) {
    if (-not (Test-Path -LiteralPath $linkPath)) { continue }
    $remove = $true
    try {
        if (-not $shell) { $shell = New-Object -ComObject WScript.Shell }
        $target = $shell.CreateShortcut($linkPath).TargetPath
        if ($target -and $target.StartsWith($InstallDir, [StringComparison]::OrdinalIgnoreCase) -eq $false) {
            $remove = $false
            Write-Warn "Atalho '$linkPath' aponta para '$target'; não é do Carbon Pulse. Mantido."
        }
    } catch {
        # atalho quebrado/ilegível: é nosso por nome, remove.
    }
    if ($remove) {
        Remove-Item -LiteralPath $linkPath -Force
        Write-Ok "Atalho removido: $linkPath"
    }
}

# -------------------------------------------------------------------- registro
if (Test-Path -LiteralPath $UninstallKey) {
    $displayName = $null
    try {
        $displayName = (Get-ItemProperty -Path $UninstallKey -Name DisplayName -ErrorAction Stop).DisplayName
    } catch {
        $displayName = $null
    }
    if ($displayName -and $displayName -ne $AppName) {
        Write-Warn "Chave '$UninstallKey' tem DisplayName '$displayName'; não é do Carbon Pulse. Mantida."
    } else {
        Remove-Item -LiteralPath $UninstallKey -Recurse -Force
        Write-Ok "Chave de desinstalação removida: $UninstallKey"
    }
} else {
    Write-Step "Chave de desinstalação não encontrada (nada a remover)."
}

# ----------------------------------------------------------------- preservar dados
if ($KeepData) {
    $dataDir = Join-Path $InstallDir "data"
    if (Test-Path -LiteralPath $dataDir) {
        $preserved = Join-Path $env:LOCALAPPDATA "Carbon Pulse-Data"
        $preservedData = Join-Path $preserved "data"
        New-Item -ItemType Directory -Path $preservedData -Force | Out-Null
        Get-ChildItem -LiteralPath $dataDir -Force | Copy-Item -Destination $preservedData -Recurse -Force
        Write-Ok "Dados preservados em: $preserved"
    } else {
        Write-Step "Nenhuma pasta de dados encontrada para preservar."
    }
}

# ---------------------------------------------------------------- pasta do app
if (Test-Path -LiteralPath $InstallDir) {
    try {
        Remove-Item -LiteralPath $InstallDir -Recurse -Force -ErrorAction Stop
        Write-Ok "Pasta removida: $InstallDir"
    } catch {
        Write-Warn "Não foi possível remover tudo agora: $($_.Exception.Message)"
        $selfPath = $null
        if ($PSCommandPath) { $selfPath = [System.IO.Path]::GetFullPath($PSCommandPath) }

        Get-ChildItem -LiteralPath $InstallDir -Force -ErrorAction SilentlyContinue |
            Where-Object { -not $selfPath -or -not [string]::Equals($_.FullName, $selfPath, [StringComparison]::OrdinalIgnoreCase) } |
            Remove-Item -Recurse -Force -ErrorAction SilentlyContinue

        $cmdLine = 'ping 127.0.0.1 -n 3 >nul & rmdir /s /q "' + $InstallDir + '"'
        Start-Process -FilePath (Join-Path $env:SystemRoot "System32\cmd.exe") -ArgumentList "/c", $cmdLine -WindowStyle Hidden
        Write-Warn "A pasta restante será removida em alguns segundos."
    }
} else {
    Write-Step "Pasta de instalação não encontrada (nada a remover)."
}

Write-Host ""
Write-Host "$AppName desinstalado." -ForegroundColor Green
exit 0
