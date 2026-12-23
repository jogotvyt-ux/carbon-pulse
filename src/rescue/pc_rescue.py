"""Resgate do PC (Carbon Pulse) - diagnóstico e recuperação assistida no Windows.

Analisa o computador usando dados reais do WMI/CIM (via PowerShell), do registro,
dos contadores de desempenho e, no nível completo, do log de eventos e do DISM
(somente leitura com ``/ScanHealth``, quando executado como administrador).

Níveis de análise
-----------------
- ``rapido``   : WMI básico (memória, CPU, processos, discos, serviços, dispositivos,
                 inicialização, temporários, energia, Windows Update e rede).
- ``completo`` : tudo do rápido + log de eventos + tempo de inicialização + DISM
                 ScanHealth + consulta online de atualizações pendentes.

Modos de reparo
---------------
- ``inteligente``: somente reparos seguros (baixo risco) escolhidos pelo usuário.
- ``avancado``   : inclui reparos avançados; qualquer reparo perigoso exige
                   ``autorizar=True`` explícito - nunca roda sem autorização.

Cada problema encontrado é devolvido como::

    {
      "id": str, "titulo": str, "causa_provavel": str, "gravidade": 1..5,
      "evidencias": [str, ...], "solucao": str, "beneficio": str,
      "risco": str, "reversivel": bool, "acao": str ("info" ou id de reparo)
    }

Interface entre módulos (CONTRACT.md): :func:`routes` devolve
``{"/api/resgate/...": callable}``.

Este módulo é autossuficiente: não importa nada do projeto (usa ``src/core/db.py``
somente se estiver disponível) e usa apenas a biblioteca padrão do Python.
"""

from __future__ import annotations

import copy
import ctypes
import json
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

# ---------------------------------------------------------------------------
# Constantes gerais
# ---------------------------------------------------------------------------

IS_WINDOWS = os.name == "nt"
BASE_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BASE_DIR / "data" / "rescue"
CREATE_NO_WINDOW = 0x08000000 if IS_WINDOWS else 0
FILE_ATTRIBUTE_REPARSE_POINT = 0x400
IDADE_MINIMA_TEMP = 24 * 3600          # nunca apaga temporário com menos de 24 h
LIMITE_MANIFESTO_TEMP = 50000         # máximo de arquivos registrados no snapshot

NIVEIS = ("rapido", "completo")
NOMES_NIVEIS = {"rapido": "Rápido", "completo": "Completo"}
MODOS_REPARO = ("inteligente", "avancado")
NOMES_MODOS_REPARO = {"inteligente": "Recuperação inteligente", "avancado": "Recuperação avançada"}

# Processos que nunca devem ser interrompidos (CONTRACT.md, regra 5).
PROCESSOS_CRITICOS = {
    "csrss", "winlogon", "wininit", "services", "lsass",
    "smss", "fontdrvhost", "dwm", "audiodg",
}

# Serviços essenciais: se estiverem parados, a gravidade é alta.
SERVICOS_ESSENCIAIS = {
    "rpcss", "dcomlaunch", "eventlog", "plugplay", "power", "profsvc", "themes",
    "winmgmt", "gpsvc", "cryptsvc", "mpssvc", "windefend", "dhcp", "dnscache",
    "nlasvc", "netprofm", "wlansvc", "audiosrv", "audioendpointbuilder",
}

# Serviços de atualização/terceiros que normalmente ficam sob demanda.
SERVICOS_ATUALIZADORES = {
    "brave", "edgeupdate", "edgeupdatem", "googleupdate", "gupdate", "gupdatem",
    "mozillamaintenance", "nvidia telemetry container", "adobearmsvc",
}

# Nunca iniciar/parar estes serviços automaticamente em reparos de resgate.
SERVICOS_PROTEGIDOS_REPARO = {
    "windefend", "mpssvc", "wuauserv", "bits", "cryptsvc", "trustedinstaller",
    "msiserver", "rpcss", "dcomlaunch", "eventlog", "plugplay", "power",
    "profsvc", "themes", "winmgmt",
}

ROTULOS_GRAVIDADE = {1: "Informativa", 2: "Baixa", 3: "Média", 4: "Alta", 5: "Crítica"}

CODIGOS_DISPOSITIVO = {
    1: "Não configurado corretamente",
    3: "Driver corrompido",
    10: "Não é possível iniciar o dispositivo",
    12: "Recursos insuficientes",
    18: "É necessário reinstalar os drivers",
    19: "Registro do dispositivo corrompido",
    22: "Dispositivo desativado",
    24: "Dispositivo ausente ou funcionando incorretamente",
    28: "Driver não instalado",
    29: "Firmware do dispositivo inválido",
    31: "Não é possível carregar o driver",
    32: "Serviço do driver não iniciou",
    37: "Falha ao inicializar o driver",
    39: "Driver corrompido ou ausente",
    43: "O driver relatou uma falha",
}

GUIAS_PLANO_ENERGIA = {
    "381b4222-f694-41f0-9685-ff5bb260df2e": "Equilibrado",
    "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c": "Alto desempenho",
    "a1841308-3541-4fab-bc81-f71556f20b4a": "Economia de energia",
    "e9a42b02-d5df-448d-aa00-03f14749eb61": "Desempenho máximo",
}

# ---------------------------------------------------------------------------
# Utilitários
# ---------------------------------------------------------------------------


def _agora() -> str:
    """Data/hora local em ISO 8601 (com fuso)."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _num(valor: Any, padrao: float = 0.0) -> float:
    """Converte para número de forma tolerante (None, '', '12,5' etc.)."""
    try:
        if valor is None or valor == "":
            return padrao
        if isinstance(valor, bool):
            return float(valor)
        return float(str(valor).replace(",", "."))
    except (TypeError, ValueError):
        return padrao


def _as_list(valor: Any) -> list:
    """Normaliza o resultado do ConvertTo-Json (objeto único ou lista/nulo)."""
    if valor is None:
        return []
    if isinstance(valor, list):
        return valor
    return [valor]


def _gb(bytes_: float) -> str:
    return f"{bytes_ / 1024 ** 3:.1f} GB"


def _mb(bytes_: float) -> str:
    return f"{bytes_ / 1024 ** 2:.0f} MB"


def _resumir(texto: Any, limite: int = 180) -> str:
    texto = re.sub(r"\s+", " ", str(texto or "")).strip()
    return texto[:limite] + ("…" if len(texto) > limite else "")


def is_admin() -> bool:
    """True quando o processo tem privilégios de administrador."""
    if not IS_WINDOWS:
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Execução de comandos
# ---------------------------------------------------------------------------


def _oem_encoding() -> str:
    """Code page OEM do console (usada por DISM/SFC/netsh)."""
    if not IS_WINDOWS:
        return "utf-8"
    try:
        return f"cp{int(ctypes.windll.kernel32.GetOEMCP())}"
    except Exception:
        return "cp850"


def _decodificar_saida(bruto: bytes, encoding: str | None = None) -> str:
    """Decodifica saída de comandos do Windows (UTF-16 do SFC, OEM do DISM...)."""
    if not bruto:
        return ""
    if encoding:
        return bruto.decode(encoding, errors="replace")
    if bruto.count(b"\x00") > max(4, len(bruto) // 4):
        return bruto.decode("utf-16-le", errors="replace")
    return bruto.decode(_oem_encoding(), errors="replace")


def _exec(cmd: list[str], timeout: int = 120) -> tuple[int | None, str]:
    """Executa um comando e devolve (código de saída, texto)."""
    try:
        proc = subprocess.run(
            cmd, capture_output=True, timeout=timeout, creationflags=CREATE_NO_WINDOW
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, f"Falha ao executar {cmd[0]}: {exc}"
    return proc.returncode, _decodificar_saida(proc.stdout + proc.stderr)


_PS_PRE = (
    "$ErrorActionPreference='SilentlyContinue'; "
    "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; "
)


def _ps(script: str, timeout: int = 120) -> str | None:
    """Executa um script PowerShell e devolve o stdout (UTF-8) ou None."""
    if not IS_WINDOWS:
        return None
    cmd = [
        "powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
        "-Command", script,
    ]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, timeout=timeout, creationflags=CREATE_NO_WINDOW
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return proc.stdout.decode("utf-8", errors="replace")


def _ps_json(script: str, timeout: int = 120) -> Any:
    """Executa PowerShell que termina em ConvertTo-Json e devolve o objeto."""
    texto = _ps(script, timeout=timeout)
    if not texto:
        return None
    texto = texto.strip().lstrip("\ufeff")
    try:
        return json.loads(texto)
    except json.JSONDecodeError:
        pass
    inicios = [pos for pos in (texto.find("{"), texto.find("[")) if pos >= 0]
    if not inicios:
        return None
    try:
        return json.JSONDecoder().raw_decode(texto[min(inicios):])[0]
    except json.JSONDecodeError:
        return None


def _run_stream(
    cmd: list[str],
    timeout: int,
    on_line: Callable[[str], None] | None = None,
    encoding: str | None = None,
) -> tuple[int | None, bool, str]:
    """Executa um comando lendo a saída linha a linha (progresso real).

    Retorna ``(código, expirou, texto)``. Usa ``os.read`` para não bloquear e
    separa linhas por ``\\r``, ``\\n`` ou ``\\r\\n`` (o DISM desenha a barra com
    retorno de carro).
    """
    try:
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            creationflags=CREATE_NO_WINDOW,
        )
    except OSError as exc:
        return None, False, f"não foi possível executar: {exc}"
    linhas: list[str] = []

    def _emitir(parte: bytes) -> None:
        if not parte:
            return
        linha = _decodificar_saida(parte, encoding).rstrip()
        if not linha:
            return
        linhas.append(linha)
        if on_line:
            try:
                on_line(linha)
            except Exception:
                pass

    def _leitor() -> None:
        restante = b""
        try:
            while True:
                bloco = os.read(proc.stdout.fileno(), 4096)
                if not bloco:
                    break
                restante += bloco
                partes = re.split(rb"\r\n|\r|\n", restante)
                restante = partes.pop()
                for parte in partes:
                    _emitir(parte)
            _emitir(restante)
        except (OSError, ValueError):
            pass

    thread = threading.Thread(target=_leitor, name="rescue-stream", daemon=True)
    thread.start()
    expirou = False
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        expirou = True
        proc.kill()
        proc.wait()
    thread.join(timeout=5)
    return proc.returncode, expirou, "\n".join(linhas)


def _ps_quote(valor: str) -> str:
    return "'" + str(valor).replace("'", "''") + "'"


def _nome_servico_valido(nome: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9_.\-]{1,120}", str(nome or "")))


# ---------------------------------------------------------------------------
# Modelo de dados
# ---------------------------------------------------------------------------


@dataclass
class Problem:
    """Um problema encontrado na análise, sempre com evidências reais."""

    id: str
    titulo: str
    causa_provavel: str
    gravidade: int
    evidencias: list[str]
    solucao: str
    beneficio: str
    risco: str
    reversivel: bool
    acao: str
    categoria: str = "sistema"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "titulo": self.titulo,
            "causa_provavel": self.causa_provavel,
            "gravidade": int(max(1, min(5, self.gravidade))),
            "evidencias": list(self.evidencias),
            "solucao": self.solucao,
            "beneficio": self.beneficio,
            "risco": self.risco,
            "reversivel": bool(self.reversivel),
            "acao": self.acao,
            "categoria": self.categoria,
        }


@dataclass
class _Ctx:
    """Contexto de uma análise (dados coletados, problemas e métricas)."""

    nivel: str
    admin: bool
    dados: dict = field(default_factory=dict)
    problemas: list[Problem] = field(default_factory=list)
    metricas: dict = field(default_factory=dict)
    nao_disponivel: list[dict] = field(default_factory=list)
    sub: Callable[[str, float], None] = staticmethod(lambda *_a, **_k: None)

    def indisponivel(self, id_: str, nome: str, motivo: str) -> None:
        if any(item["id"] == id_ for item in self.nao_disponivel):
            return
        self.nao_disponivel.append({"id": id_, "nome": nome, "motivo": motivo})

    def add(self, problema: Problem) -> None:
        """Adiciona um problema, mesclando evidências se o id já existir."""
        for existente in self.problemas:
            if existente.id == problema.id:
                existente.gravidade = max(existente.gravidade, problema.gravidade)
                for evidencia in problema.evidencias:
                    if evidencia not in existente.evidencias:
                        existente.evidencias.append(evidencia)
                if problema.acao != "info":
                    existente.acao = problema.acao
                return
        self.problemas.append(problema)

    def basico(self) -> dict:
        if "basico" not in self.dados:
            self.dados["basico"] = _ps_json(_PS_BASICO, timeout=150) or {}
        return self.dados["basico"]


# ---------------------------------------------------------------------------
# Coleta de dados (PowerShell/WMI)
# ---------------------------------------------------------------------------

_PS_BASICO = r"""
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$os = Get-CimInstance Win32_OperatingSystem
$cs = Get-CimInstance Win32_ComputerSystem
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$loads = @()
foreach ($i in 1..3) {
  $loads += [int]((Get-CimInstance Win32_Processor | Select-Object -First 1).LoadPercentage)
  Start-Sleep -Milliseconds 700
}
$procsRam = @(Get-Process | Where-Object Id -ne $PID | Sort-Object WorkingSet64 -Descending | Select-Object -First 10 Name, Id, @{n='ram_mb'; e={[math]::Round($_.WorkingSet64 / 1MB, 1)}})
$procsCpu = @(Get-CimInstance Win32_PerfFormattedData_PerfProc_Process | Where-Object { $_.Name -ne '_Total' -and $_.Name -ne 'Idle' -and $_.IDProcess -ne $PID } | Sort-Object PercentProcessorTime -Descending | Select-Object -First 8 Name, IDProcess, PercentProcessorTime, WorkingSetPrivate)
$discos = @(Get-CimInstance Win32_DiskDrive | Select-Object Model, Status, MediaType, Size, InterfaceType)
$discosFisicos = @(Get-PhysicalDisk | Select-Object FriendlyName, MediaType, HealthStatus, OperationalStatus, Size)
$desempenhoDisco = Get-CimInstance Win32_PerfFormattedData_PerfDisk_PhysicalDisk | Where-Object Name -eq '_Total' | Select-Object PercentIdleTime, AvgDiskSecPerTransfer, CurrentDiskQueueLength, DiskReadsPerSec, DiskWritesPerSec
$smart = @(Get-CimInstance -Namespace root/wmi -ClassName MSStorageDriver_FailurePredictStatus | Select-Object InstanceName, PredictFailure, Reason)
$startup = @(Get-CimInstance Win32_StartupCommand | Select-Object Name, Command, Location, User)
$servicosParados = @(Get-CimInstance Win32_Service | Where-Object { $_.StartMode -eq 'Auto' -and $_.State -ne 'Running' } | Select-Object Name, DisplayName, State, StartMode)
$wu = Get-CimInstance Win32_Service -Filter "Name='wuauserv'" | Select-Object Name, State, StartMode
$pnp = @(Get-CimInstance Win32_PnPEntity | Where-Object { $_.ConfigManagerErrorCode -ne 0 } | Select-Object Name, ConfigManagerErrorCode, Status, PNPClass, DeviceID)
$driversParados = @(Get-CimInstance Win32_SystemDriver | Where-Object { $_.StartMode -eq 'Auto' -and $_.State -ne 'Running' } | Select-Object Name, DisplayName, State)
$bateria = @(Get-CimInstance Win32_Battery | Select-Object Name, EstimatedChargeRemaining, BatteryStatus)
$planoEnergia = (powercfg /getactivescheme)
$adaptadores = @(Get-NetAdapter | Select-Object Name, Status, LinkSpeed, MediaType, InterfaceDescription)
$ipcfg = @(Get-NetIPConfiguration | Select-Object InterfaceAlias, @{n='gw'; e={($_.IPv4DefaultGateway | Select-Object -First 1).NextHop}}, @{n='ip'; e={($_.IPv4Address | Select-Object -First 1).IPAddress}})
$dns = @(Resolve-DnsName -Name 'www.msftconnecttest.com' -QuickTimeout | Select-Object -First 2 Name, Type, IPAddress)
$thermal = @(Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature | Select-Object InstanceName, CurrentTemperature)
$thermal2 = @(Get-CimInstance Win32_PerfFormattedData_Counters_ThermalZoneInformation | Select-Object Name, Temperature, PercentPassiveLimit, ThrottleReasons)
$qfe = Get-CimInstance Win32_QuickFixEngineering | Sort-Object InstalledOn -Descending | Select-Object -First 1 HotFixID, @{n='InstalledOn'; e={ if ($_.InstalledOn) { $_.InstalledOn.ToString('yyyy-MM-dd') } else { '' } }}
$reboot = [ordered]@{
  cbs = Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending'
  windows_update = Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired'
  renomeacao_arquivos = [bool](Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager' -Name PendingFileRenameOperations).PendingFileRenameOperations
}
[ordered]@{
  os = [ordered]@{ caption = $os.Caption; version = $os.Version; build = "$($os.BuildNumber)"; total_kb = [double]$os.TotalVisibleMemorySize; free_kb = [double]$os.FreePhysicalMemory; ultimo_boot = $os.LastBootUpTime.ToString('yyyy-MM-dd HH:mm:ss') }
  maquina = [ordered]@{ fabricante = $cs.Manufacturer; modelo = $cs.Model }
  cpu = [ordered]@{ nome = $cpu.Name; nucleos = [int]$cpu.NumberOfCores; logicos = [int]$cpu.NumberOfLogicalProcessors; carga = $loads; clock_atual = [int]$cpu.CurrentClockSpeed; clock_max = [int]$cpu.MaxClockSpeed }
  processos_ram = $procsRam
  processos_cpu = $procsCpu
  discos = $discos
  discos_fisicos = $discosFisicos
  desempenho_disco = $desempenhoDisco
  smart = $smart
  startup = $startup
  servicos_parados = $servicosParados
  wuauserv = $wu
  pnp_erros = $pnp
  drivers_parados = $driversParados
  bateria = $bateria
  plano_energia = "$planoEnergia"
  adaptadores_rede = $adaptadores
  rede_config = $ipcfg
  dns = $dns
  thermal = $thermal
  thermal_info = $thermal2
  ultimo_patch = $qfe
  reboot_pendente = $reboot
} | ConvertTo-Json -Depth 6 -Compress
"""

_PS_TEMP = r"""
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$dirs = @([ordered]@{ caminho = $env:TEMP; escopo = 'usuario' })
$winTemp = Join-Path $env:WINDIR 'Temp'
if (Test-Path -LiteralPath $winTemp) { $dirs += [ordered]@{ caminho = $winTemp; escopo = 'windows' } }
$resultado = foreach ($d in $dirs) {
  $m = Get-ChildItem -LiteralPath $d.caminho -Recurse -Force -File -ErrorAction SilentlyContinue | Measure-Object -Property Length -Sum
  [ordered]@{ caminho = $d.caminho; escopo = $d.escopo; arquivos = [int]$m.Count; bytes = [double]$m.Sum }
}
$resultado | ConvertTo-Json -Depth 3 -Compress
"""

_PS_EVENTOS = r"""
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$log = Get-WinEvent -ListLog 'Microsoft-Windows-Diagnostics-Performance/Operational'
$boot = @()
if ($log -and $log.IsEnabled) {
  $boot = @(Get-WinEvent -LogName 'Microsoft-Windows-Diagnostics-Performance/Operational' -MaxEvents 300 | Where-Object Id -eq 100 | Select-Object -First 5 | ForEach-Object {
    $xml = [xml]$_.ToXml()
    $dados = @{}
    $xml.Event.EventData.Data | ForEach-Object { $dados[$_.Name] = $_.'#text' }
    [ordered]@{ tempo = "$($_.TimeCreated)"; boot_ms = [double]$dados['BootTime']; principal_ms = [double]$dados['MainPathBootTime']; pos_ms = [double]$dados['BootPostBootTime'] }
  })
}
$kernelPower = @(Get-WinEvent -FilterHashtable @{LogName='System'; Id=41; StartTime=(Get-Date).AddDays(-14)} -MaxEvents 5 | Select-Object @{n='t'; e={$_.TimeCreated.ToString('yyyy-MM-dd HH:mm:ss')}}, Id)
$discoErros = @(Get-WinEvent -FilterHashtable @{LogName='System'; Id=7,9,11,51,129,153; StartTime=(Get-Date).AddDays(-14)} -MaxEvents 30 | Where-Object { $_.ProviderName -match 'disk|stor|nvme|Ntfs|volmgr' } | Select-Object @{n='t'; e={$_.TimeCreated.ToString('yyyy-MM-dd HH:mm:ss')}}, Id, ProviderName, @{n='msg'; e={($_.Message -replace '\s+',' ').Substring(0, [Math]::Min(200, $_.Message.Length))}})
$servicoErros = @(Get-WinEvent -FilterHashtable @{LogName='System'; Id=7000,7009,7011,7023,7026,7031,7034,7043; StartTime=(Get-Date).AddDays(-14)} -MaxEvents 25 | Select-Object @{n='t'; e={$_.TimeCreated.ToString('yyyy-MM-dd HH:mm:ss')}}, Id, ProviderName, @{n='msg'; e={($_.Message -replace '\s+',' ').Substring(0, [Math]::Min(240, $_.Message.Length))}})
$criticos = @(Get-WinEvent -FilterHashtable @{LogName='System'; Level=1; StartTime=(Get-Date).AddDays(-7)} -MaxEvents 15 | Select-Object @{n='t'; e={$_.TimeCreated.ToString('yyyy-MM-dd HH:mm:ss')}}, Id, ProviderName, @{n='msg'; e={($_.Message -replace '\s+',' ').Substring(0, [Math]::Min(200, $_.Message.Length))}})
[ordered]@{
  boot_log_ativo = [bool]($log -and $log.IsEnabled)
  boot = $boot
  kernel_power_41 = $kernelPower
  disco_erros = $discoErros
  servico_erros = $servicoErros
  criticos = $criticos
} | ConvertTo-Json -Depth 5 -Compress
"""

_PS_ATUALIZACOES = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
try {
  $sessao = New-Object -ComObject Microsoft.Update.Session
  $sessao.ClientApplicationID = 'CarbonPulseRescue'
  $buscador = $sessao.CreateUpdateSearcher()
  $resultado = $buscador.Search("IsInstalled=0 and IsHidden=0")
  $itens = @()
  foreach ($u in $resultado.Updates) {
    $itens += [ordered]@{ titulo = "$($u.Title)"; kb = ($u.KBArticleIDs -join ','); tamanho_mb = [math]::Round($u.MaxDownloadSize / 1MB, 1) }
  }
  [ordered]@{ ok = $true; total = [int]$resultado.Updates.Count; itens = $itens } | ConvertTo-Json -Depth 4 -Compress
} catch {
  [ordered]@{ ok = $false; erro = "$($_.Exception.Message)" } | ConvertTo-Json -Depth 4 -Compress
}
"""

_PS_ESTADO_SERVICOS = r"""
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$resultado = foreach ($n in @(__NOMES__)) {
  $s = Get-CimInstance Win32_Service -Filter "Name='$n'"
  [ordered]@{ servico = $n; estado = "$($s.State)"; inicio = "$($s.StartMode)" }
}
$resultado | ConvertTo-Json -Depth 3 -Compress
"""

_PS_INICIAR_SERVICOS = r"""
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$resultado = foreach ($n in @(__NOMES__)) {
  $svc = Get-Service -Name $n
  $antes = if ($svc) { "$($svc.Status)" } else { 'ausente' }
  $ok = $false
  $msg = ''
  try {
    if ($svc -and $svc.Status -ne 'Running') { Start-Service -Name $n -ErrorAction Stop; $msg = 'iniciado'; $ok = $true }
    elseif ($svc) { $msg = 'já estava em execução'; $ok = $true }
    else { $msg = 'serviço não encontrado'; $ok = $false }
  } catch {
    $msg = "$($_.Exception.Message)"
    $ok = $false
  }
  $depois = if ($svc) { "$((Get-Service -Name $n).Status)" } else { 'ausente' }
  [ordered]@{ servico = $n; antes = $antes; depois = $depois; ok = $ok; msg = $msg }
}
$resultado | ConvertTo-Json -Depth 3 -Compress
"""

_PS_PARAR_SERVICOS = r"""
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$resultado = foreach ($n in @(__NOMES__)) {
  $ok = $false
  $msg = ''
  try { Stop-Service -Name $n -ErrorAction Stop; $ok = $true; $msg = 'parado' }
  catch { $msg = "$($_.Exception.Message)" }
  [ordered]@{ servico = $n; ok = $ok; msg = $msg }
}
$resultado | ConvertTo-Json -Depth 3 -Compress
"""


def _coletar_temp(ctx: _Ctx) -> list[dict]:
    if "temp" not in ctx.dados:
        dados = _ps_json(_PS_PRE + _PS_TEMP, timeout=150)
        ctx.dados["temp"] = [_registro for _registro in _as_list(dados) if isinstance(_registro, dict)]
    return ctx.dados["temp"]


def _coletar_eventos(ctx: _Ctx) -> list[Problem]:
    if ctx.nivel != "completo":
        return []
    ctx.sub("Lendo log de eventos do sistema", 0.2)
    dados = _ps_json(_PS_EVENTOS, timeout=180)
    if not dados:
        ctx.indisponivel("eventos", "Eventos do sistema", "Não foi possível ler o log de eventos do Windows")
        ctx.dados["eventos"] = {}
        return []
    ctx.dados["eventos"] = dados
    ctx.metricas["eventos"] = {
        "boot_log_ativo": bool(dados.get("boot_log_ativo")),
        "erros_disco_14d": len(_as_list(dados.get("disco_erros"))),
        "erros_servico_14d": len(_as_list(dados.get("servico_erros"))),
        "criticos_7d": len(_as_list(dados.get("criticos"))),
    }
    return []


# ---------------------------------------------------------------------------
# Verificações - cada uma devolve uma lista de Problem
# ---------------------------------------------------------------------------


def _check_coleta(ctx: _Ctx) -> list[Problem]:
    ctx.sub("Consultando WMI (memória, CPU, discos, serviços...)", 0.1)
    dados = ctx.basico()
    if not dados:
        ctx.indisponivel("wmi", "Consulta WMI", "O PowerShell/WMI não respondeu nesta execução")
        return []
    osd = dados.get("os") or {}
    maquina = dados.get("maquina") or {}
    ctx.metricas["sistema"] = {
        "descricao": f"{osd.get('caption') or 'Windows'} {osd.get('version') or ''} (build {osd.get('build') or '?'})".strip(),
        "fabricante": maquina.get("fabricante") or "Não disponível",
        "modelo": maquina.get("modelo") or "Não disponível",
        "admin": ctx.admin,
        "ultimo_boot": osd.get("ultimo_boot") or "Não disponível",
    }
    return []


def _check_ram(ctx: _Ctx) -> list[Problem]:
    osd = (ctx.basico().get("os") or {})
    total_kb = _num(osd.get("total_kb"))
    livre_kb = _num(osd.get("free_kb"))
    if total_kb <= 0:
        ctx.indisponivel("ram", "Memória RAM", "A memória física não foi informada pelo WMI")
        return []
    total_gb = total_kb / 1024 / 1024
    livre_gb = livre_kb / 1024 / 1024
    usado_pct = max(0.0, min(100.0, (1 - livre_kb / total_kb) * 100)) if total_kb else 0.0
    top = _as_list(ctx.basico().get("processos_ram"))
    ctx.metricas["ram"] = {"total_gb": round(total_gb, 1), "livre_gb": round(livre_gb, 1), "usada_pct": round(usado_pct, 1)}
    if usado_pct < 80:
        return []
    gravidade = 5 if usado_pct >= 95 else 4 if usado_pct >= 90 else 3 if usado_pct >= 85 else 2
    evidencias = [f"RAM em uso: {usado_pct:.1f}% ({total_gb - livre_gb:.1f} GB de {total_gb:.1f} GB)"]
    for proc in top[:3]:
        evidencias.append(f"Maior consumo: {proc.get('Name')} (PID {proc.get('Id')}) - {proc.get('ram_mb')} MB")
    return [Problem(
        id="ram_alta", titulo="Consumo alto de memória RAM",
        causa_provavel="Muitos programas abertos ou um processo consumindo memória acima do normal.",
        gravidade=gravidade, evidencias=evidencias,
        solucao="Feche programas que não está usando e reinicie os mais pesados. Se persistir, verifique processos suspeitos.",
        beneficio="Mais memória livre, menos travamentos e melhor desempenho.", risco="baixo",
        reversivel=True, acao="info", categoria="desempenho",
    )]


def _check_cpu(ctx: _Ctx) -> list[Problem]:
    cpu = ctx.basico().get("cpu") or {}
    amostras = sorted(_num(x) for x in _as_list(cpu.get("carga")))
    if amostras:
        carga = amostras[len(amostras) // 2]
    else:
        carga = _num(cpu.get("carga"))
    ctx.metricas["cpu"] = {
        "nome": cpu.get("nome") or "Não disponível",
        "carga_pct": round(carga, 1),
        "nucleos": int(_num(cpu.get("nucleos"))),
        "logicos": int(_num(cpu.get("logicos"))),
        "clock_atual_mhz": int(_num(cpu.get("clock_atual"))),
        "clock_max_mhz": int(_num(cpu.get("clock_max"))),
    }
    if carga < 60:
        return []
    gravidade = 5 if carga >= 95 else 4 if carga >= 85 else 3 if carga >= 75 else 2
    return [Problem(
        id="cpu_alta", titulo="Uso elevado de CPU",
        causa_provavel="Processos em segundo plano trabalhando intensamente (antivírus, indexação, atualizações ou programa travado).",
        gravidade=gravidade,
        evidencias=[f"Carga média da CPU: {carga:.0f}% (3 amostras)", f"Processador: {cpu.get('nome') or 'Não disponível'}"],
        solucao="Veja a lista de processos pesados e encerre o que estiver consumindo CPU sem necessidade.",
        beneficio="Mais desempenho, menos aquecimento e menor consumo de energia.", risco="baixo",
        reversivel=True, acao="info", categoria="desempenho",
    )]


def _check_processos(ctx: _Ctx) -> list[Problem]:
    basic = ctx.basico()
    logicos = max(1, int(_num((basic.get("cpu") or {}).get("logicos"), 1)))
    ram_total_gb = _num((basic.get("os") or {}).get("total_kb")) / 1024 / 1024
    limite_ram_mb = max(1024.0, ram_total_gb * 1024 * 0.2)
    pesados_cpu: list[tuple[str, float, int]] = []
    todos_cpu: list[tuple[str, float, int]] = []
    for proc in _as_list(basic.get("processos_cpu")):
        bruto = _num(proc.get("PercentProcessorTime"))
        todos_cpu.append((str(proc.get("Name") or "?"), bruto / logicos, int(_num(proc.get("IDProcess")))))
    todos_cpu.sort(key=lambda item: -item[1])
    pesados_cpu = [item for item in todos_cpu if item[1] >= 25]
    pesados_ram = [
        p for p in _as_list(basic.get("processos_ram"))
        if _num(p.get("ram_mb")) >= limite_ram_mb
    ]
    ctx.metricas["processos"] = {
        "top_ram": [
            {"nome": p.get("Name"), "pid": p.get("Id"), "ram_mb": p.get("ram_mb")}
            for p in _as_list(basic.get("processos_ram"))[:5]
        ],
        "top_cpu_pct_total": [
            {"nome": nome, "pid": pid, "pct_total": round(pct, 1)}
            for nome, pct, pid in todos_cpu[:5]
        ],
    }
    if not pesados_cpu and not pesados_ram:
        return []
    evidencias = []
    for nome, pct, pid in pesados_cpu[:5]:
        marca = " - processo crítico do Windows (não encerre)" if nome.split("#")[0].lower() in PROCESSOS_CRITICOS else ""
        evidencias.append(f"CPU: {nome} (PID {pid}) usa ~{pct:.0f}% do total do processador{marca}")
    for proc in pesados_ram[:5]:
        nome = str(proc.get("Name") or "?")
        marca = " - processo crítico do Windows (não encerre)" if nome.split("#")[0].lower() in PROCESSOS_CRITICOS else ""
        evidencias.append(f"RAM: {nome} (PID {proc.get('Id')}) usa {proc.get('ram_mb')} MB{marca}")
    mais_pesado = max([p[1] for p in pesados_cpu] + [_num(p.get("ram_mb")) / max(1, ram_total_gb * 1024) * 100 for p in pesados_ram] or [0])
    return [Problem(
        id="processos_pesados", titulo="Processos consumindo muitos recursos",
        causa_provavel="Programas abertos ou tarefas em segundo plano consumindo CPU/memória de forma elevada.",
        gravidade=3 if mais_pesado >= 50 else 2, evidencias=evidencias,
        solucao="Avalie os processos listados no Gerenciador de Tarefas e encerre apenas o que não for essencial ao Windows.",
        beneficio="Libera CPU e RAM para o que você está usando.", risco="medio",
        reversivel=True, acao="info", categoria="desempenho",
    )]


def _check_disco_saude(ctx: _Ctx) -> list[Problem]:
    basic = ctx.basico()
    fisicos = _as_list(basic.get("discos_fisicos"))
    discos = _as_list(basic.get("discos"))
    smart = _as_list(basic.get("smart"))
    evidencias: list[str] = []
    gravidade = 0
    for disco in fisicos:
        nome = disco.get("FriendlyName") or "Disco"
        saude = str(disco.get("HealthStatus") or "")
        operacao = [str(x) for x in _as_list(disco.get("OperationalStatus"))]
        if saude and saude.lower() not in ("healthy", "saudável", "saudavel"):
            evidencias.append(f"{nome}: HealthStatus = {saude}")
            gravidade = max(gravidade, 4)
        for item in operacao:
            if item and item.lower() != "ok":
                evidencias.append(f"{nome}: OperationalStatus = {item}")
                gravidade = max(gravidade, 4)
    for disco in discos:
        status = str(disco.get("Status") or "")
        if status and status.upper() != "OK":
            evidencias.append(f"{disco.get('Model') or 'Disco'}: status do WMI = {status}")
            gravidade = max(gravidade, 4)
    for item in smart:
        if item.get("PredictFailure") is True:
            evidencias.append(f"SMART prevê falha no disco ({str(item.get('InstanceName') or '')[:80]})")
            gravidade = 5
    eventos = ctx.dados.get("eventos") or {}
    for erro in _as_list(eventos.get("disco_erros"))[:4]:
        evidencias.append(f"Evento {erro.get('Id')} ({erro.get('ProviderName')}) em {erro.get('t')}: {_resumir(erro.get('msg'), 150)}")
        gravidade = max(gravidade, 4)
    ctx.metricas["discos"] = [
        {
            "nome": d.get("FriendlyName") or d.get("Model"),
            "tipo": d.get("MediaType") or "Não disponível",
            "saude": d.get("HealthStatus") or "Não disponível",
            "tamanho_gb": round(_num(d.get("Size")) / 1024 ** 3, 1),
        }
        for d in (fisicos or discos)
    ]
    if not evidencias:
        return []
    return [Problem(
        id="disco_saude", titulo="Disco com sinais de problema",
        causa_provavel="O disco (HDD/SSD) relatou saúde degradada, erro SMART ou erros de leitura/gravação.",
        gravidade=max(2, gravidade), evidencias=evidencias,
        solucao="Faça backup dos seus arquivos agora e providencie a substituição do disco. Rode o CHKDSK em modo somente leitura para detalhes.",
        beneficio="Evita perda de dados e travamentos.", risco="alto",
        reversivel=False, acao="info", categoria="hardware",
    )]


def _check_disco_desempenho(ctx: _Ctx) -> list[Problem]:
    perf = ctx.basico().get("desempenho_disco") or {}
    ocioso = _num(perf.get("PercentIdleTime"), 100)
    latencia = _num(perf.get("AvgDiskSecPerTransfer"))
    fila = _num(perf.get("CurrentDiskQueueLength"))
    ctx.metricas["desempenho_disco"] = {
        "ocioso_pct": ocioso, "latencia_ms": round(latencia * 1000, 2), "fila": fila,
        "leituras_s": _num(perf.get("DiskReadsPerSec")), "escritas_s": _num(perf.get("DiskWritesPerSec")),
    }
    lento = latencia >= 0.05 or (ocioso <= 60 and fila >= 3)
    if not lento:
        return []
    gravidade = 4 if latencia >= 0.25 else 3 if latencia >= 0.1 else 2
    return [Problem(
        id="disco_lento", titulo="Disco lento",
        causa_provavel="Disco sobrecarregado, com fila de espera alta ou degradado.",
        gravidade=gravidade,
        evidencias=[
            f"Latência média de transferência: {latencia * 1000:.0f} ms",
            f"Tempo ocioso do disco: {ocioso:.0f}%",
            f"Fila atual do disco: {fila:.1f}",
        ],
        solucao="Feche programas que escrevem muito em disco, verifique a saúde do disco e considere fazer manutenção (TRIM/desfragmentação conforme o tipo).",
        beneficio="Sistema mais responsivo e abertura de programas mais rápida.", risco="baixo",
        reversivel=True, acao="info", categoria="desempenho",
    )]


def _volumes_locais() -> list[dict]:
    """Volumes locais (fixos/removíveis) com tamanho real via GetDiskFreeSpaceEx."""
    volumes: list[dict] = []
    if not IS_WINDOWS:
        return volumes
    tipos = {2: "removível", 3: "fixo"}
    for letra in "CDEFGHIJKLMNOPQRSTUVWXYZ":
        raiz = f"{letra}:\\"
        try:
            tipo = int(ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(raiz)))
        except Exception:
            tipo = 0
        if tipo not in tipos:
            continue
        try:
            uso = shutil.disk_usage(raiz)
        except OSError:
            continue
        if uso.total <= 0:
            continue
        volumes.append({"letra": f"{letra}:", "tipo": tipos[tipo], "total": uso.total,
                        "livre": uso.free, "usado": uso.used})
    return volumes


def _check_espaco(ctx: _Ctx) -> list[Problem]:
    volumes = _volumes_locais()
    if not volumes:
        ctx.indisponivel("espaco", "Espaço em disco", "Nenhum volume local foi encontrado")
        return []
    ctx.metricas["volumes"] = [
        {
            "letra": v["letra"], "tipo": v["tipo"],
            "total_gb": round(v["total"] / 1024 ** 3, 1),
            "livre_gb": round(v["livre"] / 1024 ** 3, 1),
            "livre_pct": round(v["livre"] / v["total"] * 100, 1),
        }
        for v in volumes
    ]
    problemas: list[Problem] = []
    for v in volumes:
        livre_pct = v["livre"] / v["total"] * 100
        livre_gb = v["livre"] / 1024 ** 3
        if livre_pct < 5 or livre_gb < 2:
            gravidade = 5
        elif livre_pct < 10 or livre_gb < 10:
            gravidade = 4
        elif livre_pct < 15 or livre_gb < 20:
            gravidade = 3
        elif livre_pct < 20:
            gravidade = 2
        else:
            continue
        problemas.append(Problem(
            id="pouco_espaco", titulo="Pouco espaço em disco",
            causa_provavel="Acúmulo de arquivos, atualizações, temporários e programas instalados.",
            gravidade=gravidade,
            evidencias=[f"{v['letra']} ({v['tipo']}): {_gb(v['livre'])} livres de {_gb(v['total'])} ({livre_pct:.1f}%)"],
            solucao="Use a Limpeza de arquivos temporários deste resgate e remova programas/arquivos grandes que não usa.",
            beneficio="Evita falhas do Windows, atualizações travadas e lentidão.", risco="baixo",
            reversivel=True, acao="limpar_temp", categoria="armazenamento",
        ))
    return problemas


def _categoria_dispositivo(classe: Any, nome: Any) -> str:
    classe_l = str(classe or "").lower()
    nome_l = str(nome or "").lower()
    if "bluetooth" in classe_l or "bluetooth" in nome_l:
        return "bluetooth"
    if classe_l in ("net", "network") or any(
        chave in nome_l for chave in ("wi-fi", "wifi", "wireless", "wlan", "ethernet")
    ):
        return "wifi"
    if classe_l in ("media", "audioendpoint", "audioprocessingobject") or any(
        chave in nome_l for chave in ("áudio", "audio", "som", "sound", "realtek")
    ):
        return "audio"
    return "outros"


_TITULOS_DISPOSITIVO = {
    "wifi": ("dispositivo_wifi", "Adaptador Wi-Fi com problema", "networking"),
    "bluetooth": ("dispositivo_bluetooth", "Bluetooth com problema", "networking"),
    "audio": ("dispositivo_audio", "Dispositivo de áudio com problema", "hardware"),
    "outros": ("dispositivos_outros", "Outros dispositivos com problema", "hardware"),
}


def _check_dispositivos(ctx: _Ctx) -> list[Problem]:
    basic = ctx.basico()
    pnp = _as_list(basic.get("pnp_erros"))
    grupos: dict[str, list[tuple[dict, int]]] = {"wifi": [], "bluetooth": [], "audio": [], "outros": []}
    desativados_ignorados = 0
    for dispositivo in pnp:
        codigo = int(_num(dispositivo.get("ConfigManagerErrorCode")))
        categoria = _categoria_dispositivo(dispositivo.get("PNPClass"), dispositivo.get("Name"))
        if codigo == 22 and categoria == "outros":
            desativados_ignorados += 1
            continue
        grupos[categoria].append((dispositivo, codigo))
    ctx.metricas["dispositivos_erro"] = {
        "total": len(pnp),
        "desativados_ignorados": desativados_ignorados,
        **{chave: len(valor) for chave, valor in grupos.items()},
    }
    problemas: list[Problem] = []
    for categoria, itens in grupos.items():
        if not itens:
            continue
        id_, titulo, categoria_problema = _TITULOS_DISPOSITIVO[categoria]
        evidencias = []
        gravidade = 1
        for dispositivo, codigo in itens[:10]:
            nome = dispositivo.get("Name") or "(dispositivo desconhecido)"
            descricao = CODIGOS_DISPOSITIVO.get(codigo, "Código de erro do driver")
            classe = dispositivo.get("PNPClass") or "sem classe"
            evidencias.append(f"{nome} - código {codigo} ({descricao}), classe {classe}")
            gravidade = max(gravidade, 3 if codigo in (10, 18, 28, 31, 37, 39, 43) else 2)
        if categoria in ("wifi", "bluetooth", "audio"):
            gravidade = max(gravidade, 3)
        problemas.append(Problem(
            id=id_, titulo=titulo,
            causa_provavel="Driver ausente, com erro ou dispositivo desativado/corrompido.",
            gravidade=gravidade, evidencias=evidencias,
            solucao="Abra o Gerenciador de Dispositivos (ou a Central de Drivers), atualize/reinstale o driver ou reative o dispositivo.",
            beneficio="Recupera o funcionamento do dispositivo e evita falhas do sistema.", risco="medio",
            reversivel=True, acao="info", categoria=categoria_problema,
        ))
    return problemas


def _check_servicos(ctx: _Ctx) -> list[Problem]:
    basic = ctx.basico()
    parados = _as_list(basic.get("servicos_parados"))
    evidencias: list[str] = []
    gravidade = 0
    for servico in parados:
        nome = str(servico.get("Name") or "")
        chave = nome.lower()
        exibicao = servico.get("DisplayName") or nome
        if chave in SERVICOS_ESSENCIAIS:
            g, nota = 4, "essencial"
        elif chave in SERVICOS_ATUALIZADORES:
            g, nota = 1, "atualizador - pode iniciar sob demanda"
        elif chave in ("sppsvc",):
            g, nota = 2, "ativação - pode parar quando ocioso"
        else:
            g, nota = 2, "automático"
        evidencias.append(f"{nome} ({exibicao}): parado, início automático ({nota})")
        gravidade = max(gravidade, g)
    eventos = ctx.dados.get("eventos") or {}
    for erro in _as_list(eventos.get("servico_erros"))[:4]:
        evidencias.append(f"Evento {erro.get('Id')} em {erro.get('t')}: {_resumir(erro.get('msg'), 170)}")
        gravidade = max(gravidade, 3)
    if not evidencias:
        return []
    return [Problem(
        id="servicos_com_falha", titulo="Serviços do Windows com falha",
        causa_provavel="Serviços automáticos parados ou que falharam ao iniciar (drivers/dependências ausentes).",
        gravidade=max(1, gravidade), evidencias=evidencias,
        solucao="Na Recuperação inteligente, inicie os serviços seguros; para os demais, verifique dependências no Gerenciador de Serviços.",
        beneficio="Restaura recursos do sistema (políticas, áudio, atualização, rede...).", risco="medio",
        reversivel=True, acao="iniciar_servicos_auto", categoria="sistema",
    )]


def _alvo_startup(comando: Any) -> Path | None:
    """Tenta extrair o caminho do executável de uma entrada de inicialização."""
    texto = str(comando or "").strip()
    if not texto:
        return None
    texto = os.path.expandvars(texto)
    if "%" in texto:
        return None  # variável desconhecida: não dá para afirmar que está quebrado
    achado = re.match(r'^"([^"]+)"', texto) or re.match(
        r"^(\S+\.(?:exe|lnk|bat|cmd|com|scr))", texto, re.IGNORECASE
    )
    if not achado:
        return None
    caminho = achado.group(1).strip()
    if not os.path.isabs(caminho):
        return None
    return Path(caminho)


def _check_startup(ctx: _Ctx) -> list[Problem]:
    entradas = _as_list(ctx.basico().get("startup"))
    total = len(entradas)
    quebradas = []
    for entrada in entradas:
        alvo = _alvo_startup(entrada.get("Command"))
        if alvo is not None and not alvo.exists():
            quebradas.append(f"{entrada.get('Name')}: arquivo não encontrado ({alvo})")
    ctx.metricas["startup"] = {"total": total, "quebradas": len(quebradas),
                               "itens": [str(e.get("Name") or "?") for e in entradas]}
    if total < 8 and not quebradas:
        return []
    gravidade = 4 if total >= 20 else 3 if total >= 12 else 2
    if quebradas:
        gravidade = max(gravidade, 2)
    evidencias = [f"{total} programas iniciam junto com o Windows"]
    for entrada in entradas[:10]:
        evidencias.append(f"{entrada.get('Name')} ({entrada.get('Location')})")
    evidencias.extend(quebradas[:5])
    return [Problem(
        id="startup_carregado", titulo="Inicialização do Windows carregada",
        causa_provavel="Muitos programas registrados para abrir junto com o Windows.",
        gravidade=gravidade, evidencias=evidencias,
        solucao="Revise a aba de inicialização e desative o que não precisa abrir sozinho (a página de Inicialização do Carbon Pulse ajuda).",
        beneficio="Boot mais rápido e menos consumo em segundo plano.", risco="baixo",
        reversivel=True, acao="info", categoria="desempenho",
    )]


def _check_temporarios(ctx: _Ctx) -> list[Problem]:
    ctx.sub("Medindo arquivos temporários", 0.3)
    registros = _coletar_temp(ctx)
    if not registros:
        ctx.indisponivel("temporarios", "Arquivos temporários", "Não foi possível medir as pastas temporárias")
        return []
    total_bytes = sum(_num(r.get("bytes")) for r in registros)
    total_arquivos = sum(int(_num(r.get("arquivos"))) for r in registros)
    ctx.metricas["temporarios"] = {
        "total_mb": round(total_bytes / 1024 ** 2, 1),
        "arquivos": total_arquivos,
        "pastas": [
            {"caminho": r.get("caminho"), "mb": round(_num(r.get("bytes")) / 1024 ** 2, 1),
             "arquivos": int(_num(r.get("arquivos")))}
            for r in registros
        ],
    }
    if total_bytes < 300 * 1024 ** 2:
        return []
    gravidade = 4 if total_bytes >= 10 * 1024 ** 3 else 3 if total_bytes >= 5 * 1024 ** 3 else 2 if total_bytes >= 1024 ** 3 else 1
    evidencias = [f"{_gb(total_bytes)} em {total_arquivos} arquivos temporários"]
    for r in registros:
        evidencias.append(f"{r.get('caminho')}: {_mb(_num(r.get('bytes')))} ({int(_num(r.get('arquivos')))} arquivos)")
    windows_temp = next((_num(r.get("bytes")) for r in registros if r.get("escopo") == "windows"), 0)
    usuario_temp = next((_num(r.get("bytes")) for r in registros if r.get("escopo") == "usuario"), 0)
    acao = "limpar_temp_windows" if (ctx.admin and windows_temp > usuario_temp) else "limpar_temp"
    return [Problem(
        id="temporarios_acumulados", titulo="Arquivos temporários acumulados",
        causa_provavel="Programas e atualizações deixaram arquivos temporários antigos no disco.",
        gravidade=gravidade, evidencias=evidencias,
        solucao="Execute a limpeza de temporários (somente arquivos com mais de 24 h e fora de uso).",
        beneficio="Libera espaço e pode reduzir lentidão.", risco="baixo",
        reversivel=False, acao=acao, categoria="armazenamento",
    )]


def _check_energia(ctx: _Ctx) -> list[Problem]:
    basic = ctx.basico()
    problemas: list[Problem] = []
    baterias = _as_list(basic.get("bateria"))
    evidencias: list[str] = []
    gravidade = 0
    for bateria in baterias[:2]:
        carga = _num(bateria.get("EstimatedChargeRemaining"))
        status = int(_num(bateria.get("BatteryStatus")))
        nome = bateria.get("Name") or "Bateria"
        # 1 descarregando, 2 na tomada, 3 cheia, 4 baixa, 5 crítica, 6..9 carregando
        if status in (5, 9):
            evidencias.append(f"{nome}: carga crítica ({carga:.0f}%)")
            gravidade = max(gravidade, 4)
        elif status in (4, 8):
            evidencias.append(f"{nome}: carga baixa ({carga:.0f}%)")
            gravidade = max(gravidade, 3)
        elif status == 1 and carga <= 20:
            evidencias.append(f"{nome}: descarregando com carga baixa ({carga:.0f}%)")
            gravidade = max(gravidade, 2)
        ctx.metricas["energia"] = {"bateria": nome, "carga_pct": carga, "status": status}
    bruto = str(basic.get("plano_energia") or "")
    guid = (re.search(r"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})", bruto) or [None, ""])[1]
    nome_plano = GUIAS_PLANO_ENERGIA.get((guid or "").lower())
    if not nome_plano:
        achado = re.search(r"\(([^)]+)\)\s*$", bruto.strip())
        nome_plano = achado.group(1) if achado else "Não disponível"
    ctx.metricas["energia"] = {**ctx.metricas.get("energia", {}), "plano": nome_plano, "plano_guid": guid or ""}
    cpu_info = ctx.metricas.get("cpu") or {}
    clock_atual = _num(cpu_info.get("clock_atual_mhz"))
    clock_max = _num(cpu_info.get("clock_max_mhz"))
    carga_cpu = _num(cpu_info.get("carga_pct"))
    if (guid or "").lower() == "a1841308-3541-4fab-bc81-f71556f20b4a" and clock_max and clock_atual < clock_max * 0.8 and carga_cpu >= 40:
        evidencias.append(f"Plano de energia 'Economia de energia' com clock em {clock_atual:.0f}/{clock_max:.0f} MHz e CPU em {carga_cpu:.0f}%")
        gravidade = max(gravidade, 2)
    eventos = ctx.dados.get("eventos") or {}
    for evento in _as_list(eventos.get("kernel_power_41"))[:3]:
        evidencias.append(f"Desligamento inesperado (Kernel-Power 41) em {evento.get('t')}")
        gravidade = max(gravidade, 3)
    if not evidencias:
        return []
    acao = "plano_energia_equilibrado" if "Economia de energia" in " ".join(evidencias) and gravidade <= 2 else "info"
    problemas.append(Problem(
        id="energia", titulo="Problema de energia",
        causa_provavel="Bateria fraca, plano de energia inadequado ou desligamentos inesperados.",
        gravidade=max(1, gravidade), evidencias=evidencias,
        solucao="Conecte o carregador, ajuste o plano de energia e verifique a fonte/cabo se houver desligamentos inesperados.",
        beneficio="Mais estabilidade e melhor desempenho fora da tomada.", risco="baixo",
        reversivel=True, acao=acao, categoria="energia",
    ))
    return problemas


def _check_windows_update(ctx: _Ctx) -> list[Problem]:
    basic = ctx.basico()
    problemas: list[Problem] = []
    wu = basic.get("wuauserv") or {}
    inicio = str(wu.get("StartMode") or "").lower()
    if inicio in ("disabled", "desativado"):
        patch = _as_list(basic.get("ultimo_patch"))
        evidencias = ["Serviço wuauserv: início = Desativado, estado = Parado",
                      "O Windows Update não consegue verificar nem instalar atualizações enquanto estiver desativado"]
        if patch and patch[0].get("HotFixID"):
            evidencias.append(f"Último patch instalado: {patch[0].get('HotFixID')} em {patch[0].get('InstalledOn')}")
        problemas.append(Problem(
            id="windows_update_desativado", titulo="Windows Update desativado",
            causa_provavel="O serviço Windows Update foi desativado (ferramenta de otimização, política ou ajuste manual).",
            gravidade=4, evidencias=evidencias,
            solucao="Restaure o serviço para início Manual e inicie-o (reparo disponível na Recuperação avançada).",
            beneficio="Volta a receber correções de segurança e drivers.", risco="medio",
            reversivel=False, acao="restaurar_windows_update", categoria="sistema",
        ))
    reboot = basic.get("reboot_pendente") or {}
    rotulos = {
        "cbs": "Component Based Servicing",
        "windows_update": "Windows Update",
        "renomeacao_arquivos": "Renomeação de arquivos pendente",
    }
    pendentes = [rotulo for chave, rotulo in rotulos.items() if reboot.get(chave)]
    if pendentes:
        problemas.append(Problem(
            id="atualizacoes_pendentes", titulo="Reinício pendente para atualizações",
            causa_provavel="Atualizações já baixadas/instaladas aguardam reinício para concluir.",
            gravidade=3,
            evidencias=[f"Reinício pendente: {', '.join(pendentes)}"],
            solucao="Salve seu trabalho e reinicie o computador para concluir as atualizações.",
            beneficio="Sistema atualizado e mais estável.", risco="baixo",
            reversivel=True, acao="info", categoria="sistema",
        ))
    return problemas


def _ping(host: str, timeout_ms: int = 1500) -> bool | None:
    try:
        proc = subprocess.run(
            ["ping", "-n", "1", "-w", str(timeout_ms), host],
            capture_output=True, timeout=timeout_ms / 1000 + 5, creationflags=CREATE_NO_WINDOW,
        )
        return proc.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return None


def _http_conectividade(timeout: int = 5) -> tuple[bool, str]:
    import urllib.request
    url = "http://www.msftconnecttest.com/connecttest.txt"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resposta:
            corpo = resposta.read(128).decode("ascii", "replace")
            if resposta.status == 200 and "Microsoft Connect Test" in corpo:
                return True, "teste da Microsoft respondeu OK"
            return False, f"resposta inesperada (HTTP {resposta.status})"
    except Exception as exc:  # noqa: BLE001 - qualquer falha vira evidência
        return False, f"falhou: {type(exc).__name__}: {_resumir(exc, 90)}"


def _check_conectividade(ctx: _Ctx) -> list[Problem]:
    basic = ctx.basico()
    adaptadores = _as_list(basic.get("adaptadores_rede"))
    config = _as_list(basic.get("rede_config"))
    dns = _as_list(basic.get("dns"))
    ctx.metricas["rede"] = [
        {"nome": a.get("Name"), "status": a.get("Status"), "velocidade": a.get("LinkSpeed"),
         "descricao": a.get("InterfaceDescription")}
        for a in adaptadores
    ]
    ativos = [a for a in adaptadores if str(a.get("Status") or "").lower() in ("up", "conectado")]
    desativados = [a for a in adaptadores if str(a.get("Status") or "").lower() in ("disabled", "desativado", "not present")]
    if not adaptadores:
        ctx.indisponivel("conectividade", "Conectividade", "Nenhum adaptador de rede foi informado pelo WMI")
        return []
    evidencias: list[str] = []
    gravidade = 0
    if not ativos:
        evidencias.append("Nenhum adaptador de rede conectado")
        for a in adaptadores[:5]:
            evidencias.append(f"{a.get('Name')}: {a.get('Status')}")
        gravidade = 4
    gateway = ""
    for item in config:
        if item.get("gw"):
            gateway = str(item.get("gw"))
            break
    if not ativos:
        pass  # sem link não faz sentido testar camadas acima
    else:
        if gateway:
            respondeu = _ping(gateway)
            if respondeu is False:
                evidencias.append(f"Gateway {gateway} não respondeu ao ping")
        if not dns:
            evidencias.append("Resolução de nomes (DNS) falhou para www.msftconnecttest.com")
            gravidade = max(gravidade, 3)
        else:
            ok_http, detalhe = _http_conectividade()
            if not ok_http:
                evidencias.append(f"Teste de internet da Microsoft: {detalhe}")
                gravidade = max(gravidade, 2)
    if not evidencias:
        return []
    acao = "flush_dns" if any("DNS" in e for e in evidencias) else "info"
    return [Problem(
        id="conectividade", titulo="Problema de conectividade",
        causa_provavel="Adaptador desconectado/desativado, DNS ou internet indisponível.",
        gravidade=max(2, gravidade), evidencias=evidencias,
        solucao="Verifique cabo/Wi-Fi, reinicie o roteador e, se o DNS estiver falhando, limpe o cache de DNS.",
        beneficio="Internet e rede local estáveis.", risco="baixo",
        reversivel=True, acao=acao, categoria="rede",
    )]


def _temperaturas(basic: dict) -> list[float]:
    valores: list[float] = []
    for sensor in _as_list(basic.get("thermal")):
        bruto = _num(sensor.get("CurrentTemperature"))
        celsius = bruto / 10.0 - 273.15
        if 10 <= celsius <= 115:
            valores.append(celsius)
    for sensor in _as_list(basic.get("thermal_info")):
        bruto = _num(sensor.get("Temperature"))
        celsius = bruto / 10.0 - 273.15
        if 10 <= celsius <= 115:
            valores.append(celsius)
    return valores


def _check_temperatura(ctx: _Ctx) -> list[Problem]:
    basic = ctx.basico()
    temperaturas = _temperaturas(basic)
    cpu = ctx.metricas.get("cpu") or {}
    atual, maximo = _num(cpu.get("clock_atual_mhz")), _num(cpu.get("clock_max_mhz"))
    carga = _num(cpu.get("carga_pct"))
    problemas: list[Problem] = []
    if temperaturas:
        maxima = max(temperaturas)
        ctx.metricas["temperatura_c"] = round(maxima, 1)
        if maxima >= 85:
            problemas.append(Problem(
                id="temperatura_alta", titulo="Temperatura alta",
                causa_provavel="Ventilação obstruída, poeira, pasta térmica seca ou carga intensa.",
                gravidade=4 if maxima >= 95 else 3,
                evidencias=[f"Temperatura máxima lida: {maxima:.0f} °C"],
                solucao="Limpe as entradas de ar, mantenha o notebook em superfície rígida e evite carga pesada por muito tempo.",
                beneficio="Evita throttling e desgaste do hardware.", risco="baixo",
                reversivel=True, acao="info", categoria="hardware",
            ))
    else:
        ctx.indisponivel("temperatura", "Temperatura da CPU",
                         "Nenhum sensor de temperatura ACPI/ThermalZone acessível neste PC")
    if maximo > 0 and atual > 0 and atual < maximo * 0.6 and carga >= 50:
        problemas.append(Problem(
            id="throttling_cpu", titulo="Possível throttling da CPU",
            causa_provavel="A CPU está abaixo da frequência máxima mesmo com carga alta (energia ou temperatura).",
            gravidade=3,
            evidencias=[f"Clock atual: {atual:.0f} MHz de {maximo:.0f} MHz máx.", f"Carga da CPU: {carga:.0f}%"],
            solucao="Use o plano Equilibrado/Alto desempenho, conecte o carregador e verifique a ventilação.",
            beneficio="Recupera o desempenho máximo do processador.", risco="baixo",
            reversivel=True, acao="info", categoria="desempenho",
        ))
    return problemas


def _check_boot(ctx: _Ctx) -> list[Problem]:
    eventos = ctx.dados.get("eventos") or {}
    boots = _as_list(eventos.get("boot"))
    if not boots:
        if not eventos.get("boot_log_ativo"):
            ctx.indisponivel("boot", "Tempo de inicialização",
                             "O log de diagnóstico de desempenho de inicialização está desativado neste Windows")
        else:
            ctx.indisponivel("boot", "Tempo de inicialização", "Nenhum evento de medição de boot registrado")
        return []
    ultimo = boots[0]
    ms = _num(ultimo.get("boot_ms"))
    if ms <= 0:
        ctx.indisponivel("boot", "Tempo de inicialização", "Evento de boot sem duração válida")
        return []
    segundos = ms / 1000
    ctx.metricas["boot"] = {"ultimo_s": round(segundos, 1), "em": ultimo.get("tempo")}
    if segundos < 45:
        return []
    gravidade = 4 if segundos >= 120 else 3 if segundos >= 90 else 2
    evidencias = [f"Última inicialização medida: {segundos:.1f} s ({ultimo.get('tempo')})"]
    if _num(ultimo.get("principal_ms")):
        evidencias.append(f"Fase principal do boot: {_num(ultimo.get('principal_ms')) / 1000:.1f} s")
    if _num(ultimo.get("pos_ms")):
        evidencias.append(f"Depois do boot (serviços e programas): {_num(ultimo.get('pos_ms')) / 1000:.1f} s")
    return [Problem(
        id="boot_lento", titulo="Inicialização lenta",
        causa_provavel="Muitos serviços/programas de inicialização, disco lento ou drivers demorando para responder.",
        gravidade=gravidade, evidencias=evidencias,
        solucao="Reduza os programas de inicialização, mantenha o disco saudável e atualize drivers problemáticos.",
        beneficio="O computador fica pronto antes.", risco="baixo",
        reversivel=True, acao="info", categoria="desempenho",
    )]


def _check_falhas_recentes(ctx: _Ctx) -> list[Problem]:
    eventos = ctx.dados.get("eventos") or {}
    criticos = _as_list(eventos.get("criticos"))
    if not criticos:
        return []
    evidencias = []
    for evento in criticos[:5]:
        evidencias.append(f"Evento crítico {evento.get('Id')} ({evento.get('ProviderName')}) em {evento.get('t')}: {_resumir(evento.get('msg'), 160)}")
    return [Problem(
        id="falhas_recentes", titulo="Falhas críticas recentes no sistema",
        causa_provavel="Erros graves registrados no log do Windows nos últimos 7 dias.",
        gravidade=3, evidencias=evidencias,
        solucao="Verifique o Visualizador de Eventos e a integridade do Windows (DISM/SFC).",
        beneficio="Evita travamentos e perda de dados.", risco="baixo",
        reversivel=True, acao="info", categoria="sistema",
    )]


def _check_integridade(ctx: _Ctx) -> list[Problem]:
    if not ctx.admin:
        ctx.indisponivel("integridade", "Integridade do Windows (DISM)",
                         "A verificação DISM ScanHealth exige privilégios de administrador")
        return []
    ctx.sub("Executando DISM ScanHealth (somente leitura, pode demorar)", 0.05)
    ultima = {"fracao": 0.05}

    def ao_receber(linha: str) -> None:
        achado = re.search(r"(\d+(?:[.,]\d+)?)%", linha)
        if achado:
            fracao = min(0.85, 0.05 + _num(achado.group(1).replace(",", ".")) / 100 * 0.8)
            if fracao > ultima["fracao"] + 0.01:
                ultima["fracao"] = fracao
                ctx.sub(f"DISM ScanHealth: {achado.group(1)}%", fracao)

    codigo, expirou, texto = _run_stream(
        ["dism", "/Online", "/Cleanup-Image", "/ScanHealth", "/English"],
        timeout=1800, on_line=ao_receber, encoding=_oem_encoding(),
    )
    if expirou or codigo is None:
        ctx.indisponivel("integridade", "Integridade do Windows (DISM)",
                         "O DISM excedeu o tempo limite ou não pôde ser executado")
        return []
    baixo = texto.lower()
    linhas_relevantes = [
        _resumir(linha, 200)
        for linha in texto.splitlines()
        if re.search(r"corruption|repairable|operation completed|error|imagem|image version", linha, re.IGNORECASE)
        and "%" not in linha
    ][-5:]
    ctx.metricas["integridade_dism"] = {
        "codigo_saida": codigo,
        "reparavel": "repairable" in baixo,
        "sem_corrupcao": "no component store corruption detected" in baixo,
    }
    if "no component store corruption detected" in baixo:
        return []
    if "repairable" in baixo or "corruption" in baixo:
        return [Problem(
            id="integridade_windows", titulo="Integridade do Windows comprometida",
            causa_provavel="O repositório de componentes do Windows tem corrupção (pode causar falhas e atualizações com erro).",
            gravidade=4,
            evidencias=[f"DISM ScanHealth (código {codigo})"] + (linhas_relevantes or ["Corrupção detectada no repositório de componentes"]),
            solucao="Execute o reparo de integridade na Recuperação avançada (DISM /RestoreHealth e SFC /scannow) e reinicie.",
            beneficio="Sistema íntegro, atualizações e programas voltam a funcionar corretamente.", risco="medio",
            reversivel=False, acao="dism_restorehealth", categoria="sistema",
        )]
    ctx.indisponivel("integridade", "Integridade do Windows (DISM)",
                     f"O DISM não retornou um resultado reconhecível (código {codigo})")
    return []


def _check_atualizacoes_online(ctx: _Ctx) -> list[Problem]:
    basic = ctx.basico()
    wu = basic.get("wuauserv") or {}
    if str(wu.get("StartMode") or "").lower() in ("disabled", "desativado"):
        ctx.indisponivel("atualizacoes_online", "Atualizações pendentes (online)",
                         "O serviço Windows Update está desativado")
        return []
    ctx.sub("Consultando Windows Update online (pode demorar)", 0.2)
    dados = _ps_json(_PS_ATUALIZACOES, timeout=240)
    if not isinstance(dados, dict) or not dados.get("ok"):
        motivo = (dados or {}).get("erro") if isinstance(dados, dict) else "sem resposta"
        ctx.indisponivel("atualizacoes_online", "Atualizações pendentes (online)",
                         f"A consulta ao Windows Update falhou: {_resumir(motivo, 140)}")
        return []
    itens = _as_list(dados.get("itens"))
    total = int(_num(dados.get("total"), len(itens)))
    ctx.metricas["atualizacoes"] = {"pendentes": total, "itens": [i.get("titulo") for i in itens[:8]]}
    if total <= 0:
        return []
    evidencias = [f"{total} atualizações pendentes no Windows Update"]
    for item in itens[:5]:
        evidencias.append(f"{item.get('titulo')} ({item.get('tamanho_mb')} MB)")
    return [Problem(
        id="atualizacoes_pendentes", titulo="Atualizações pendentes",
        causa_provavel="Atualizações do Windows disponíveis e ainda não instaladas.",
        gravidade=3, evidencias=evidencias,
        solucao="Abra o Windows Update e instale as atualizações (de preferência fora do horário de uso).",
        beneficio="Segurança, correções de bugs e drivers.", risco="baixo",
        reversivel=False, acao="info", categoria="sistema",
    )]


# ---------------------------------------------------------------------------
# Orquestração da análise
# ---------------------------------------------------------------------------

_CHECKS_RAPIDO: list[tuple[str, str, Callable[[_Ctx], list[Problem]]]] = [
    ("coleta", "Coletando dados do sistema (WMI)", _check_coleta),
    ("ram", "Verificando memória RAM", _check_ram),
    ("cpu", "Verificando uso de CPU", _check_cpu),
    ("processos", "Verificando processos pesados", _check_processos),
    ("disco_saude", "Verificando saúde dos discos (SMART)", _check_disco_saude),
    ("disco_desempenho", "Medindo desempenho do disco", _check_disco_desempenho),
    ("espaco", "Verificando espaço em disco", _check_espaco),
    ("dispositivos", "Verificando dispositivos e drivers", _check_dispositivos),
    ("servicos", "Verificando serviços do Windows", _check_servicos),
    ("startup", "Verificando programas de inicialização", _check_startup),
    ("temporarios", "Medindo arquivos temporários", _check_temporarios),
    ("energia", "Verificando energia e bateria", _check_energia),
    ("windows_update", "Verificando Windows Update", _check_windows_update),
    ("conectividade", "Testando conectividade", _check_conectividade),
    ("temperatura", "Verificando temperatura e throttling", _check_temperatura),
]

_CHECKS_COMPLETO: list[tuple[str, str, Callable[[_Ctx], list[Problem]]]] = [
    ("falhas", "Analisando falhas recentes", _check_falhas_recentes),
    ("boot", "Medindo tempo de inicialização", _check_boot),
    ("integridade", "Verificando integridade do Windows (DISM)", _check_integridade),
    ("atualizacoes_online", "Consultando atualizações pendentes", _check_atualizacoes_online),
]


def _etapas(nivel: str) -> list[tuple[str, str, Callable[[_Ctx], list[Problem]]]]:
    etapas = list(_CHECKS_RAPIDO)
    if nivel == "completo":
        etapas = [_coletar_eventos_etapa()] + etapas + list(_CHECKS_COMPLETO)
    return etapas


def _coletar_eventos_etapa() -> tuple[str, str, Callable[[_Ctx], list[Problem]]]:
    return ("eventos", "Lendo eventos do sistema", _coletar_eventos)


def analyze(nivel: str = "rapido", progress: Callable[[dict], None] | None = None) -> dict:
    """Executa a análise do PC e devolve problemas, métricas e indisponíveis.

    ``progress`` (opcional) recebe dicionários reais::

        {"etapa": str, "concluidas": int, "total": int, "percentual": int}
    """
    nivel = (nivel or "rapido").strip().lower()
    if nivel not in NIVEIS:
        raise ValueError(f"Nível inválido: {nivel!r} (use um de {NIVEIS})")
    inicio = time.time()
    ctx = _Ctx(nivel=nivel, admin=is_admin())
    etapas = _etapas(nivel)
    total = len(etapas)

    def emitir(etapa: str, concluidas: int, fracao: float = 0.0) -> None:
        if not progress:
            return
        percentual = int(round(100.0 * (concluidas + max(0.0, min(1.0, fracao))) / max(1, total)))
        try:
            progress({"etapa": etapa, "concluidas": int(concluidas), "total": total,
                      "percentual": max(0, min(100, percentual))})
        except Exception:
            pass

    for indice, (etapa_id, nome, funcao) in enumerate(etapas):
        emitir(nome, indice)
        ctx.sub = lambda detalhe, fracao, _i=indice, _n=nome: emitir(detalhe or _n, _i, fracao)
        try:
            problemas = funcao(ctx) or []
        except Exception as exc:  # noqa: BLE001 - uma etapa não derruba a análise
            ctx.indisponivel(etapa_id, nome, f"Falha na verificação: {type(exc).__name__}: {exc}")
            problemas = []
        for problema in problemas:
            ctx.add(problema)
        emitir(nome, indice + 1)

    problemas_finais = sorted(ctx.problemas, key=lambda p: (-p.gravidade, p.titulo))
    por_gravidade = {str(g): 0 for g in range(1, 6)}
    for problema in problemas_finais:
        por_gravidade[str(problema.gravidade)] += 1
    resumo = {
        "total": len(problemas_finais),
        "por_gravidade": por_gravidade,
        "criticos": sum(1 for p in problemas_finais if p.gravidade >= 4),
        "reparos_sugeridos": sorted({p.acao for p in problemas_finais if p.acao in REPAIRS}),
    }
    sistema = ctx.metricas.get("sistema") or {}
    resultado = {
        "ok": True,
        "message": (
            f"Análise {NOMES_NIVEIS[nivel].lower()} concluída: "
            f"{len(problemas_finais)} problema(s) encontrado(s)"
        ),
        "nivel": nivel,
        "nivel_nome": NOMES_NIVEIS[nivel],
        "gerado_em": _agora(),
        "duracao_s": round(time.time() - inicio, 1),
        "admin": ctx.admin,
        "plataforma": sistema.get("descricao") or _plataforma_padrao(),
        "resumo": resumo,
        "problemas": [p.to_dict() for p in problemas_finais],
        "metricas": ctx.metricas,
        "nao_disponivel": ctx.nao_disponivel,
        "verificacoes": [{"id": etapa_id, "nome": nome} for etapa_id, nome, _fn in etapas],
        "reparos_disponiveis": list_repairs(),
    }
    with _ULTIMA_LOCK:
        _ULTIMA["analise"] = copy.deepcopy(resultado)
    return resultado


def _plataforma_padrao() -> str:
    import platform

    return f"{platform.system()} {platform.release()}"


def last_analysis() -> dict | None:
    """Última análise concluída (ou None)."""
    with _ULTIMA_LOCK:
        return copy.deepcopy(_ULTIMA["analise"])


_ULTIMA: dict[str, Any] = {"analise": None}
_ULTIMA_LOCK = threading.Lock()

# ---------------------------------------------------------------------------
# Jobs em segundo plano (progresso real para a interface)
# ---------------------------------------------------------------------------

_JOBS: dict[str, dict] = {}
_JOBS_LOCK = threading.Lock()
_JOBS_MAX = 20


def _job_update(job_id: str, **campos: Any) -> None:
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        if job:
            job.update(campos)


def start_analysis(nivel: str = "rapido") -> dict:
    """Inicia a análise em uma thread e devolve ``{"job_id": ...}``."""
    nivel = (nivel or "rapido").strip().lower()
    if nivel not in NIVEIS:
        raise ValueError(f"Nível inválido: {nivel!r} (use um de {NIVEIS})")
    job_id = uuid.uuid4().hex[:12]
    with _JOBS_LOCK:
        _JOBS[job_id] = {
            "job_id": job_id, "nivel": nivel, "estado": "na_fila", "progresso": 0,
            "etapa": "Aguardando início", "concluidas": 0, "total": 0,
            "iniciado_em": _agora(), "finalizado_em": None, "resultado": None, "erro": None,
        }
        antigos = list(_JOBS.keys())[:-_JOBS_MAX]
        for chave in antigos:
            _JOBS.pop(chave, None)

    def executar() -> None:
        _job_update(job_id, estado="rodando", etapa="Preparando análise")

        def progresso(evento: dict) -> None:
            _job_update(
                job_id,
                progresso=int(evento.get("percentual") or 0),
                etapa=str(evento.get("etapa") or ""),
                concluidas=int(evento.get("concluidas") or 0),
                total=int(evento.get("total") or 0),
            )

        try:
            resultado = analyze(nivel, progress=progresso)
            _job_update(job_id, estado="concluido", progresso=100, etapa="Análise concluída",
                        resultado=resultado, finalizado_em=_agora())
        except Exception as exc:  # noqa: BLE001 - reportado no job
            _job_update(job_id, estado="erro", etapa="Falha na análise",
                        erro=f"{type(exc).__name__}: {exc}", finalizado_em=_agora())

    threading.Thread(target=executar, name=f"rescue-{job_id}", daemon=True).start()
    return {"job_id": job_id, "nivel": nivel}


def analysis_status(job_id: str) -> dict | None:
    """Estado de um job de análise (None se não existir)."""
    with _JOBS_LOCK:
        job = _JOBS.get(str(job_id or ""))
        return copy.deepcopy(job) if job else None


# ---------------------------------------------------------------------------
# Reparos
# ---------------------------------------------------------------------------


@dataclass
class Repair:
    """Descritor de um reparo executável pelo resgate."""

    id: str
    nome: str
    descricao: str
    admin: bool
    risco: str
    reversivel: bool
    modo: str
    exige_autorizacao: bool
    tempo_estimado: str
    executar: Callable[[dict], dict]

    def descritor(self) -> dict:
        return {
            "id": self.id, "nome": self.nome, "descricao": self.descricao,
            "admin": self.admin, "risco": self.risco, "reversivel": self.reversivel,
            "modo": self.modo, "exige_autorizacao": self.exige_autorizacao,
            "tempo_estimado": self.tempo_estimado,
        }


def _core_db():
    """src/core/db.py (A1) se estiver disponível; senão None."""
    import importlib

    for modulo in ("core.db", "src.core.db"):
        try:
            return importlib.import_module(modulo)
        except Exception:
            continue
    return None


def _registrar_historico(acao: str, detalhe: str, undo: Any, status: str) -> None:
    db = _core_db()
    if db is not None and hasattr(db, "add_history"):
        try:
            db.add_history(acao, detalhe, json.dumps(undo, ensure_ascii=False) if undo else None, status)
            return
        except Exception:
            pass
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(DATA_DIR / "history.jsonl", "a", encoding="utf-8") as arquivo:
            arquivo.write(json.dumps(
                {"em": _agora(), "acao": acao, "detalhe": detalhe, "undo": undo, "status": status},
                ensure_ascii=False,
            ) + "\n")
    except OSError:
        pass


def _snapshot(reparo: str, dados: dict) -> str | None:
    """Grava o estado original antes de qualquer alteração; devolve o caminho."""
    try:
        pasta = DATA_DIR / "snapshots"
        pasta.mkdir(parents=True, exist_ok=True)
        nome = datetime.now().strftime("%Y%m%d-%H%M%S") + f"-{reparo}.json"
        caminho = pasta / nome
        caminho.write_text(
            json.dumps({"reparo": reparo, "criado_em": _agora(), "dados": dados},
                       ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return str(caminho)
    except OSError:
        return None


def _limpar_temporarios(escopos: list[Path], reparo: str) -> dict:
    """Apaga somente arquivos com mais de 24 h dentro das pastas temporárias."""
    agora = time.time()
    candidatos: list[dict] = []
    ignorados_recentes = 0
    falhas_leitura = 0
    for base in escopos:
        try:
            base = Path(base)
            if not base.is_dir():
                continue
            base_resolvida = base.resolve()
        except OSError:
            continue
        pilha = [base]
        while pilha:
            pasta = pilha.pop()
            try:
                entradas = list(os.scandir(pasta))
            except OSError:
                falhas_leitura += 1
                continue
            for entrada in entradas:
                try:
                    if entrada.is_dir(follow_symlinks=False):
                        atributos = getattr(entrada.stat(follow_symlinks=False), "st_file_attributes", 0)
                        if atributos & FILE_ATTRIBUTE_REPARSE_POINT:
                            continue  # nunca atravessa junction/symlink
                        pilha.append(Path(entrada.path))
                    elif entrada.is_file(follow_symlinks=False):
                        info = entrada.stat(follow_symlinks=False)
                        if agora - info.st_mtime < IDADE_MINIMA_TEMP:
                            ignorados_recentes += 1
                            continue
                        if len(candidatos) >= LIMITE_MANIFESTO_TEMP:
                            continue
                        candidatos.append({"caminho": entrada.path, "raiz": str(base_resolvida),
                                           "bytes": int(info.st_size), "mtime": int(info.st_mtime)})
                except OSError:
                    falhas_leitura += 1
    total_bytes = sum(c["bytes"] for c in candidatos)
    snapshot = _snapshot(reparo, {
        "escopos": [str(e) for e in escopos],
        "idade_minima_horas": IDADE_MINIMA_TEMP / 3600,
        "candidatos": len(candidatos),
        "bytes": total_bytes,
        "arquivos": candidatos,
    })
    removidos = 0
    bytes_removidos = 0
    falhas = 0
    for candidato in candidatos:
        try:
            caminho = Path(candidato["caminho"])
            try:
                caminho.resolve().relative_to(Path(candidato["raiz"]))
            except (OSError, ValueError):
                falhas += 1
                continue
            os.remove(caminho)
            removidos += 1
            bytes_removidos += candidato["bytes"]
        except OSError:
            falhas += 1
    return {
        "status": "executado",
        "mensagem": f"{removidos} arquivos temporários removidos ({_mb(bytes_removidos)})",
        "detalhes": {
            "removidos": removidos, "bytes_removidos": bytes_removidos, "falhas": falhas,
            "ignorados_recentes": ignorados_recentes, "falhas_leitura": falhas_leitura,
            "candidatos": len(candidatos),
        },
        "snapshot": snapshot,
        "desfazer": None,
    }


def _rep_limpar_temp(_payload: dict) -> dict:
    return _limpar_temporarios([Path(os.environ.get("TEMP") or os.path.expanduser("~"))], "limpar_temp")


def _rep_limpar_temp_windows(_payload: dict) -> dict:
    escopos = [Path(os.environ.get("TEMP") or os.path.expanduser("~"))]
    windir = os.environ.get("WINDIR")
    if windir:
        escopos.append(Path(windir) / "Temp")
    return _limpar_temporarios(escopos, "limpar_temp_windows")


def _rep_flush_dns(_payload: dict) -> dict:
    codigo, saida = _exec(["ipconfig", "/flushdns"], timeout=60)
    linhas = [linha for linha in saida.splitlines() if linha.strip()]
    mensagem = linhas[-1] if linhas else f"ipconfig terminou com código {codigo}"
    return {
        "status": "executado" if codigo == 0 else "erro",
        "mensagem": mensagem,
        "detalhes": {"codigo_saida": codigo, "saida": _resumir(saida, 300)},
        "snapshot": None,
        "desfazer": None,
    }


def _estados_servicos(nomes: list[str]) -> list[dict]:
    nomes = [n for n in nomes if _nome_servico_valido(n)]
    if not nomes:
        return []
    script = _PS_ESTADO_SERVICOS.replace("__NOMES__", ", ".join(_ps_quote(n) for n in nomes))
    dados = _ps_json(script, timeout=90)
    return [item for item in _as_list(dados) if isinstance(item, dict)]


def _rep_iniciar_servicos(_payload: dict) -> dict:
    basic = _ps_json(_PS_BASICO, timeout=150) or {}
    alvo = [
        str(s.get("Name"))
        for s in _as_list(basic.get("servicos_parados"))
        if s.get("Name") and str(s.get("Name")).lower() not in SERVICOS_PROTEGIDOS_REPARO
    ]
    alvo = sorted({n for n in alvo if _nome_servico_valido(n)})
    if not alvo:
        return {"status": "executado", "mensagem": "Nenhum serviço seguro para iniciar",
                "detalhes": {}, "snapshot": None, "desfazer": None}
    antes = _estados_servicos(alvo)
    snapshot = _snapshot("iniciar_servicos_auto", {"servicos_antes": antes})
    script = _PS_INICIAR_SERVICOS.replace("__NOMES__", ", ".join(_ps_quote(n) for n in alvo))
    dados = _ps_json(script, timeout=300)
    resultados = [item for item in _as_list(dados) if isinstance(item, dict)]
    iniciados = [r.get("servico") for r in resultados if r.get("ok") and r.get("depois") == "Running"]
    falhas = [r for r in resultados if not r.get("ok")]
    mensagem = f"{len(iniciados)} serviço(s) iniciado(s)"
    if falhas:
        mensagem += f"; {len(falhas)} falharam"
    return {
        "status": "executado" if iniciados else "erro",
        "mensagem": mensagem,
        "detalhes": {"resultados": resultados},
        "snapshot": snapshot,
        "desfazer": {"tipo": "parar_servicos", "servicos": iniciados} if iniciados else None,
    }


def _rep_restaurar_windows_update(_payload: dict) -> dict:
    antes = _estados_servicos(["wuauserv", "bits"])
    snapshot = _snapshot("restaurar_windows_update", {"servicos_antes": antes})
    codigo_config, saida_config = _exec(["sc.exe", "config", "wuauserv", "start=", "demand"], timeout=60)
    codigo_start, saida_start = _exec(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", "Start-Service -Name wuauserv -ErrorAction Stop"],
        timeout=90,
    )
    depois = _estados_servicos(["wuauserv", "bits"])
    ativo = any(d.get("servico") == "wuauserv" and d.get("estado") == "Running" for d in depois)
    return {
        "status": "executado" if codigo_config == 0 and ativo else "erro",
        "mensagem": (
            "Windows Update restaurado para início Manual e iniciado"
            if codigo_config == 0 and ativo
            else f"Falha ao restaurar: sc={codigo_config}, start={codigo_start}"
        ),
        "detalhes": {
            "antes": antes, "depois": depois,
            "saida_config": _resumir(saida_config, 300), "saida_start": _resumir(saida_start, 300),
        },
        "snapshot": snapshot,
        "desfazer": None,  # por segurança (regra 3) o Windows Update não é desativado de novo
    }


def _rep_plano_energia(_payload: dict) -> dict:
    codigo, atual = _exec(["powercfg", "/getactivescheme"], timeout=60)
    guid_atual = (re.search(r"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})", atual) or [None, ""])[1]
    snapshot = _snapshot("plano_energia_equilibrado", {"plano_atual": _resumir(atual, 200)})
    codigo2, saida = _exec(["powercfg", "/setactive", "381b4222-f694-41f0-9685-ff5bb260df2e"], timeout=60)
    return {
        "status": "executado" if codigo2 == 0 else "erro",
        "mensagem": "Plano de energia alterado para Equilibrado" if codigo2 == 0 else "Não foi possível alterar o plano de energia",
        "detalhes": {"codigo": codigo2, "saida": _resumir(saida, 200)},
        "snapshot": snapshot,
        "desfazer": {"tipo": "plano_energia", "guid": guid_atual} if guid_atual else None,
    }


def _rep_dism_restorehealth(_payload: dict) -> dict:
    codigo_ver, versao = _exec(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command",
         "(Get-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Component Based Servicing' -Name Version).Version"],
        timeout=60,
    )
    snapshot = _snapshot("dism_restorehealth", {"cbs_version": (versao or "").strip()})
    codigo, expirou, texto = _run_stream(
        ["dism", "/Online", "/Cleanup-Image", "/RestoreHealth", "/English"],
        timeout=2400, encoding=_oem_encoding(),
    )
    ok = codigo == 0 and not expirou and "operation completed successfully" in texto.lower()
    return {
        "status": "executado" if ok else "erro",
        "mensagem": (
            "DISM /RestoreHealth concluiu com sucesso"
            if ok else f"DISM terminou com código {codigo}" + (" (tempo esgotado)" if expirou else "")
        ),
        "detalhes": {"codigo_saida": codigo, "saida_final": _resumir("\n".join(texto.splitlines()[-8:]), 1200)},
        "snapshot": snapshot,
        "desfazer": None,
    }


def _rep_sfc_scannow(_payload: dict) -> dict:
    snapshot = _snapshot("sfc_scannow", {"observacao": "SFC não tem estado reversível; log oficial em C:\\Windows\\Logs\\CBS\\CBS.log"})
    codigo, saida = _exec(["sfc", "/scannow"], timeout=2400)
    ok = codigo == 0
    return {
        "status": "executado" if ok else "erro",
        "mensagem": "SFC /scannow concluído" if ok else f"SFC terminou com código {codigo}",
        "detalhes": {"codigo_saida": codigo, "saida_final": _resumir("\n".join(saida.splitlines()[-10:]), 1200)},
        "snapshot": snapshot,
        "desfazer": None,
    }


def _rep_reset_winsock(_payload: dict) -> dict:
    _codigo, catalogo = _exec(["netsh", "winsock", "show", "catalog"], timeout=120)
    snapshot = _snapshot("reset_winsock", {"catalogo_winsock": _resumir(catalogo, 20000)})
    codigo, saida = _exec(["netsh", "winsock", "reset"], timeout=120)
    return {
        "status": "executado" if codigo == 0 else "erro",
        "mensagem": ("Winsock redefinido - reinicie o computador" if codigo == 0
                     else f"Falha ao redefinir o Winsock (código {codigo})"),
        "detalhes": {"codigo_saida": codigo, "saida": _resumir(saida, 500), "requer_reinicio": True},
        "snapshot": snapshot,
        "desfazer": None,
    }


REPAIRS: dict[str, Repair] = {
    "limpar_temp": Repair(
        id="limpar_temp", nome="Limpar temporários do usuário",
        descricao="Apaga arquivos da pasta temporária do usuário com mais de 24 h e fora de uso. "
                  "Guarda um manifesto do que será removido antes de apagar.",
        admin=False, risco="baixo", reversivel=False, modo="inteligente",
        exige_autorizacao=False, tempo_estimado="menos de 1 min",
        executar=_rep_limpar_temp,
    ),
    "limpar_temp_windows": Repair(
        id="limpar_temp_windows", nome="Limpar temporários do Windows (admin)",
        descricao="Apaga temporários antigos do usuário e de C:\\Windows\\Temp. Requer administrador.",
        admin=True, risco="baixo", reversivel=False, modo="inteligente",
        exige_autorizacao=False, tempo_estimado="menos de 1 min",
        executar=_rep_limpar_temp_windows,
    ),
    "flush_dns": Repair(
        id="flush_dns", nome="Limpar cache de DNS",
        descricao="Descarta o cache de resolução de nomes; útil quando sites não abrem por DNS.",
        admin=True, risco="baixo", reversivel=True, modo="inteligente",
        exige_autorizacao=False, tempo_estimado="segundos",
        executar=_rep_flush_dns,
    ),
    "iniciar_servicos_auto": Repair(
        id="iniciar_servicos_auto", nome="Iniciar serviços automáticos parados",
        descricao="Inicia serviços com início automático que estão parados (exceto serviços de "
                  "segurança/atualização protegidos). Registra o estado anterior de cada um.",
        admin=True, risco="medio", reversivel=True, modo="avancado",
        exige_autorizacao=True, tempo_estimado="1-3 min",
        executar=_rep_iniciar_servicos,
    ),
    "restaurar_windows_update": Repair(
        id="restaurar_windows_update", nome="Restaurar Windows Update",
        descricao="Volta o serviço wuauserv para início Manual e o inicia (nunca desativa).",
        admin=True, risco="medio", reversivel=False, modo="avancado",
        exige_autorizacao=True, tempo_estimado="menos de 1 min",
        executar=_rep_restaurar_windows_update,
    ),
    "plano_energia_equilibrado": Repair(
        id="plano_energia_equilibrado", nome="Usar plano de energia Equilibrado",
        descricao="Troca o plano ativo para Equilibrado (guarda o plano anterior para desfazer).",
        admin=False, risco="baixo", reversivel=True, modo="inteligente",
        exige_autorizacao=False, tempo_estimado="segundos",
        executar=_rep_plano_energia,
    ),
    "dism_restorehealth": Repair(
        id="dism_restorehealth", nome="Reparar imagem do Windows (DISM)",
        descricao="Executa DISM /Online /Cleanup-Image /RestoreHealth. Pode levar 10-30 min.",
        admin=True, risco="medio", reversivel=False, modo="avancado",
        exige_autorizacao=True, tempo_estimado="10-30 min",
        executar=_rep_dism_restorehealth,
    ),
    "sfc_scannow": Repair(
        id="sfc_scannow", nome="Verificar arquivos do sistema (SFC)",
        descricao="Executa sfc /scannow e tenta reparar arquivos protegidos do Windows. Pode levar 10-30 min.",
        admin=True, risco="medio", reversivel=False, modo="avancado",
        exige_autorizacao=True, tempo_estimado="10-30 min",
        executar=_rep_sfc_scannow,
    ),
    "reset_winsock": Repair(
        id="reset_winsock", nome="Redefinir Winsock (rede)",
        descricao="Reinicia a pilha de rede do Windows. Pode remover configurações de VPN/proxy e exige reinício.",
        admin=True, risco="alto", reversivel=False, modo="avancado",
        exige_autorizacao=True, tempo_estimado="menos de 1 min + reinício",
        executar=_rep_reset_winsock,
    ),
}


def list_repairs(ids: list[str] | None = None) -> list[dict]:
    """Descritores públicos dos reparos (sem funções), opcionalmente filtrados."""
    if ids:
        return [REPAIRS[i].descritor() for i in ids if i in REPAIRS]
    return [REPAIRS[i].descritor() for i in REPAIRS]


def run_repairs(
    reparos: list[str],
    modo: str = "inteligente",
    autorizar: bool = False,
    progress: Callable[[dict], None] | None = None,
) -> dict:
    """Executa reparos escolhidos, com snapshot e registro no histórico.

    Nada perigoso roda sem ``autorizar=True``; no modo ``inteligente`` reparos
    avançados são ignorados.
    """
    modo = (modo or "inteligente").strip().lower()
    if modo not in MODOS_REPARO:
        return {"ok": False, "message": f"Modo inválido: {modo}", "resultados": []}
    if isinstance(reparos, str):
        reparos = [reparos]
    pedidos: list[str] = []
    for reparo_id in reparos or []:
        if reparo_id not in REPAIRS:
            return {"ok": False, "message": f"Reparo desconhecido: {reparo_id}", "resultados": []}
        if reparo_id not in pedidos:
            pedidos.append(reparo_id)
    if not pedidos:
        return {"ok": False, "message": "Nenhum reparo selecionado", "resultados": []}
    admin = is_admin()
    total = len(pedidos)
    resultados: list[dict] = []
    for indice, reparo_id in enumerate(pedidos):
        reparo = REPAIRS[reparo_id]
        if progress:
            try:
                progress({"etapa": reparo.nome, "concluidas": indice, "total": total,
                          "percentual": int(100 * indice / total)})
            except Exception:
                pass
        base = {"id": reparo.id, "nome": reparo.nome, "modo": reparo.modo,
                "admin": reparo.admin, "risco": reparo.risco, "reversivel": reparo.reversivel}
        if modo == "inteligente" and reparo.modo == "avancado":
            resultados.append({**base, "status": "ignorado", "detalhes": {}, "snapshot": None,
                               "desfazer": None,
                               "mensagem": "Reparo avançado: disponível apenas no modo avançado."})
            continue
        if reparo.exige_autorizacao and autorizar is not True:
            resultados.append({**base, "status": "recusado", "detalhes": {}, "snapshot": None,
                               "desfazer": None,
                               "mensagem": "Exige autorização explícita do usuário (nada foi alterado)."})
            continue
        if reparo.admin and not admin:
            resultados.append({**base, "status": "recusado", "detalhes": {}, "snapshot": None,
                               "desfazer": None,
                               "mensagem": "Requer privilégios de administrador (nada foi alterado)."})
            continue
        try:
            saida = reparo.executar({}) or {}
        except Exception as exc:  # noqa: BLE001 - reportado ao usuário
            saida = {"status": "erro", "mensagem": f"{type(exc).__name__}: {exc}", "detalhes": {}}
        status = str(saida.get("status") or "executado")
        resultado = {**base, "status": status,
                     "mensagem": str(saida.get("mensagem") or ""),
                     "detalhes": saida.get("detalhes") or {},
                     "snapshot": saida.get("snapshot"),
                     "desfazer": saida.get("desfazer")}
        resultados.append(resultado)
        _registrar_historico(f"rescue:{reparo_id}", resultado["mensagem"], resultado.get("desfazer"), status)
    if progress:
        try:
            progress({"etapa": "Reparos concluídos", "concluidas": total, "total": total, "percentual": 100})
        except Exception:
            pass
    executados = sum(1 for r in resultados if r["status"] == "executado")
    return {
        "ok": True,
        "message": f"{executados} de {len(resultados)} reparo(s) executado(s)",
        "modo": modo, "modo_nome": NOMES_MODOS_REPARO[modo],
        "admin": admin, "resultados": resultados,
    }


def undo(desfazer: dict) -> dict:
    """Desfaz um reparo quando houver uma ação inversa registrada."""
    if not isinstance(desfazer, dict) or not desfazer.get("tipo"):
        return {"ok": False, "message": "Este reparo não tem ação de desfazer."}
    tipo = desfazer.get("tipo")
    if tipo == "parar_servicos":
        servicos = [s for s in desfazer.get("servicos") or [] if _nome_servico_valido(s)]
        if not servicos:
            return {"ok": False, "message": "Nada para desfazer."}
        script = _PS_PARAR_SERVICOS.replace("__NOMES__", ", ".join(_ps_quote(s) for s in servicos))
        resultados = [r for r in _as_list(_ps_json(script, timeout=300)) if isinstance(r, dict)]
        ok = sum(1 for r in resultados if r.get("ok"))
        _registrar_historico("rescue:desfazer", f"parar {ok} serviço(s) iniciados", None, "executado")
        return {"ok": ok > 0, "message": f"{ok} serviço(s) parado(s) de volta.", "detalhes": {"resultados": resultados}}
    if tipo == "plano_energia":
        guid = str(desfazer.get("guid") or "")
        if not re.fullmatch(r"[0-9a-fA-F-]{36}", guid):
            return {"ok": False, "message": "Plano de energia inválido para desfazer."}
        codigo, saida = _exec(["powercfg", "/setactive", guid], timeout=60)
        _registrar_historico("rescue:desfazer", f"plano de energia {guid}", None, "executado" if codigo == 0 else "erro")
        return {"ok": codigo == 0,
                "message": "Plano de energia anterior restaurado." if codigo == 0 else f"Falha (código {codigo}).",
                "detalhes": {"saida": _resumir(saida, 200)}}
    return {"ok": False, "message": "Tipo de desfazer não suportado."}


# ---------------------------------------------------------------------------
# Rotas HTTP (integradas por src/server_http.py)
# ---------------------------------------------------------------------------


def _rota_analisar(payload: dict | None = None) -> dict:
    payload = payload or {}
    nivel = str(payload.get("nivel") or "rapido").lower()
    if nivel not in NIVEIS:
        return {"ok": False, "message": f"Nível inválido: {nivel}"}
    try:
        inicio = start_analysis(nivel)
    except ValueError as exc:
        return {"ok": False, "message": str(exc)}
    return {"ok": True, "message": "Análise iniciada", **inicio}


def _rota_progresso(payload: dict | None = None) -> dict:
    payload = payload or {}
    job_id = str(payload.get("job_id") or "")
    if not job_id:
        return {"ok": False, "message": "Informe job_id"}
    status = analysis_status(job_id)
    if not status:
        return {"ok": False, "message": "Job não encontrado"}
    return {"ok": True, **status}


def _rota_reparos(payload: dict | None = None) -> dict:
    payload = payload or {}
    ids = payload.get("ids")
    if isinstance(ids, str):
        ids = [ids]
    return {"ok": True, "reparos": list_repairs(ids if isinstance(ids, list) else None)}


def _rota_executar(payload: dict | None = None) -> dict:
    payload = payload or {}
    reparos = payload.get("reparos")
    if isinstance(reparos, str):
        reparos = [reparos]
    if not isinstance(reparos, list):
        return {"ok": False, "message": "Informe a lista de reparos"}
    return run_repairs(
        reparos,
        modo=str(payload.get("modo") or "inteligente"),
        autorizar=payload.get("autorizar") is True,
    )


def _rota_desfazer(payload: dict | None = None) -> dict:
    payload = payload or {}
    return undo(payload.get("desfazer") or {})


def _rota_ultima() -> dict:
    return {"ok": True, "analise": last_analysis()}


def routes() -> dict[str, Callable]:
    """Rotas do módulo para o roteador principal (CONTRACT.md)."""
    return {
        "/api/rescue/analyze": _rota_analisar,
        "/api/rescue/progress": _rota_progresso,
        "/api/rescue/repairs": _rota_reparos,
        "/api/rescue/run": _rota_executar,
        "/api/rescue/undo": _rota_desfazer,
        "/api/rescue/last": _rota_ultima,
    }


if __name__ == "__main__":
    import sys

    nivel_cli = sys.argv[1] if len(sys.argv) > 1 else "rapido"
    print(json.dumps(analyze(nivel_cli), ensure_ascii=False, indent=2))
