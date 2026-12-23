<#
.SYNOPSIS
    Build do CARBON PULSE v0.2 (PyInstaller onefile).
.DESCRIPTION
    Encerra o app em execucao, roda o PyInstaller via uv run, copia
    dist\CarbonPulse.exe para a raiz do projeto e limpa os temporarios.
.PARAMETER DryRun
    Apenas imprime os comandos, sem executar.
#>
[CmdletBinding()]
param([switch]$DryRun)

$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot | Split-Path -Parent
Push-Location $Root
try {
    $Args = @(
        'run', '--no-project', '--python', '3.13',
        '--with', 'pywebview', '--with', 'pyinstaller',
        'python', '-m', 'PyInstaller',
        '--noconfirm', '--clean', '--onefile', '--windowed',
        '--name', 'CarbonPulse',
        '--icon', 'assets\carbonpulse.ico',
        '--add-data', 'ui;ui',
        '--add-data', 'src/localization;localization',
        '--collect-all', 'webview',
        '--collect-all', 'clr_loader',
        '--hidden-import', 'webview.platforms.edgechromium',
        'src\app.py'
    )
    if ($DryRun) {
        Write-Host ('uv ' + ($Args -join ' '))
        return
    }
    Get-Process -Name CarbonPulse -ErrorAction SilentlyContinue | Stop-Process -Force
    Start-Sleep -Seconds 1
    & uv @Args
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller falhou com codigo $LASTEXITCODE." }
    Copy-Item -LiteralPath 'dist\CarbonPulse.exe' -Destination 'CarbonPulse.exe' -Force
    Remove-Item 'build', 'dist', 'CarbonPulse.spec' -Recurse -Force -ErrorAction SilentlyContinue
    $exe = Get-Item 'CarbonPulse.exe'
    Write-Host ("Build concluido: {0} ({1:N1} MB)" -f $exe.FullName, ($exe.Length / 1MB))
} finally {
    Pop-Location
}
