"""Inventário de hardware do Carbon Pulse (Windows, via CIM/PowerShell).

Um único script PowerShell em lote consulta as classes CIM/WMI do Windows e
devolve tudo em JSON: fabricante/modelo, placa-mãe, CPU (arquitetura, núcleos,
threads, frequência), memória (total/livre, tipo, velocidade), GPUs integrada e
dedicada com VRAM, discos (SSD/HDD/modelo), temperaturas e ventoinhas quando
existem, bateria, Wi-Fi, Bluetooth, áudio, chipset, USB, touchpad, versão do
Windows, BIOS/UEFI, dispositivos com problema (``ConfigManagerErrorCode``) e
drivers assinados instalados.

Regra do contrato: campo sem fonte real vira ``None`` (a UI mostra
"Não disponível"). Nada é estimado nem inventado.
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import time
from datetime import datetime

POWERSHELL_TIMEOUT = 120

_CREATE_NO_WINDOW = 0x08000000

try:  # só existe no Windows
    import winreg
except ImportError:  # pragma: no cover - ambiente não Windows
    winreg = None


# ---------------------------------------------------------------------------
# Transporte PowerShell
# ---------------------------------------------------------------------------

def _powershell() -> str | None:
    if os.name != "nt":
        return None
    return shutil.which("powershell") or shutil.which("pwsh")


def run_powershell_json(script: str, timeout: int = POWERSHELL_TIMEOUT) -> dict:
    """Executa um script PowerShell e devolve o JSON que ele imprime.

    O script deve terminar imprimindo o JSON em base64 (UTF-8), o que evita
    problemas de acentuação no console do Windows. Levanta ``RuntimeError``
    com a mensagem do PowerShell quando a execução falha.
    """
    exe = _powershell()
    if not exe:
        raise RuntimeError("PowerShell indisponível: este recurso exige Windows.")

    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    command = [
        exe,
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-EncodedCommand",
        encoded,
    ]
    try:
        proc = subprocess.run(
            command,
            capture_output=True,
            timeout=timeout,
            creationflags=_CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"PowerShell excedeu o tempo limite de {timeout}s.") from exc
    except OSError as exc:
        raise RuntimeError(f"Falha ao executar o PowerShell: {exc}") from exc

    payload = b"".join(proc.stdout.split())
    if not payload:
        detail = proc.stderr.decode("utf-8", "replace").strip()
        raise RuntimeError(f"PowerShell não retornou dados. {detail[:400]}".strip())
    try:
        text = base64.b64decode(payload).decode("utf-8", "replace")
        data = json.loads(text)
    except (ValueError, json.JSONDecodeError) as exc:
        detail = proc.stderr.decode("utf-8", "replace").strip()
        raise RuntimeError(f"Resposta inválida do PowerShell: {detail[:400] or exc}") from exc
    if not isinstance(data, dict):
        raise RuntimeError("Resposta do PowerShell não é um objeto JSON.")
    return data


# ---------------------------------------------------------------------------
# Normalização
# ---------------------------------------------------------------------------

def _as_list(value) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _as_dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _to_int(value) -> int | None:
    try:
        if value is None or isinstance(value, bool):
            return None
        return int(value)
    except (TypeError, ValueError):
        return None


def _to_float(value) -> float | None:
    try:
        if value is None or isinstance(value, bool):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_str(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _to_bool(value) -> bool | None:
    if isinstance(value, bool):
        return value
    if value in (0, 1):
        return bool(value)
    return None


_ARCHITECTURES = {
    0: "x86",
    1: "MIPS",
    2: "Alpha",
    3: "PowerPC",
    5: "ARM",
    6: "IA64",
    9: "x64",
    12: "ARM64",
}

_ARCH_NAMES = {"AMD64": "x64", "X86": "x86", "ARM64": "ARM64", "ARM": "ARM", "IA64": "IA64"}


def _arch_name(value) -> str | None:
    if isinstance(value, str):
        return _ARCH_NAMES.get(value.strip().upper(), value.strip() or None)
    return _ARCHITECTURES.get(_to_int(value))


_MEMORY_TYPES = {
    20: "DDR",
    21: "DDR2",
    22: "DDR2 FB-DIMM",
    24: "DDR3",
    26: "DDR4",
    27: "LPDDR",
    28: "LPDDR2",
    29: "LPDDR3",
    30: "LPDDR4",
    34: "DDR5",
    35: "LPDDR5",
}

_FORM_FACTORS = {
    7: "SIMM",
    8: "DIMM",
    9: "TSOP",
    11: "RIMM",
    12: "SODIMM",
    13: "SRIMM",
}


def _memory_type_name(code) -> str | None:
    return _MEMORY_TYPES.get(_to_int(code))


def _form_factor_name(code) -> str | None:
    return _FORM_FACTORS.get(_to_int(code))


_PNP_ERROR_LABELS = {
    1: "Não configurado corretamente",
    3: "Driver corrompido",
    10: "Não foi possível iniciar",
    12: "Recursos insuficientes",
    14: "Requer reinicialização",
    18: "Reinstale os drivers",
    19: "Falha ao carregar o driver",
    21: "Sendo removido",
    22: "Desativado",
    24: "Dispositivo ausente",
    28: "Drivers não instalados",
    31: "Não foi possível instalar os drivers",
    32: "Serviço do driver desativado",
    37: "Falha ao inicializar o driver",
    39: "Driver corrompido ou ausente",
    43: "O driver informou falha",
    45: "Não conectado no momento",
}

_BATTERY_STATUS = {
    1: "Descarregando",
    2: "Na tomada",
    3: "Carregada",
    4: "Bateria baixa",
    5: "Bateria crítica",
    6: "Carregando",
    7: "Carregando (carga alta)",
    8: "Carregando (carga baixa)",
    9: "Carregando (carga crítica)",
    10: "Indefinido",
    11: "Parcialmente carregada",
}


# ---------------------------------------------------------------------------
# GPU: classificação e VRAM pelo registro
# ---------------------------------------------------------------------------

_GPU_CLASS_KEY = (
    r"SYSTEM\CurrentControlSet\Control\Class"
    r"\{4d36e968-e325-11ce-bfc1-08002be10318}"
)


def classify_gpu(name: str | None) -> str | None:
    """Classifica a GPU como ``"integrada"``, ``"dedicada"`` ou ``None``.

    Heurística pelo nome do adaptador (fonte: registro/CIM). Sem nome
    reconhecível devolve ``None`` em vez de chutar.
    """
    if not name:
        return None
    lowered = name.lower()
    if "basic display" in lowered or "basic render" in lowered or "remote" in lowered:
        return None
    if any(part in lowered for part in ("nvidia", "geforce", "quadro", "tesla")):
        return "dedicada"
    if "intel" in lowered:
        if "arc" in lowered and re.search(r"\b[ab]\d{3}m?\b", lowered):
            return "dedicada"
        return "integrada"
    if any(part in lowered for part in ("amd", "radeon", "firepro")):
        if re.search(r"\brx\b|\bpro\b|firepro|instinct", lowered):
            return "dedicada"
        return "integrada"
    return None


def _registry_vram(key) -> int | None:
    """Lê a VRAM exposta pelo driver no registro (qwMemorySize/MemorySize)."""
    for value_name in ("HardwareInformation.qwMemorySize", "HardwareInformation.MemorySize"):
        try:
            value, _kind = winreg.QueryValueEx(key, value_name)
        except OSError:
            continue
        if isinstance(value, int) and value > 0:
            return value
        if isinstance(value, (bytes, bytearray)) and len(value) in (4, 8):
            parsed = int.from_bytes(value, "little")
            if parsed > 0:
                return parsed
    return None


def read_gpu_registry() -> list[dict]:
    """Lista as GPUs do registro do Windows: nome, VRAM e versão do driver.

    Leitura rápida (milissegundos), usada pelo inventário e pelo monitor.
    """
    if winreg is None:
        return []
    entries: list[dict] = []
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _GPU_CLASS_KEY)
    except OSError:
        return []
    with root:
        index = 0
        while True:
            try:
                subkey_name = winreg.EnumKey(root, index)
            except OSError:
                break
            index += 1
            if not re.fullmatch(r"\d{4}", subkey_name):
                continue
            try:
                subkey = winreg.OpenKey(root, subkey_name)
            except OSError:
                continue
            with subkey:
                description = None
                try:
                    description = winreg.QueryValueEx(subkey, "DriverDesc")[0]
                except OSError:
                    pass
                description = _to_str(description)
                if not description:
                    continue
                if re.search(r"basic render|basic display", description, re.IGNORECASE):
                    continue
                driver_version = None
                try:
                    driver_version = _to_str(winreg.QueryValueEx(subkey, "DriverVersion")[0])
                except OSError:
                    pass
                entries.append(
                    {
                        "name": description,
                        "vram_bytes": _registry_vram(subkey),
                        "driver_version": driver_version,
                    }
                )
    return entries


def _plausible_vram(value) -> int | None:
    """Descarta sentinelas (0 e 0xFFFFFFFF) usadas quando a VRAM é desconhecida."""
    number = _to_int(value)
    if number is None or number <= 0 or number >= 0xFFFFFFFF:
        return None
    return number


# ---------------------------------------------------------------------------
# Script PowerShell (um único lote)
# ---------------------------------------------------------------------------

_PS_SCRIPT = r"""
$ErrorActionPreference = 'SilentlyContinue'
$ProgressPreference = 'SilentlyContinue'

function Str($v) { if ($null -eq $v) { $null } else { [string]$v } }
function Dt($v) {
  if ($null -eq $v) { return $null }
  try { return ([datetime]$v).ToString('yyyy-MM-dd') } catch { return [string]$v }
}

$r = [ordered]@{}

# ---- Computador / placa-mãe ------------------------------------------------
$cs = Get-CimInstance -ClassName Win32_ComputerSystem
$r.computer = [ordered]@{
  manufacturer = Str $cs.Manufacturer
  model = Str $cs.Model
  system_type = Str $cs.SystemType
}

$mb = Get-CimInstance -ClassName Win32_BaseBoard
$r.motherboard = [ordered]@{
  manufacturer = Str $mb.Manufacturer
  product = Str $mb.Product
  version = Str $mb.Version
}

# ---- CPU ------------------------------------------------------------------
$cpus = @()
foreach ($c in @(Get-CimInstance -ClassName Win32_Processor)) {
  $cpus += [ordered]@{
    name = Str $c.Name
    manufacturer = Str $c.Manufacturer
    architecture = $c.Architecture
    cores = $c.NumberOfCores
    threads = $c.NumberOfLogicalProcessors
    max_clock_mhz = $c.MaxClockSpeed
    current_clock_mhz = $c.CurrentClockSpeed
    l3_cache_kb = $c.L3CacheSize
  }
}
$r.cpus = $cpus

# ---- Sistema operacional --------------------------------------------------
$os = Get-CimInstance -ClassName Win32_OperatingSystem
$cv = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
$build = $null
if ($cv -and $cv.CurrentBuild) { $build = [string]$cv.CurrentBuild + '.' + [string]$cv.UBR }
elseif ($os -and $os.BuildNumber) { $build = [string]$os.BuildNumber }
$installDate = $null
$lastBoot = $null
$uptime = $null
if ($os -and $os.InstallDate) { $installDate = Dt $os.InstallDate }
if ($os -and $os.LastBootUpTime) {
  $lastBoot = $os.LastBootUpTime.ToString('yyyy-MM-dd HH:mm:ss')
  $uptime = [long]((Get-Date) - $os.LastBootUpTime).TotalSeconds
}
$r.os = [ordered]@{
  caption = Str $os.Caption
  product_name = Str $cv.ProductName
  edition = Str $cv.EditionID
  display_version = Str $cv.DisplayVersion
  build = $build
  architecture = Str $env:PROCESSOR_ARCHITECTURE
  install_date = $installDate
  last_boot = $lastBoot
  uptime_seconds = $uptime
}

# ---- Memória --------------------------------------------------------------
$memArr = Get-CimInstance -ClassName Win32_PhysicalMemoryArray
$maxCap = $null
if ($memArr -and $memArr.MaxCapacity) { $maxCap = [long]$memArr.MaxCapacity * 1024 }
$totalMem = $null
if ($cs -and $cs.TotalPhysicalMemory) { $totalMem = [long]$cs.TotalPhysicalMemory }
elseif ($os -and $os.TotalVisibleMemorySize) { $totalMem = [long]$os.TotalVisibleMemorySize * 1024 }
$freeMem = $null
if ($os -and $os.FreePhysicalMemory) { $freeMem = [long]$os.FreePhysicalMemory * 1024 }
$modules = @()
foreach ($m in @(Get-CimInstance -ClassName Win32_PhysicalMemory)) {
  $modules += [ordered]@{
    capacity_bytes = $m.Capacity
    speed_mhz = $m.Speed
    configured_speed_mhz = $m.ConfiguredClockSpeed
    type_code = $m.SMBIOSMemoryType
    manufacturer = Str $m.Manufacturer
    part_number = Str $m.PartNumber
    form_factor = $m.FormFactor
    slot = Str $m.DeviceLocator
  }
}
$r.memory = [ordered]@{
  total_bytes = $totalMem
  free_bytes = $freeMem
  modules = $modules
  max_capacity_bytes = $maxCap
}

# ---- BIOS / firmware ------------------------------------------------------
$bios = Get-CimInstance -ClassName Win32_BIOS
$fw = $null
$si = Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\SystemInformation'
if ($si) {
  if ($si.SystemFirmwareType -eq 1) { $fw = 'BIOS' }
  elseif ($si.SystemFirmwareType -eq 2) { $fw = 'UEFI' }
}
if (-not $fw -and $env:firmware_type) { $fw = [string]$env:firmware_type }
if (-not $fw) {
  $bd = (& bcdedit /enum '{current}' 2>$null | Out-String)
  if ($bd -match '\.efi') { $fw = 'UEFI' } elseif ($bd -match '\.exe') { $fw = 'BIOS' }
}
$secureBoot = $null
if ($fw -eq 'UEFI') {
  try { $secureBoot = [bool](Confirm-SecureBootUEFI) } catch { $secureBoot = $null }
}
$r.bios = [ordered]@{
  vendor = Str $bios.Manufacturer
  version = Str $bios.SMBIOSBIOSVersion
  release_date = Dt $bios.ReleaseDate
  firmware_type = $fw
  secure_boot = $secureBoot
}

# ---- GPU ------------------------------------------------------------------
$gpuReg = @()
$gpuClass = 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}'
foreach ($k in @(Get-ChildItem $gpuClass)) {
  if ($k.PSChildName -notmatch '^\d{4}$') { continue }
  $p = Get-ItemProperty $k.PSPath
  if (-not $p -or -not $p.DriverDesc) { continue }
  $vram = $null
  if ($p.'HardwareInformation.qwMemorySize') { $vram = $p.'HardwareInformation.qwMemorySize' }
  else {
    $ms = $p.'HardwareInformation.MemorySize'
    if ($ms -is [byte[]]) {
      if ($ms.Length -eq 4) { $vram = [BitConverter]::ToUInt32($ms, 0) }
      elseif ($ms.Length -eq 8) { $vram = [BitConverter]::ToUInt64($ms, 0) }
    }
  }
  $gpuReg += [ordered]@{
    name = [string]$p.DriverDesc
    vram_bytes = $vram
    driver_version = Str $p.DriverVersion
  }
}
$r.gpu_registry = $gpuReg
$gpus = @()
foreach ($g in @(Get-CimInstance -ClassName Win32_VideoController)) {
  $gpus += [ordered]@{
    name = Str $g.Name
    adapter_ram = $g.AdapterRAM
    driver_version = Str $g.DriverVersion
    vendor = Str $g.AdapterCompatibility
    pnp_id = Str $g.PNPDeviceID
  }
}
$r.gpus = $gpus

# ---- Discos ---------------------------------------------------------------
$phys = @(Get-PhysicalDisk)
$dd = @(Get-CimInstance -ClassName Win32_DiskDrive)
$disks = @()
foreach ($d in $dd) {
  $match = $phys | Where-Object { $_.Size -eq $d.Size -or ($d.Model -and $_.FriendlyName -eq $d.Model) } | Select-Object -First 1
  $media = $null
  $bus = $null
  $health = $null
  if ($match) {
    if ($match.MediaType -and [string]$match.MediaType -ne 'Unspecified') { $media = [string]$match.MediaType }
    if ($match.BusType) { $bus = [string]$match.BusType }
    if ($match.HealthStatus) { $health = [string]$match.HealthStatus }
  }
  $disks += [ordered]@{
    model = Str $d.Model
    media = $media
    size_bytes = $d.Size
    bus_type = $bus
    interface_type = Str $d.InterfaceType
    health = $health
    status = Str $d.Status
  }
}
foreach ($p in $phys) {
  $known = $dd | Where-Object { $_.Size -eq $p.Size -or $_.Model -eq $p.FriendlyName }
  if ($known) { continue }
  $media = $null
  $bus = $null
  $health = $null
  if ($p.MediaType -and [string]$p.MediaType -ne 'Unspecified') { $media = [string]$p.MediaType }
  if ($p.BusType) { $bus = [string]$p.BusType }
  if ($p.HealthStatus) { $health = [string]$p.HealthStatus }
  $disks += [ordered]@{
    model = Str $p.FriendlyName
    media = $media
    size_bytes = $p.Size
    bus_type = $bus
    interface_type = $null
    health = $health
    status = $null
  }
}
$r.disks = $disks

# ---- Temperaturas e ventoinhas -------------------------------------------
$lhm = @(Get-CimInstance -Namespace root/LibreHardwareMonitor -ClassName Sensor)
$temps = @()
foreach ($t in @(Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature)) {
  if ($null -ne $t.CurrentTemperature -and $t.CurrentTemperature -gt 0) {
    $temps += [ordered]@{
      sensor = Str $t.InstanceName
      celsius = [math]::Round(($t.CurrentTemperature / 10.0) - 273.15, 1)
    }
  }
}
foreach ($s in $lhm) {
  if ($s.SensorType -eq 'Temperature' -and $null -ne $s.Value -and $s.Value -gt 0) {
    $temps += [ordered]@{ sensor = Str $s.Name; celsius = [math]::Round([double]$s.Value, 1) }
  }
}
$r.temperatures = $temps

$fans = @()
foreach ($f in @(Get-CimInstance -ClassName Win32_Fan)) {
  $rpm = $null
  if ($f.DesiredSpeed -and $f.DesiredSpeed -gt 0) { $rpm = $f.DesiredSpeed }
  $fans += [ordered]@{
    name = Str $f.Name
    status = Str $f.Status
    active_cooling = $f.ActiveCooling
    speed_rpm = $rpm
  }
}
foreach ($s in $lhm) {
  if ($s.SensorType -eq 'Fan' -and $null -ne $s.Value -and $s.Value -gt 0) {
    $fans += [ordered]@{
      name = Str $s.Name
      status = $null
      active_cooling = $null
      speed_rpm = [math]::Round([double]$s.Value, 0)
    }
  }
}
$r.fans = $fans

# ---- Bateria --------------------------------------------------------------
$bats = @(Get-CimInstance -ClassName Win32_Battery)
$batt = $null
if ($bats.Count -gt 0) {
  $b = $bats[0]
  $design = $null
  $full = $null
  $bs = @(Get-CimInstance -Namespace root/wmi -ClassName BatteryStaticData)
  if ($bs.Count -gt 0 -and $bs[0].DesignedCapacity -gt 0) { $design = $bs[0].DesignedCapacity }
  $bf = @(Get-CimInstance -Namespace root/wmi -ClassName BatteryFullChargedCapacity)
  if ($bf.Count -gt 0 -and $bf[0].FullChargedCapacity -gt 0) { $full = $bf[0].FullChargedCapacity }
  $batt = [ordered]@{
    present = $true
    name = Str $b.Name
    charge_percent = $b.EstimatedChargeRemaining
    status_code = $b.BatteryStatus
    design_capacity_mwh = $design
    full_charge_capacity_mwh = $full
  }
}
$r.battery = $batt

# ---- Dispositivos Plug and Play ------------------------------------------
$pnp = @(Get-CimInstance -ClassName Win32_PnPEntity)
$wifi = @()
$bt = @()
$audio = @()
$usbDev = @()
$touch = @()
$chipsetNames = @()
$problems = @()
foreach ($d in $pnp) {
  $name = [string]$d.Name
  $cls = [string]$d.PNPClass
  if ($name) {
    if ($cls -eq 'Net' -and $name -match 'Wi.?Fi|Wireless|WLAN|802\.11' -and $name -notmatch 'Virtual|Direct') {
      $wifi += [ordered]@{ name = $name; status = Str $d.Status; device_id = Str $d.DeviceID }
    }
    if ($cls -eq 'Bluetooth') {
      $bt += [ordered]@{ name = $name; status = Str $d.Status; device_id = Str $d.DeviceID }
    }
    if ($cls -eq 'AudioEndpoint' -or $cls -eq 'MEDIA') {
      $audio += [ordered]@{ name = $name; class = $cls; status = Str $d.Status; device_id = Str $d.DeviceID }
    }
    if ($cls -eq 'USB') {
      $usbDev += [ordered]@{ name = $name; status = Str $d.Status; device_id = Str $d.DeviceID }
    }
    if (($cls -eq 'Mouse' -or $cls -eq 'HIDClass') -and $name -match 'Touch ?Pad|TrackPad|Trackpad|HID I2C|I2C HID|Precis') {
      $touch += [ordered]@{ name = $name; class = $cls; status = Str $d.Status; device_id = Str $d.DeviceID }
    }
    if ($name -match 'Chipset|LPC Controller|Host Bridge|ISA Bridge') {
      $chipsetNames += $name
    }
  }
  if ($null -ne $d.ConfigManagerErrorCode -and $d.ConfigManagerErrorCode -ne 0) {
    $problems += [ordered]@{
      name = Str $d.Name
      class = Str $d.PNPClass
      error_code = $d.ConfigManagerErrorCode
      status = Str $d.Status
      device_id = Str $d.DeviceID
      manufacturer = Str $d.Manufacturer
    }
  }
}
$r.wifi = $wifi
$r.bluetooth = $bt
$r.audio = $audio
$r.usb_devices = $usbDev
$r.usb_controllers = @()
foreach ($u in @(Get-CimInstance -ClassName Win32_USBController)) {
  $r.usb_controllers += [ordered]@{ name = Str $u.Name; manufacturer = Str $u.Manufacturer; status = Str $u.Status }
}
$r.touchpad = $touch
$r.chipset = @($chipsetNames | Select-Object -Unique)
$r.problem_devices = $problems

# ---- Drivers assinados ----------------------------------------------------
$drivers = @()
foreach ($d in @(Get-CimInstance -ClassName Win32_PnPSignedDriver)) {
  if (-not $d.DeviceName -or -not $d.DriverVersion) { continue }
  $drivers += [ordered]@{
    device = [string]$d.DeviceName
    version = [string]$d.DriverVersion
    date = Dt $d.DriverDate
    manufacturer = Str $d.Manufacturer
    class = Str $d.DeviceClass
    inf = Str $d.InfName
  }
}
$r.drivers = $drivers

$json = $r | ConvertTo-Json -Depth 12 -Compress
[Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($json))
"""


# ---------------------------------------------------------------------------
# Inventário
# ---------------------------------------------------------------------------

def _empty_inventory() -> dict:
    return {
        "computer": {"manufacturer": None, "model": None, "system_type": None},
        "motherboard": {"manufacturer": None, "product": None, "version": None},
        "cpus": [],
        "memory": {
            "total_bytes": None,
            "free_bytes": None,
            "used_bytes": None,
            "percent_used": None,
            "modules": [],
            "max_capacity_bytes": None,
        },
        "gpus": [],
        "disks": [],
        "temperatures": [],
        "fans": [],
        "battery": None,
        "wifi": [],
        "bluetooth": [],
        "audio": [],
        "chipset": [],
        "usb": {"controllers": [], "devices": []},
        "touchpad": [],
        "os": {
            "caption": None,
            "product_name": None,
            "edition": None,
            "version": None,
            "build": None,
            "architecture": None,
            "install_date": None,
            "last_boot": None,
            "uptime_seconds": None,
        },
        "bios": {
            "vendor": None,
            "version": None,
            "release_date": None,
            "firmware_type": None,
            "secure_boot": None,
        },
        "problem_devices": [],
        "drivers": {"count": None, "items": []},
    }


def _build_memory(raw: dict) -> dict:
    modules = []
    for module in _as_list(raw.get("modules")):
        module = _as_dict(module)
        modules.append(
            {
                "capacity_bytes": _to_int(module.get("capacity_bytes")),
                "speed_mhz": _to_int(module.get("speed_mhz")),
                "configured_speed_mhz": _to_int(module.get("configured_speed_mhz")),
                "type": _memory_type_name(module.get("type_code")),
                "manufacturer": _to_str(module.get("manufacturer")),
                "part_number": _to_str(module.get("part_number")),
                "form_factor": _form_factor_name(module.get("form_factor")),
                "slot": _to_str(module.get("slot")),
            }
        )
    total = _to_int(raw.get("total_bytes"))
    free = _to_int(raw.get("free_bytes"))
    used = total - free if total is not None and free is not None else None
    percent = round(used / total * 100, 1) if used is not None and total else None
    return {
        "total_bytes": total,
        "free_bytes": free,
        "used_bytes": used,
        "percent_used": percent,
        "modules": modules,
        "max_capacity_bytes": _to_int(raw.get("max_capacity_bytes")),
    }


def _build_gpus(raw: dict) -> list[dict]:
    registry: dict[str, dict] = {}
    for entry in _as_list(raw.get("gpu_registry")):
        entry = _as_dict(entry)
        name = _to_str(entry.get("name"))
        if name:
            registry.setdefault(name.lower(), entry)

    gpus = []
    for gpu in _as_list(raw.get("gpus")):
        gpu = _as_dict(gpu)
        name = _to_str(gpu.get("name"))
        reg = registry.get(name.lower(), {}) if name else {}
        vram = _plausible_vram(reg.get("vram_bytes"))
        if vram is None:
            vram = _plausible_vram(gpu.get("adapter_ram"))
        gpus.append(
            {
                "name": name,
                "type": classify_gpu(name),
                "vram_bytes": vram,
                "driver_version": _to_str(gpu.get("driver_version")) or _to_str(reg.get("driver_version")),
                "vendor": _to_str(gpu.get("vendor")),
            }
        )
    return gpus


def _build_battery(raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    status_code = _to_int(raw.get("status_code"))
    return {
        "present": _to_bool(raw.get("present")),
        "name": _to_str(raw.get("name")),
        "charge_percent": _to_int(raw.get("charge_percent")),
        "status_code": status_code,
        "status": _BATTERY_STATUS.get(status_code),
        "design_capacity_mwh": _to_int(raw.get("design_capacity_mwh")),
        "full_charge_capacity_mwh": _to_int(raw.get("full_charge_capacity_mwh")),
    }


def _build(raw: dict) -> dict:
    inv = _empty_inventory()

    computer = _as_dict(raw.get("computer"))
    inv["computer"] = {
        "manufacturer": _to_str(computer.get("manufacturer")),
        "model": _to_str(computer.get("model")),
        "system_type": _to_str(computer.get("system_type")),
    }

    motherboard = _as_dict(raw.get("motherboard"))
    inv["motherboard"] = {
        "manufacturer": _to_str(motherboard.get("manufacturer")),
        "product": _to_str(motherboard.get("product")),
        "version": _to_str(motherboard.get("version")),
    }

    for cpu in _as_list(raw.get("cpus")):
        cpu = _as_dict(cpu)
        inv["cpus"].append(
            {
                "name": _to_str(cpu.get("name")),
                "manufacturer": _to_str(cpu.get("manufacturer")),
                "architecture": _arch_name(cpu.get("architecture")),
                "cores": _to_int(cpu.get("cores")),
                "threads": _to_int(cpu.get("threads")),
                "max_clock_mhz": _to_int(cpu.get("max_clock_mhz")),
                "current_clock_mhz": _to_int(cpu.get("current_clock_mhz")),
                "l3_cache_kb": _to_int(cpu.get("l3_cache_kb")),
            }
        )

    inv["memory"] = _build_memory(_as_dict(raw.get("memory")))
    inv["gpus"] = _build_gpus(raw)

    for disk in _as_list(raw.get("disks")):
        disk = _as_dict(disk)
        media = _to_str(disk.get("media"))
        inv["disks"].append(
            {
                "model": _to_str(disk.get("model")),
                "media": media if media in ("SSD", "HDD") else None,
                "size_bytes": _to_int(disk.get("size_bytes")),
                "bus_type": _to_str(disk.get("bus_type")),
                "interface_type": _to_str(disk.get("interface_type")),
                "health": _to_str(disk.get("health")),
                "status": _to_str(disk.get("status")),
            }
        )

    for temp in _as_list(raw.get("temperatures")):
        temp = _as_dict(temp)
        celsius = _to_float(temp.get("celsius"))
        if celsius is None:
            continue
        inv["temperatures"].append({"sensor": _to_str(temp.get("sensor")), "celsius": round(celsius, 1)})

    for fan in _as_list(raw.get("fans")):
        fan = _as_dict(fan)
        inv["fans"].append(
            {
                "name": _to_str(fan.get("name")),
                "status": _to_str(fan.get("status")),
                "active_cooling": _to_bool(fan.get("active_cooling")),
                "speed_rpm": _to_int(fan.get("speed_rpm")),
            }
        )

    inv["battery"] = _build_battery(raw.get("battery"))

    for key, target in (("wifi", "wifi"), ("bluetooth", "bluetooth")):
        for item in _as_list(raw.get(key)):
            item = _as_dict(item)
            inv[target].append(
                {
                    "name": _to_str(item.get("name")),
                    "status": _to_str(item.get("status")),
                    "device_id": _to_str(item.get("device_id")),
                }
            )

    for item in _as_list(raw.get("audio")):
        item = _as_dict(item)
        inv["audio"].append(
            {
                "name": _to_str(item.get("name")),
                "class": _to_str(item.get("class")),
                "status": _to_str(item.get("status")),
                "device_id": _to_str(item.get("device_id")),
            }
        )

    seen_chipsets = set()
    for name in _as_list(raw.get("chipset")):
        name = _to_str(name)
        if name and name.lower() not in seen_chipsets:
            seen_chipsets.add(name.lower())
            inv["chipset"].append(name)

    inv["usb"]["controllers"] = [
        {
            "name": _to_str(_as_dict(item).get("name")),
            "manufacturer": _to_str(_as_dict(item).get("manufacturer")),
            "status": _to_str(_as_dict(item).get("status")),
        }
        for item in _as_list(raw.get("usb_controllers"))
    ]
    inv["usb"]["devices"] = [
        {
            "name": _to_str(_as_dict(item).get("name")),
            "status": _to_str(_as_dict(item).get("status")),
            "device_id": _to_str(_as_dict(item).get("device_id")),
        }
        for item in _as_list(raw.get("usb_devices"))
    ]

    for item in _as_list(raw.get("touchpad")):
        item = _as_dict(item)
        inv["touchpad"].append(
            {
                "name": _to_str(item.get("name")),
                "class": _to_str(item.get("class")),
                "status": _to_str(item.get("status")),
                "device_id": _to_str(item.get("device_id")),
            }
        )

    os_raw = _as_dict(raw.get("os"))
    inv["os"] = {
        "caption": _to_str(os_raw.get("caption")),
        "product_name": _to_str(os_raw.get("product_name")),
        "edition": _to_str(os_raw.get("edition")),
        "version": _to_str(os_raw.get("display_version")),
        "build": _to_str(os_raw.get("build")),
        "architecture": _arch_name(os_raw.get("architecture")),
        "install_date": _to_str(os_raw.get("install_date")),
        "last_boot": _to_str(os_raw.get("last_boot")),
        "uptime_seconds": _to_int(os_raw.get("uptime_seconds")),
    }

    bios = _as_dict(raw.get("bios"))
    inv["bios"] = {
        "vendor": _to_str(bios.get("vendor")),
        "version": _to_str(bios.get("version")),
        "release_date": _to_str(bios.get("release_date")),
        "firmware_type": _to_str(bios.get("firmware_type")),
        "secure_boot": _to_bool(bios.get("secure_boot")),
    }

    for item in _as_list(raw.get("problem_devices")):
        item = _as_dict(item)
        code = _to_int(item.get("error_code"))
        inv["problem_devices"].append(
            {
                "name": _to_str(item.get("name")),
                "class": _to_str(item.get("class")),
                "error_code": code,
                "error_label": _PNP_ERROR_LABELS.get(code),
                "status": _to_str(item.get("status")),
                "device_id": _to_str(item.get("device_id")),
                "manufacturer": _to_str(item.get("manufacturer")),
            }
        )

    driver_items = []
    for item in _as_list(raw.get("drivers")):
        item = _as_dict(item)
        driver_items.append(
            {
                "device": _to_str(item.get("device")),
                "version": _to_str(item.get("version")),
                "date": _to_str(item.get("date")),
                "manufacturer": _to_str(item.get("manufacturer")),
                "class": _to_str(item.get("class")),
                "inf": _to_str(item.get("inf")),
            }
        )
    inv["drivers"] = {"count": len(driver_items) if driver_items else None, "items": driver_items}

    return inv


def get_inventory(timeout: int = POWERSHELL_TIMEOUT) -> dict:
    """Coleta o inventário completo de hardware deste PC.

    Devolve ``{"ok", "message", ...}`` com todas as seções preenchidas quando a
    fonte existe ou ``None``/lista vazia quando o Windows não expõe o dado.
    """
    started = time.perf_counter()
    try:
        raw = run_powershell_json(_PS_SCRIPT, timeout=timeout)
    except RuntimeError as exc:
        result = {"ok": False, "message": str(exc)}
        result.update(_empty_inventory())
        result["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 1)
        return result

    inventory = _build(raw)
    result = {
        "ok": True,
        "message": "Inventário de hardware coletado.",
        "collected_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
    }
    result.update(inventory)
    return result


def routes() -> dict:
    """Rotas HTTP do módulo, integradas pelo roteador em ``src/server_http.py``."""
    return {"/api/hardware": get_inventory}


if __name__ == "__main__":  # pragma: no cover - uso manual
    print(json.dumps(get_inventory(), ensure_ascii=False, indent=2))
