"""Monitor de temperatura do Carbon Pulse (Windows).

Coleta temperaturas reais quando o PC as expõe:

- CPU: zonas térmicas ACPI (``MSAcpi_ThermalZoneTemperature``) ou contadores
  ``Thermal Zone Information``;
- GPU: ``nvidia-smi`` quando existe e contadores de GPU cujo nome indique
  temperatura (quando existirem);
- SSD/disco: ``Get-StorageReliabilityCounter`` (temperatura, desgaste, horas);
- ventoinhas: ``Win32_Fan`` (rotação somente quando o Windows informa).

Sensor indisponível vira ``None`` e a interface mostra "Não disponível".
Mantém um histórico em memória limitado (``HISTORY_LIMIT`` amostras) e gera
alertas por limiar. NUNCA altera velocidade de ventoinhas nem qualquer ajuste
térmico do sistema: somente leitura.

Contrato do projeto: ``routes()`` devolve ``{"/api/<nome>": callable}``.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

__all__ = [
    "HISTORY_LIMIT",
    "TEMP_THRESHOLDS",
    "get_temperatures",
    "get_history",
    "clear_history",
    "routes",
]

# Limite do histórico em memória (baixo consumo: nada é gravado em disco).
HISTORY_LIMIT = 120

# Limiares em °C (aviso / crítico). Ajustáveis pelo chamador se necessário.
TEMP_THRESHOLDS: dict[str, dict[str, float]] = {
    "cpu": {"warning": 80.0, "critical": 90.0},
    "gpu": {"warning": 80.0, "critical": 90.0},
    "ssd": {"warning": 70.0, "critical": 80.0},
}

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_CACHE_TTL = 10.0
_CACHE: dict[str, Any] = {"at": 0.0, "data": None}
_HISTORY: deque[dict[str, Any]] = deque(maxlen=HISTORY_LIMIT)

# ---------------------------------------------------------------------------
# Execução do PowerShell
# ---------------------------------------------------------------------------


def _powershell_exe() -> str:
    exe = shutil.which("powershell")
    if exe:
        return exe
    root = os.environ.get("SystemRoot", r"C:\Windows")
    return str(Path(root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe")


def _run_powershell_json(script: str, timeout: int = 60) -> tuple[dict[str, Any] | None, str | None]:
    try:
        proc = subprocess.run(
            [
                _powershell_exe(),
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                script,
            ],
            capture_output=True,
            timeout=timeout,
            creationflags=_CREATE_NO_WINDOW if os.name == "nt" else 0,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return None, str(exc)

    out = proc.stdout.decode("utf-8", errors="replace").strip()
    err = proc.stderr.decode("utf-8", errors="replace").strip()
    if not out:
        return None, err or f"PowerShell retornou código {proc.returncode}."
    try:
        data = json.loads(out)
    except json.JSONDecodeError as exc:
        return None, f"Resposta inválida do PowerShell ({exc})."
    if not isinstance(data, dict):
        return None, "Resposta inesperada do PowerShell."
    return data, None


_THERMAL_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$zones = @(Get-WmiObject -Namespace root/wmi -Class MSAcpi_ThermalZoneTemperature | ForEach-Object {
  [ordered]@{ name = [string]$_.InstanceName; temp_c = [math]::Round(($_.CurrentTemperature / 10.0) - 273.15, 1) }
})
$perfZones = @(Get-CimInstance Win32_PerfFormattedData_Counters_ThermalZoneInformation | ForEach-Object {
  $raw = if ($_.HighPrecisionTemperature) { $_.HighPrecisionTemperature } else { $_.Temperature }
  [ordered]@{ name = [string]$_.Name; temp_c = [math]::Round(($raw / 10.0) - 273.15, 1) }
})
$gpus = @(Get-CimInstance Win32_VideoController | ForEach-Object {
  [ordered]@{ name = [string]$_.Name; driver = [string]$_.DriverVersion }
})
$disks = @(Get-PhysicalDisk | ForEach-Object {
  $d = $_
  $c = Get-StorageReliabilityCounter -PhysicalDisk $d | Select-Object -First 1
  [ordered]@{
    name           = [string]$d.FriendlyName
    media          = [string]$d.MediaType
    health         = [string]$d.HealthStatus
    temp_c         = $c.Temperature
    temp_max_c     = $c.TemperatureMax
    wear           = $c.Wear
    power_on_hours = $c.PowerOnHours
  }
})
$fans = @(Get-CimInstance Win32_Fan | ForEach-Object {
  [ordered]@{ name = [string]$_.Name; active = $_.ActiveCooling; speed_rpm = $_.DesiredSpeed }
})
$nv = @()
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
  $nv = @(& nvidia-smi --query-gpu=name,temperature.gpu --format=csv,noheader,nounits | ForEach-Object {
    $parts = $_ -split ',\s*'
    if ($parts.Count -ge 2) { [ordered]@{ name = $parts[0]; temp_c = [double]$parts[1] } }
  })
}
$gpuTemp = @()
foreach ($s in @(Get-Counter -ListSet *gpu* -ErrorAction SilentlyContinue)) {
  $paths = @($s.Paths)
  if (-not $paths) { $paths = @($s.Counter) }
  foreach ($p in @($paths | Where-Object { $_ -match 'temperature|temperatura' })) {
    foreach ($sample in @((Get-Counter $p -ErrorAction SilentlyContinue).CounterSamples)) {
      $gpuTemp += [ordered]@{ counter = [string]$sample.Path; instance = [string]$sample.InstanceName; value = $sample.CookedValue }
    }
  }
}
$o = [ordered]@{
  cpu_name         = $cpu.Name
  zones            = $zones
  perf_zones       = $perfZones
  gpus             = $gpus
  disks            = $disks
  fans             = $fans
  nvidia           = $nv
  gpu_temp_counters = $gpuTemp
}
$o | ConvertTo-Json -Depth 6 -Compress
"""

# ---------------------------------------------------------------------------
# Parsing e montagem do retrato térmico
# ---------------------------------------------------------------------------


def _num(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _plausible_temp(value: Any) -> float | None:
    number = _num(value)
    if number is None or not (-40.0 <= number <= 150.0):
        return None
    return round(number, 1)


def _clean_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _max_temp(values: list[float | None]) -> float | None:
    valid = [v for v in values if v is not None]
    return max(valid) if valid else None


def _alerts_for(metric: str, label: str, temp: float | None) -> list[dict[str, Any]]:
    if temp is None:
        return []
    limits = TEMP_THRESHOLDS[metric]
    if temp >= limits["critical"]:
        return [
            {
                "level": "critical",
                "metric": metric,
                "message": f"{label} em {temp:g} °C (crítico, limite {limits['critical']:g} °C).",
            }
        ]
    if temp >= limits["warning"]:
        return [
            {
                "level": "warning",
                "metric": metric,
                "message": f"{label} em {temp:g} °C (aviso, limite {limits['warning']:g} °C).",
            }
        ]
    return []


def _build_snapshot(raw: dict[str, Any]) -> dict[str, Any]:
    zones: list[dict[str, Any]] = []
    for item in raw.get("zones") or []:
        temp = _plausible_temp((item or {}).get("temp_c"))
        if temp is not None:
            zones.append(
                {
                    "name": _clean_text((item or {}).get("name")) or "Zona ACPI",
                    "temp_c": temp,
                    "source": "MSAcpi_ThermalZoneTemperature",
                }
            )
    for item in raw.get("perf_zones") or []:
        temp = _plausible_temp((item or {}).get("temp_c"))
        if temp is not None:
            zones.append(
                {
                    "name": _clean_text((item or {}).get("name")) or "Zona térmica",
                    "temp_c": temp,
                    "source": "Thermal Zone Information",
                }
            )

    cpu_temp = _max_temp([z["temp_c"] for z in zones])

    gpus: list[dict[str, Any]] = []
    for item in raw.get("gpus") or []:
        item = item or {}
        gpus.append(
            {
                "name": _clean_text(item.get("name")) or "GPU",
                "driver": _clean_text(item.get("driver")),
                "temp_c": None,
                "temp_source": None,
            }
        )
    for item in raw.get("nvidia") or []:
        item = item or {}
        name = _clean_text(item.get("name")) or "NVIDIA GPU"
        temp = _plausible_temp(item.get("temp_c"))
        if temp is None:
            continue
        target = next(
            (
                gpu
                for gpu in gpus
                if gpu["temp_c"] is None
                and (
                    name.lower() in (gpu["name"] or "").lower()
                    or (gpu["name"] or "").lower() in name.lower()
                    or "nvidia" in (gpu["name"] or "").lower()
                )
            ),
            None,
        )
        if target is not None:
            target["temp_c"] = temp
            target["temp_source"] = "nvidia-smi"
        else:
            gpus.append(
                {
                    "name": name,
                    "driver": None,
                    "temp_c": temp,
                    "temp_source": "nvidia-smi",
                }
            )

    gpu_temp_counters: list[dict[str, Any]] = []
    for item in raw.get("gpu_temp_counters") or []:
        item = item or {}
        value = _num(item.get("value"))
        if value is None:
            continue
        gpu_temp_counters.append(
            {
                "counter": _clean_text(item.get("counter")),
                "instance": _clean_text(item.get("instance")),
                "value": round(value, 1),
            }
        )

    disks: list[dict[str, Any]] = []
    for item in raw.get("disks") or []:
        item = item or {}
        temp = _plausible_temp(item.get("temp_c"))
        max_temp = _plausible_temp(item.get("temp_max_c"))
        # 0 °C é sentinela de "não informado" nos contadores de disco.
        if temp is not None and temp <= 0:
            temp = None
        if max_temp is not None and max_temp <= 0:
            max_temp = None
        wear = _num(item.get("wear"))
        hours = _num(item.get("power_on_hours"))
        disks.append(
            {
                "name": _clean_text(item.get("name")) or "Disco",
                "media": _clean_text(item.get("media")),
                "health": _clean_text(item.get("health")),
                "temp_c": temp,
                "temp_max_c": max_temp,
                "wear_percent": int(wear) if wear is not None else None,
                "power_on_hours": int(hours) if hours is not None else None,
            }
        )

    fans: list[dict[str, Any]] = []
    for item in raw.get("fans") or []:
        item = item or {}
        speed = _num(item.get("speed_rpm"))
        fans.append(
            {
                "name": _clean_text(item.get("name")) or "Ventoinha",
                "active_cooling": item.get("active") if isinstance(item.get("active"), bool) else None,
                "speed_rpm": int(speed) if speed is not None else None,
            }
        )

    gpu_temp = _max_temp([g["temp_c"] for g in gpus])
    ssd_temp = _max_temp([d["temp_c"] for d in disks])

    alerts: list[dict[str, Any]] = []
    alerts += _alerts_for("cpu", "CPU", cpu_temp)
    alerts += _alerts_for("gpu", "GPU", gpu_temp)
    for disk in disks:
        alerts += _alerts_for("ssd", f"SSD {disk['name']}", disk["temp_c"])

    notes: list[str] = []
    if cpu_temp is None:
        notes.append(
            "Temperatura da CPU não é exposta por este PC (nenhuma zona térmica ACPI ativa)."
        )
    if gpu_temp is None and not gpu_temp_counters:
        notes.append(
            "Temperatura da GPU não é exposta (sem nvidia-smi e sem contador de temperatura)."
        )
    if not fans or all(fan["speed_rpm"] is None for fan in fans):
        notes.append("Rotação das ventoinhas não é informada pelo Windows.")
    if disks and all(d["temp_c"] is None for d in disks):
        notes.append("Temperatura do disco não é exposta pelo controlador.")

    return {
        "ok": True,
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "cpu": {
            "name": _clean_text(raw.get("cpu_name")),
            "temp_c": cpu_temp,
            "source": "zonas ACPI" if zones else None,
        },
        "thermal_zones": zones,
        "gpu": gpus,
        "gpu_temp_counters": gpu_temp_counters,
        "ssd": disks,
        "fans": fans,
        "alerts": alerts,
        "notes": notes,
        "thresholds": TEMP_THRESHOLDS,
    }


# ---------------------------------------------------------------------------
# Histórico em memória
# ---------------------------------------------------------------------------


def _append_history(snapshot: dict[str, Any]) -> None:
    gpu_temp = _max_temp([g.get("temp_c") for g in snapshot.get("gpu", [])])
    ssd_temp = _max_temp([d.get("temp_c") for d in snapshot.get("ssd", [])])
    fan_rpm = _max_temp(
        [
            float(f["speed_rpm"])
            for f in snapshot.get("fans", [])
            if f.get("speed_rpm") is not None
        ]
    )
    _HISTORY.append(
        {
            "at": snapshot.get("timestamp"),
            "cpu_c": snapshot["cpu"]["temp_c"],
            "gpu_c": gpu_temp,
            "ssd_c": ssd_temp,
            "fan_rpm": int(fan_rpm) if fan_rpm is not None else None,
        }
    )


def _stats(values: list[Any]) -> dict[str, Any]:
    valid = [float(v) for v in values if v is not None]
    if not valid:
        return {"min": None, "max": None, "avg": None, "samples": 0}
    return {
        "min": round(min(valid), 1),
        "max": round(max(valid), 1),
        "avg": round(sum(valid) / len(valid), 1),
        "samples": len(valid),
    }


# ---------------------------------------------------------------------------
# API pública
# ---------------------------------------------------------------------------


def get_temperatures(force: bool = False) -> dict[str, Any]:
    """Retrato térmico atual (cache de 10 s; ``force=True`` relê na hora)."""
    now = time.monotonic()
    cached = _CACHE.get("data")
    if not force and cached is not None and now - _CACHE["at"] < _CACHE_TTL:
        return cached

    raw, error = _run_powershell_json(_THERMAL_PS)
    if raw is None:
        result: dict[str, Any] = {
            "ok": False,
            "message": "Não foi possível ler os sensores"
            + (f": {error}" if error else "."),
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "cpu": {"name": None, "temp_c": None, "source": None},
            "thermal_zones": [],
            "gpu": [],
            "gpu_temp_counters": [],
            "ssd": [],
            "fans": [],
            "alerts": [],
            "notes": [],
            "thresholds": TEMP_THRESHOLDS,
        }
    else:
        result = _build_snapshot(raw)
        _append_history(result)

    _CACHE["at"] = now
    _CACHE["data"] = result
    return result


def get_history() -> dict[str, Any]:
    """Histórico térmico em memória (limitado a ``HISTORY_LIMIT``) com estatísticas."""
    entries = list(_HISTORY)
    return {
        "ok": True,
        "limit": HISTORY_LIMIT,
        "count": len(entries),
        "entries": entries,
        "stats": {
            "cpu": _stats([e["cpu_c"] for e in entries]),
            "gpu": _stats([e["gpu_c"] for e in entries]),
            "ssd": _stats([e["ssd_c"] for e in entries]),
            "fan_rpm": _stats([e["fan_rpm"] for e in entries]),
        },
        "note": "Histórico somente em memória; é apagado ao fechar o programa.",
    }


def clear_history(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """Limpa o histórico em memória."""
    del payload
    cleared = len(_HISTORY)
    _HISTORY.clear()
    return {
        "ok": True,
        "message": f"Histórico de temperatura limpo ({cleared} amostras).",
        "cleared": cleared,
    }


def routes() -> dict[str, Callable[..., Any]]:
    """Mapeia ``/api/<nome>`` para as funções deste módulo."""
    return {
        "/api/thermal": get_temperatures,
        "/api/thermal/history": get_history,
        "/api/thermal/history/clear": clear_history,
    }
