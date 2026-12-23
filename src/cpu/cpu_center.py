"""Centro de CPU do Carbon Pulse (Windows).

Mostra dados reais do processador (nada é inventado):

- nome, fabricante, núcleos e threads (WMI ``Win32_Processor``);
- frequência nominal (registro do Windows), máxima e atual em MHz;
- uso atual medido por ``GetSystemTimes`` (ctypes), sem psutil;
- temperatura somente quando o WMI (``MSAcpi_ThermalZoneTemperature``)
  expõe o sensor; senão o campo fica ``None`` e o texto "Não disponível".

Também lê e altera o modo turbo pelo ``powercfg`` (``PERFBOOSTMODE`` do
subgrupo ``SUB_PROCESSOR``). Alterar exige administrador, guarda o estado
anterior no histórico (``undo_json``) e reativa o plano de energia atual.

Contrato do projeto: ``routes()`` devolve ``{"/api/<nome>": callable}``.
"""

from __future__ import annotations

import ctypes
import json
import locale
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Callable

__all__ = ["get_cpu_info", "get_turbo", "set_turbo", "is_admin", "routes"]

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_CACHE_TTL = 10.0  # segundos (baixo consumo: evita chamar o WMI a cada tela)
_INFO_CACHE: dict[str, Any] = {"at": 0.0, "data": None}

# GUIDs fixos e documentados do Windows para o modo turbo do processador.
SUB_PROCESSOR_GUID = "54533251-82be-4824-96c1-47b60b740d00"
PERFBOOSTMODE_GUID = "be337238-0d82-4146-a960-4f3749d470c7"

# Índices possíveis do PERFBOOSTMODE (nomes documentados pela Microsoft).
_PERFBOOST_LABELS: dict[int, str] = {
    0: "Desativado",
    1: "Habilitado",
    2: "Agressivo",
    3: "Eficiente",
    4: "Eficiente agressivo",
    5: "Agressivo no clock garantido",
    6: "Eficiente agressivo no clock garantido",
}

_HEX_RE = re.compile(r"0x([0-9a-fA-F]+)")

# ---------------------------------------------------------------------------
# Execução de comandos
# ---------------------------------------------------------------------------


def _powershell_exe() -> str:
    exe = shutil.which("powershell")
    if exe:
        return exe
    root = os.environ.get("SystemRoot", r"C:\Windows")
    return str(
        Path(root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    )


def _powercfg_exe() -> str:
    exe = shutil.which("powercfg")
    if exe:
        return exe
    root = os.environ.get("SystemRoot", r"C:\Windows")
    return str(Path(root) / "System32" / "powercfg.exe")


def _decode_console(raw: bytes) -> str:
    """Decodifica saída de programas nativos do console (powercfg etc.)."""
    if not raw:
        return ""
    for encoding in ("utf-8", "cp850", "cp1252", locale.getpreferredencoding(False) or "cp1252"):
        try:
            return raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


def _run_console(args: list[str], timeout: int = 60) -> tuple[int, str, str]:
    """Roda um executável do Windows e devolve (código, saída, erro)."""
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            timeout=timeout,
            creationflags=_CREATE_NO_WINDOW if os.name == "nt" else 0,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return -1, "", str(exc)
    return proc.returncode, _decode_console(proc.stdout), _decode_console(proc.stderr)


def _run_powershell(script: str, timeout: int = 45) -> tuple[str | None, str | None]:
    """Roda um script no Windows PowerShell e devolve (stdout, erro)."""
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
    if proc.returncode != 0 and not out:
        return None, err or f"PowerShell retornou código {proc.returncode}."
    return out, err or None


def _run_powershell_json(script: str, timeout: int = 45) -> tuple[dict[str, Any] | None, str | None]:
    out, err = _run_powershell(script, timeout=timeout)
    if not out:
        return None, err or "Sem resposta do PowerShell."
    try:
        data = json.loads(out)
    except json.JSONDecodeError as exc:
        return None, f"Resposta inválida do PowerShell ({exc})."
    if not isinstance(data, dict):
        return None, "Resposta inesperada do PowerShell."
    return data, None


def _record_history(action: str, detail: str, undo: dict[str, Any], status: str = "ok") -> bool:
    """Registra no histórico do projeto quando ``src/core/db.py`` existir."""
    try:
        try:
            from core import db  # type: ignore
        except Exception:
            from src.core import db  # type: ignore
        db.add_history(action, detail, json.dumps(undo, ensure_ascii=False), status)
        return True
    except Exception:
        return False


def is_admin() -> bool:
    """True quando o processo está elevado (administrador)."""
    if os.name != "nt":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Utilidades de conversão
# ---------------------------------------------------------------------------


def _int_or_none(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _clean_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _pt_number(value: float | int) -> str:
    """Formata número no padrão brasileiro (vírgula decimal)."""
    return str(value).replace(".", ",")


def _kelvin10_to_celsius(value: Any) -> float | None:
    """Converte décimos de Kelvin (WMI térmico) em °C, descartando valores absurdos."""
    number = _int_or_none(value)
    if number is None or not (1500 <= number <= 4500):  # 150 K .. 450 K
        return None
    return round(number / 10.0 - 273.15, 1)


def _as_bool(value: Any) -> bool | None:
    """Interpreta o campo ``enabled`` vindo da interface (bool, 0/1 ou texto)."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ("true", "1", "sim", "on", "ligar", "ligado"):
            return True
        if text in ("false", "0", "nao", "não", "off", "desligar", "desligado"):
            return False
    return None


# ---------------------------------------------------------------------------
# Frequência nominal pelo registro do Windows
# ---------------------------------------------------------------------------


def _registry_base_mhz() -> int | None:
    """Frequência nominal (MHz) informada pelo Windows no registro (~MHz)."""
    if os.name != "nt":
        return None
    try:
        import winreg

        key_path = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path) as key:
            value, _ = winreg.QueryValueEx(key, "~MHz")
            return _int_or_none(value)
    except OSError:
        return None


# ---------------------------------------------------------------------------
# Uso atual da CPU (ctypes GetSystemTimes, sem psutil)
# ---------------------------------------------------------------------------


class _FILETIME(ctypes.Structure):
    _fields_ = [
        ("dwLowDateTime", ctypes.c_uint32),
        ("dwHighDateTime", ctypes.c_uint32),
    ]


def _filetime_value(ft: _FILETIME) -> int:
    return (int(ft.dwHighDateTime) << 32) | int(ft.dwLowDateTime)


def _system_times() -> tuple[int, int, int] | None:
    """Lê (idle, kernel, user) acumulados do Windows; None se indisponível."""
    if os.name != "nt":
        return None
    try:
        kernel32 = ctypes.windll.kernel32
        idle, kernel, user = _FILETIME(), _FILETIME(), _FILETIME()
        if not kernel32.GetSystemTimes(
            ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)
        ):
            return None
        return _filetime_value(idle), _filetime_value(kernel), _filetime_value(user)
    except Exception:
        return None


def get_cpu_usage(interval: float = 0.25) -> float | None:
    """Uso atual da CPU em %, medido em uma janela curta com GetSystemTimes.

    O tempo de kernel informado pelo Windows já inclui o tempo ocioso, então
    o total é ``kernel + user`` e o ocupado é ``total - idle``.
    """
    first = _system_times()
    if first is None:
        return None
    time.sleep(max(0.05, interval))
    second = _system_times()
    if second is None:
        return None
    idle_delta = second[0] - first[0]
    total_delta = (second[1] - first[1]) + (second[2] - first[2])
    if total_delta <= 0 or idle_delta < 0:
        return None
    busy = max(0, total_delta - idle_delta)
    return round(min(100.0, busy * 100.0 / total_delta), 1)


# ---------------------------------------------------------------------------
# Informações do processador (WMI/CIM)
# ---------------------------------------------------------------------------
_CPU_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$cpus = @(Get-CimInstance -ClassName Win32_Processor)
if (-not $cpus) { $cpus = @(Get-WmiObject -Class Win32_Processor) }
$first = $cpus | Select-Object -First 1
$tz = Get-CimInstance -Namespace root/WMI -ClassName MSAcpi_ThermalZoneTemperature | Select-Object -First 1
$o = [ordered]@{
  name         = $first.Name
  manufacturer = $first.Manufacturer
  cores        = ($cpus | Measure-Object -Property NumberOfCores -Sum).Sum
  threads      = ($cpus | Measure-Object -Property NumberOfLogicalProcessors -Sum).Sum
  max_mhz      = ($cpus | Measure-Object -Property MaxClockSpeed -Maximum).Maximum
  current_mhz  = ($cpus | Measure-Object -Property CurrentClockSpeed -Maximum).Maximum
  l2_kb        = $first.L2CacheSize
  l3_kb        = $first.L3CacheSize
  bits         = $first.AddressWidth
  thermal_k10  = $tz.CurrentTemperature
}
$o | ConvertTo-Json -Compress
"""


def _empty_info(message: str) -> dict[str, Any]:
    return {
        "ok": False,
        "message": message,
        "name": None,
        "manufacturer": None,
        "cores": None,
        "threads": None,
        "base_mhz": None,
        "max_mhz": None,
        "current_mhz": None,
        "l2_kb": None,
        "l3_kb": None,
        "bits": None,
        "temperature_c": None,
        "temperature_text": "Não disponível",
        "frequency_note": None,
        "usage_percent": None,
        "usage_text": "Não disponível",
    }


def _build_info(raw: dict[str, Any]) -> dict[str, Any]:
    name = _clean_text(raw.get("name"))
    temperature = _kelvin10_to_celsius(raw.get("thermal_k10"))
    info = {
        "ok": name is not None,
        "message": (
            "Dados do processador lidos do Windows."
            if name
            else "Não foi possível ler os dados do processador pelo WMI."
        ),
        "name": name,
        "manufacturer": _clean_text(raw.get("manufacturer")),
        "cores": _int_or_none(raw.get("cores")),
        "threads": _int_or_none(raw.get("threads")),
        "base_mhz": _registry_base_mhz(),
        "max_mhz": _int_or_none(raw.get("max_mhz")),
        "current_mhz": _int_or_none(raw.get("current_mhz")),
        "l2_kb": _int_or_none(raw.get("l2_kb")),
        "l3_kb": _int_or_none(raw.get("l3_kb")),
        "bits": _int_or_none(raw.get("bits")),
        "temperature_c": temperature,
        "temperature_text": (
            "Não disponível" if temperature is None else f"{_pt_number(temperature)} °C"
        ),
        "frequency_note": (
            "base_mhz vem do registro do Windows (~MHz); max_mhz e current_mhz "
            "vêm do WMI (máxima informada e atual)."
        ),
        "usage_percent": None,
        "usage_text": "Não disponível",
    }
    return info


def _read_cpu_info() -> dict[str, Any]:
    raw, error = _run_powershell_json(_CPU_PS)
    if raw is None:
        return _empty_info(
            "Não foi possível ler os dados do processador" + (f": {error}" if error else ".")
        )
    return _build_info(raw)


def get_cpu_info(force: bool = False) -> dict[str, Any]:
    """Dados reais da CPU + uso atual (cache curto de 10 s; ``force=True`` ignora)."""
    now = time.monotonic()
    cached = _INFO_CACHE.get("data")
    if not force and cached is not None and now - _INFO_CACHE["at"] < _CACHE_TTL:
        info = dict(cached)
    else:
        info = _read_cpu_info()
        _INFO_CACHE["at"] = now
        _INFO_CACHE["data"] = info
        info = dict(info)

    usage = get_cpu_usage()
    info["usage_percent"] = usage
    info["usage_text"] = "Não disponível" if usage is None else f"{_pt_number(usage)}%"
    return info


# ---------------------------------------------------------------------------
# Modo turbo (powercfg PERFBOOSTMODE)
# ---------------------------------------------------------------------------


def _powercfg(*args: str, timeout: int = 30) -> tuple[int, str, str]:
    return _run_console([_powercfg_exe(), *args], timeout=timeout)


def _modes_list() -> list[dict[str, Any]]:
    return [{"index": index, "label": label} for index, label in sorted(_PERFBOOST_LABELS.items())]


def _read_turbo_indices() -> tuple[int | None, int | None, str | None]:
    """Lê os índices atuais (AC, DC) do PERFBOOSTMODE; (None, None, erro) se falhar."""
    code, out, err = _powercfg("-query", "SCHEME_CURRENT", "SUB_PROCESSOR", "PERFBOOSTMODE")
    if code != 0 and not out:
        return None, None, (err or "").strip() or "O powercfg não respondeu."
    values = [int(match, 16) for match in _HEX_RE.findall(out)]
    if not values:
        return None, None, "O Windows não informou o índice do modo turbo nesta máquina."
    # A saída termina com "índice atual de CA" e "índice atual de CC".
    ac = values[-2] if len(values) >= 2 else values[-1]
    dc = values[-1]
    return ac, dc, None


def get_turbo() -> dict[str, Any]:
    """Lê o modo turbo atual (PERFBOOSTMODE) do plano de energia ativo."""
    ac, dc, error = _read_turbo_indices()
    if error:
        return {
            "ok": False,
            "message": error,
            "admin": is_admin(),
            "ac_index": None,
            "dc_index": None,
            "index": None,
            "enabled": None,
            "mode": "Não disponível",
            "modes": _modes_list(),
        }
    index = ac if ac is not None else dc
    return {
        "ok": True,
        "message": "Modo turbo lido do Windows.",
        "admin": is_admin(),
        "ac_index": ac,
        "dc_index": dc,
        "index": index,
        "enabled": index != 0 if index is not None else None,
        "mode": _PERFBOOST_LABELS.get(index, f"Índice {index}") if index is not None else "Não disponível",
        "modes": _modes_list(),
    }


def set_turbo(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """Liga/desliga o modo turbo (2 = agressivo / 0 = desativado) e registra no histórico."""
    payload = payload or {}
    enabled = _as_bool(payload.get("enabled"))
    if enabled is None:
        return {
            "ok": False,
            "admin": is_admin(),
            "message": "Informe 'enabled' como verdadeiro (ligar) ou falso (desligar).",
        }
    if not is_admin():
        return {
            "ok": False,
            "admin": False,
            "message": (
                "Esta ação precisa de administrador. Abra o Carbon Pulse como "
                "administrador e tente de novo."
            ),
        }

    prev_ac, prev_dc, read_error = _read_turbo_indices()
    target = 2 if enabled else 0
    steps = [
        ["-setacvalueindex", "SCHEME_CURRENT", "SUB_PROCESSOR", "PERFBOOSTMODE", str(target)],
        ["-setdcvalueindex", "SCHEME_CURRENT", "SUB_PROCESSOR", "PERFBOOSTMODE", str(target)],
        ["-setactive", "SCHEME_CURRENT"],
    ]
    for step in steps:
        code, out, err = _powercfg(*step)
        if code != 0:
            detail = (err or out).strip()
            return {
                "ok": False,
                "admin": True,
                "message": f"O Windows recusou a alteração ({step[0]})"
                + (f": {detail}" if detail else "."),
                "previous": {"ac_index": prev_ac, "dc_index": prev_dc},
            }

    new_ac, new_dc, _ = _read_turbo_indices()
    index_now = new_ac if new_ac is not None else new_dc
    verified = index_now == target

    undo = {"action": "set_turbo", "ac_index": prev_ac, "dc_index": prev_dc}
    detail = (
        f"Modo turbo {'ativado (agressivo)' if enabled else 'desativado'}: "
        f"índice {target} (antes: CA={prev_ac}, CC={prev_dc})"
    )
    history_saved = _record_history("cpu.turbo", detail, undo, "ok" if verified else "failed")

    if verified:
        message = "Modo turbo ativado (modo agressivo)." if enabled else "Modo turbo desativado."
    else:
        message = "Os comandos foram enviados, mas o Windows não confirmou o novo modo turbo."
    if read_error:
        message += " O modo anterior não pôde ser lido; o desfazer pode não restaurar tudo."
    if not history_saved:
        message += " Atenção: não foi possível gravar no histórico."

    return {
        "ok": verified,
        "admin": True,
        "message": message,
        "enabled": enabled,
        "index": target,
        "previous": {"ac_index": prev_ac, "dc_index": prev_dc},
        "undo": undo,
    }


# ---------------------------------------------------------------------------
# Rotas (integradas pelo roteador principal em src/server_http.py)
# ---------------------------------------------------------------------------


def routes() -> dict[str, Callable[..., Any]]:
    """Mapeia ``/api/<nome>`` para as funções deste módulo."""
    return {
        "/api/cpu_info": get_cpu_info,
        "/api/cpu_turbo": get_turbo,
        "/api/cpu_turbo_set": set_turbo,
    }
