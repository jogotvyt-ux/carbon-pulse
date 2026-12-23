"""Centro de GPU do Carbon Pulse (Windows, via PowerShell/CIM).

Lê os dados reais das placas de vídeo com ``Get-CimInstance``:

- ``Win32_VideoController``: nome, fabricante, memória informada, versão e data
  do driver, resolução e taxa de atualização atuais;
- ``Win32_DesktopMonitor``: monitores, usado quando a placa não informa a
  resolução;
- ``Win32_PnPSignedDriver`` (classe DISPLAY): nome amigável do driver, INF e
  provedor (para Intel, é o nome amigável que o Windows expõe);
- ``Get-PnpDevice -Class Display``: estado no Gerenciador de Dispositivos.

O uso da GPU em % só é informado quando os contadores de desempenho do Windows
respondem (``typeperf``); do contrário o valor é ``None`` e a UI mostra
"Não disponível". Nada é estimado nem inventado.

Contrato do projeto: ``routes()`` devolve ``{"/api/<nome>": callable}``.
GET chama a função sem argumentos; POST passa ``payload: dict``.
"""

from __future__ import annotations

import base64
import csv
import json
import os
import re
import shutil
import subprocess
import time
from datetime import datetime

POWERSHELL_TIMEOUT = 60
TYPEPERF_TIMEOUT = 15
INFO_CACHE_TTL = 60.0
USAGE_CACHE_TTL = 5.0
NOT_AVAILABLE = "Não disponível"

_CREATE_NO_WINDOW = 0x08000000
# Identifica o adaptador físico dentro do nome das instâncias do contador.
_ADAPTER_KEY_RE = re.compile(r"luid_0x[0-9A-Fa-f]+_0x[0-9A-Fa-f]+_phys_\d+")
# AdapterRAM é um inteiro de 32 bits: perto de 4 GB o valor pode estar no teto.
_ADAPTER_RAM_CAP = 0xF0000000


# ---------------------------------------------------------------------------
# Transporte PowerShell
# ---------------------------------------------------------------------------

def _powershell() -> str | None:
    """Caminho do PowerShell, ou None fora do Windows/sem instalação."""
    if os.name != "nt":
        return None
    return shutil.which("powershell") or shutil.which("pwsh")


def _run_powershell_json(script: str, timeout: int = POWERSHELL_TIMEOUT) -> dict:
    """Executa um script PowerShell e devolve o objeto JSON que ele produz.

    O script roda num bloco e o resultado é convertido com ``ConvertTo-Json`` e
    enviado em base64 (UTF-8), o que evita problemas de acentuação no console do
    Windows. Levanta ``RuntimeError`` com a mensagem do PowerShell em falhas.
    """
    exe = _powershell()
    if not exe:
        raise RuntimeError("PowerShell indisponível: este recurso exige Windows.")

    wrapped = (
        "$ErrorActionPreference = 'SilentlyContinue'; "
        "$ProgressPreference = 'SilentlyContinue'; "
        f"$carbonData = & {{ {script} }}; "
        "$carbonJson = $carbonData | ConvertTo-Json -Depth 8 -Compress; "
        "[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($carbonJson))"
    )
    encoded = base64.b64encode(wrapped.encode("utf-16-le")).decode("ascii")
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
        raise RuntimeError(f"PowerShell não retornou dados. {detail[:300]}".strip())
    try:
        text = base64.b64decode(payload).decode("utf-8", "replace")
        data = json.loads(text)
    except (ValueError, json.JSONDecodeError) as exc:
        detail = proc.stderr.decode("utf-8", "replace").strip()
        raise RuntimeError(f"Resposta inválida do PowerShell: {detail[:300] or exc}") from exc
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


def _to_str(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _plausible_vram(value) -> int | None:
    """Descarta sentinelas (0 e 0xFFFFFFFF) usadas quando a memória é desconhecida."""
    number = _to_int(value)
    if number is None or number <= 0 or number >= 0xFFFFFFFF:
        return None
    return number


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# Scripts PowerShell (somente leitura)
# ---------------------------------------------------------------------------

_INFO_SCRIPT = r"""
function Str($v) {
  if ($null -eq $v) { return $null }
  $t = ([string]$v).Trim()
  if ($t) { return $t }
  return $null
}
function Dt($v) {
  if ($null -eq $v) { return $null }
  try { return ([datetime]$v).ToString('yyyy-MM-dd') } catch { return [string]$v }
}

$r = [ordered]@{}

# ---- Placas de vídeo -------------------------------------------------------
$gpus = @()
foreach ($g in @(Get-CimInstance -ClassName Win32_VideoController)) {
  $gpus += [ordered]@{
    name = Str $g.Name
    manufacturer = Str $g.AdapterCompatibility
    adapter_ram = $g.AdapterRAM
    driver_version = Str $g.DriverVersion
    driver_date = Dt $g.DriverDate
    width = $g.CurrentHorizontalResolution
    height = $g.CurrentVerticalResolution
    refresh_hz = $g.CurrentRefreshRate
    bits_per_pixel = $g.CurrentBitsPerPixel
    video_mode = Str $g.VideoModeDescription
    video_processor = Str $g.VideoProcessor
    status = Str $g.Status
    config_error = $g.ConfigManagerErrorCode
    pnp_id = Str $g.PNPDeviceID
    inf_name = Str $g.InfFilename
  }
}
$r.gpus = $gpus

# ---- Monitores (fallback de resolução) -------------------------------------
$monitors = @()
foreach ($m in @(Get-CimInstance -ClassName Win32_DesktopMonitor)) {
  $monitors += [ordered]@{
    name = Str $m.Name
    monitor_type = Str $m.MonitorType
    width = $m.ScreenWidth
    height = $m.ScreenHeight
    status = Str $m.Status
    pnp_id = Str $m.PNPDeviceID
  }
}
$r.monitors = $monitors

# ---- Driver assinado da classe de vídeo ------------------------------------
$drivers = @()
foreach ($d in @(Get-CimInstance -ClassName Win32_PnPSignedDriver -Filter "DeviceClass = 'DISPLAY'")) {
  $drivers += [ordered]@{
    device_id = Str $d.DeviceID
    device_name = Str $d.DeviceName
    driver_version = Str $d.DriverVersion
    driver_date = Dt $d.DriverDate
    provider = Str $d.DriverProviderName
    manufacturer = Str $d.Manufacturer
    inf_name = Str $d.InfName
  }
}
$r.signed_drivers = $drivers

$r
"""

_STATUS_SCRIPT = r"""
function Str($v) {
  if ($null -eq $v) { return $null }
  $t = ([string]$v).Trim()
  if ($t) { return $t }
  return $null
}

$r = [ordered]@{}

# ---- Estado no Gerenciador de Dispositivos ---------------------------------
$devices = @()
foreach ($d in @(Get-PnpDevice -Class Display -ErrorAction SilentlyContinue)) {
  $devices += [ordered]@{
    name = Str $d.FriendlyName
    status = Str $d.Status
    problem = $d.Problem
    instance_id = Str $d.InstanceId
  }
}
$r.devices = $devices

$r
"""


# ---------------------------------------------------------------------------
# /api/gpu_info
# ---------------------------------------------------------------------------

def _build_monitors(raw: dict) -> list[dict]:
    monitors = []
    for item in _as_list(raw.get("monitors")):
        item = _as_dict(item)
        monitors.append(
            {
                "name": _to_str(item.get("name")),
                "type": _to_str(item.get("monitor_type")),
                "width": _to_int(item.get("width")),
                "height": _to_int(item.get("height")),
                "status": _to_str(item.get("status")),
                "pnp_id": _to_str(item.get("pnp_id")),
            }
        )
    return monitors


def _monitor_resolution(monitors: list[dict]) -> tuple[int | None, int | None]:
    """Primeira resolução válida informada pelos monitores, se existir."""
    for monitor in monitors:
        width = _to_int(monitor.get("width"))
        height = _to_int(monitor.get("height"))
        if width and height:
            return width, height
    return None, None


def _resolution_text(width: int | None, height: int | None, refresh: int | None) -> str:
    if width and height:
        text = f"{width} x {height}"
        if refresh:
            text += f" @ {refresh} Hz"
        return text
    return NOT_AVAILABLE


def _drivers_by_id(raw: dict) -> dict[str, dict]:
    drivers: dict[str, dict] = {}
    for entry in _as_list(raw.get("signed_drivers")):
        entry = _as_dict(entry)
        device_id = (_to_str(entry.get("device_id")) or "").upper()
        if device_id:
            drivers[device_id] = entry
    return drivers


def _build_gpu(item: dict, monitors: list[dict], drivers: dict[str, dict]) -> dict:
    name = _to_str(item.get("name"))
    manufacturer = _to_str(item.get("manufacturer"))
    pnp_id = _to_str(item.get("pnp_id"))
    driver = drivers.get((pnp_id or "").upper(), {})

    vram = _plausible_vram(item.get("adapter_ram"))
    vram_note = None
    if vram is not None and vram >= _ADAPTER_RAM_CAP:
        vram_note = (
            "O Windows informa a memória em 32 bits (AdapterRAM); em placas com "
            "mais de 4 GB o valor pode estar limitado."
        )

    width = _to_int(item.get("width"))
    height = _to_int(item.get("height"))
    if not (width and height):
        width, height = _monitor_resolution(monitors)
    refresh = _to_int(item.get("refresh_hz"))
    if refresh is not None and refresh <= 0:
        refresh = None

    # Nome amigável do driver exposto pelo Windows. Para Intel, quando o driver
    # assinado não traz um nome próprio, usa o nome do adaptador (sem inventar).
    friendly = _to_str(driver.get("device_name"))
    if friendly is None and manufacturer and "intel" in manufacturer.lower():
        friendly = name

    return {
        "name": name,
        "manufacturer": manufacturer,
        "driver_friendly_name": friendly,
        "driver_version": _to_str(item.get("driver_version")) or _to_str(driver.get("driver_version")),
        "driver_date": _to_str(item.get("driver_date")) or _to_str(driver.get("driver_date")),
        "driver_inf": _to_str(item.get("inf_name")) or _to_str(driver.get("inf_name")),
        "driver_provider": _to_str(driver.get("provider")),
        "vram_bytes": vram,
        "vram_source": "Win32_VideoController.AdapterRAM" if vram is not None else None,
        "vram_note": vram_note,
        "resolution": {
            "width": width,
            "height": height,
            "refresh_hz": refresh,
            "text": _resolution_text(width, height, refresh),
        },
        "video_processor": _to_str(item.get("video_processor")),
        "bits_per_pixel": _to_int(item.get("bits_per_pixel")),
        "status": _to_str(item.get("status")),
        "config_error": _to_int(item.get("config_error")),
        "pnp_id": pnp_id,
    }


_INFO_CACHE: dict = {"at": 0.0, "data": None}


def gpu_info(force: bool = False) -> dict:
    """Lista as placas de vídeo com os dados que o Windows realmente informa.

    Rota GET ``/api/gpu_info``. Campo sem fonte real vira ``None`` (a UI mostra
    "Não disponível"). O resultado fica em cache curto porque a consulta ao
    PowerShell custa caro.
    """
    now = time.monotonic()
    cached = _INFO_CACHE.get("data")
    if (
        not force
        and isinstance(cached, dict)
        and now - float(_INFO_CACHE.get("at") or 0.0) < INFO_CACHE_TTL
    ):
        return cached

    try:
        raw = _run_powershell_json(_INFO_SCRIPT)
    except RuntimeError as exc:
        return {
            "ok": False,
            "message": str(exc),
            "collected_at": _now_iso(),
            "count": 0,
            "gpus": [],
            "monitors": [],
        }

    monitors = _build_monitors(raw)
    drivers = _drivers_by_id(raw)
    gpus = [
        _build_gpu(_as_dict(entry), monitors, drivers)
        for entry in _as_list(raw.get("gpus"))
    ]

    if gpus:
        message = "Dados da GPU coletados."
    else:
        message = f"{NOT_AVAILABLE}: o Windows não informou nenhuma placa de vídeo."

    result = {
        "ok": True,
        "message": message,
        "collected_at": _now_iso(),
        "count": len(gpus),
        "gpus": gpus,
        "monitors": monitors,
    }
    _INFO_CACHE.update({"at": time.monotonic(), "data": result})
    return result


# ---------------------------------------------------------------------------
# /api/gpu_status
# ---------------------------------------------------------------------------

def _read_gpu_usage_typeperf(timeout: int = TYPEPERF_TIMEOUT) -> float | None:
    """Uso da GPU em % pelos contadores de desempenho, ou ``None``.

    Soma os mecanismos 3D de cada adaptador e usa o maior adaptador (mesma
    ideia do Gerenciador de Tarefas), limitado a 100. O ``typeperf`` pode ser
    lento: se falhar, estourar o tempo ou não devolver contadores 3D, devolve
    ``None`` - nunca um número aproximado.
    """
    if os.name != "nt":
        return None
    exe = shutil.which("typeperf")
    if not exe:
        return None
    try:
        proc = subprocess.run(
            [exe, r"\GPU Engine(*)\Utilization Percentage", "-sc", "1"],
            capture_output=True,
            timeout=timeout,
            creationflags=_CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None

    text = proc.stdout.decode("utf-8", "replace")
    lines = [line for line in text.splitlines() if line.strip().startswith('"')]
    if len(lines) < 2:
        return None
    header = next(csv.reader([lines[0]]), [])
    rows = list(csv.reader(lines[1:]))
    if not rows or len(rows[0]) < 2:
        return None
    values = rows[0]

    totals: dict[str, float] = {}
    found_3d = False
    for counter, value in zip(header[1:], values[1:]):
        if "engtype_3D" not in counter:
            continue
        match = _ADAPTER_KEY_RE.search(counter)
        adapter = match.group(0) if match else "desconhecido"
        try:
            number = float(value)
        except ValueError:
            try:
                number = float(value.replace(",", "."))
            except ValueError:
                continue
        found_3d = True
        totals[adapter] = totals.get(adapter, 0.0) + number
    if not found_3d or not totals:
        return None
    return round(min(100.0, max(totals.values())), 1)


_USAGE_CACHE: dict = {"at": 0.0, "valid": False, "value": None}


def gpu_usage_percent() -> float | None:
    """Uso atual da GPU em % (cache curto), ou ``None`` quando não confiável."""
    now = time.monotonic()
    if _USAGE_CACHE["valid"] and now - float(_USAGE_CACHE["at"]) < USAGE_CACHE_TTL:
        return _USAGE_CACHE["value"]
    value = _read_gpu_usage_typeperf()
    _USAGE_CACHE.update({"at": time.monotonic(), "valid": True, "value": value})
    return value


def _build_status_devices(raw: dict) -> list[dict]:
    devices = []
    for item in _as_list(raw.get("devices")):
        item = _as_dict(item)
        devices.append(
            {
                "name": _to_str(item.get("name")),
                "status": _to_str(item.get("status")),
                "problem": _to_int(item.get("problem")),
                "instance_id": _to_str(item.get("instance_id")),
            }
        )
    return devices


def _device_manager_summary(devices: list[dict]) -> tuple[bool | None, str]:
    """Resumo em PT-BR do estado dos dispositivos de vídeo."""
    if not devices:
        return None, f"{NOT_AVAILABLE}: o Windows não listou dispositivos de vídeo."
    bad = []
    for device in devices:
        status = (device.get("status") or "").lower()
        problem = device.get("problem")
        if status == "ok" and problem in (0, None):
            continue
        bad.append(device)
    if not bad:
        return True, "Todos os dispositivos de vídeo estão OK no Gerenciador de Dispositivos."
    details = []
    for device in bad:
        name = device.get("name") or "Dispositivo sem nome"
        status = device.get("status") or "sem status"
        detail = f"{name} ({status}"
        if device.get("problem") is not None:
            detail += f", problema {device['problem']}"
        detail += ")"
        details.append(detail)
    return False, "Dispositivo(s) com problema no Gerenciador de Dispositivos: " + "; ".join(details)


def gpu_status() -> dict:
    """Resumo da GPU: estado no Gerenciador de Dispositivos e uso em %.

    Rota GET ``/api/gpu_status``. O uso em % só aparece quando os contadores de
    desempenho do Windows respondem; caso contrário é ``None``.
    """
    try:
        raw = _run_powershell_json(_STATUS_SCRIPT)
    except RuntimeError as exc:
        return {
            "ok": False,
            "message": str(exc),
            "collected_at": _now_iso(),
            "devices": [],
            "device_manager_ok": None,
            "device_manager_summary": NOT_AVAILABLE,
            "usage_percent": None,
            "usage_available": False,
            "usage_note": NOT_AVAILABLE,
        }

    devices = _build_status_devices(raw)
    device_ok, summary = _device_manager_summary(devices)
    usage = gpu_usage_percent()
    if usage is None:
        usage_note = (
            f"{NOT_AVAILABLE}: os contadores de desempenho da GPU não responderam "
            "de forma confiável (typeperf)."
        )
    else:
        usage_note = (
            "Uso dos mecanismos 3D da GPU (maior adaptador), via contadores de "
            "desempenho do Windows."
        )
    return {
        "ok": True,
        "message": "Status da GPU coletado." if devices else f"{NOT_AVAILABLE}: nenhuma placa de vídeo listada.",
        "collected_at": _now_iso(),
        "devices": devices,
        "device_manager_ok": device_ok,
        "device_manager_summary": summary,
        "usage_percent": usage,
        "usage_available": usage is not None,
        "usage_note": usage_note,
    }


# ---------------------------------------------------------------------------
# Rotas
# ---------------------------------------------------------------------------

def routes() -> dict:
    """Rotas HTTP do módulo, integradas pelo roteador em ``src/server_http.py``."""
    return {
        "/api/gpu_info": gpu_info,
        "/api/gpu_status": gpu_status,
    }


if __name__ == "__main__":  # pragma: no cover - uso manual
    print(json.dumps({"info": gpu_info(), "status": gpu_status()}, ensure_ascii=False, indent=2))
