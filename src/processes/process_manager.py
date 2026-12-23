"""Gerenciamento de processos do Windows (Carbon Pulse, Agente 6).

Lista processos reais via APIs do Windows (EnumProcesses, OpenProcess,
GetProcessMemoryInfo, GetProcessTimes, QueryFullProcessImageNameW):
nome, PID, RAM, CPU (amostra real por intervalo), GPU quando disponível
(contadores de desempenho / nvidia-smi), caminho, editor (CompanyName da
versão do executável), estado, prioridade e proteção.

Ordenação e filtro são explícitos; processos pesados são identificados por
dados reais (RAM alta, top 5 de RAM e CPU relevante). Abrir a localização
usa o Explorador. Encerrar um processo exige confirmação explícita e
processos críticos do Windows nunca são encerrados. Prioridade só aceita
valores de uma allowlist (nunca Tempo real).
"""

from __future__ import annotations

import ctypes
import json
import os
import shutil
import subprocess
import time
from ctypes import wintypes
from pathlib import Path
from typing import Any, Callable

_IS_WINDOWS = os.name == "nt"

# Direitos de acesso a processos
PROCESS_TERMINATE = 0x0001
PROCESS_VM_READ = 0x0010
PROCESS_SET_INFORMATION = 0x0200
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
SYNCHRONIZE = 0x00100000

# Processos que NUNCA podem ser encerrados (contrato + núcleo do Windows).
PROTECTED_PROCESS_NAMES = frozenset(
    {
        "csrss",
        "winlogon",
        "wininit",
        "services",
        "lsass",
        "smss",
        "fontdrvhost",
        "dwm",
        "audiodg",
        "system",
        "system idle process",
        "registry",
        "memcompression",
        "memory compression",
        "secure system",
    }
)
_PROTECTED_PIDS = frozenset({0, 4})

# Allowlist de prioridades (Tempo real fica de fora de propósito).
_PRIORITY_CLASSES = {
    "idle": 0x00000040,
    "below_normal": 0x00004000,
    "normal": 0x00000020,
    "above_normal": 0x00008000,
    "high": 0x00000080,
}
_PRIORITY_LABELS = {
    "idle": "Ociosa",
    "below_normal": "Abaixo do normal",
    "normal": "Normal",
    "above_normal": "Acima do normal",
    "high": "Alta",
}
_PRIORITY_KEYS_BY_VALUE = {value: key for key, value in _PRIORITY_CLASSES.items()}

SORT_KEYS = ("name", "pid", "ram", "cpu", "gpu", "path", "publisher", "state", "priority")

if _IS_WINDOWS:
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _psapi = ctypes.WinDLL("psapi", use_last_error=True)
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _version = ctypes.WinDLL("version", use_last_error=True)

    class _FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

    class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    _WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL
    _kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    _kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    _kernel32.GetProcessTimes.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(_FILETIME),
        ctypes.POINTER(_FILETIME),
        ctypes.POINTER(_FILETIME),
        ctypes.POINTER(_FILETIME),
    ]
    _kernel32.GetProcessTimes.restype = wintypes.BOOL
    _kernel32.GetPriorityClass.argtypes = [wintypes.HANDLE]
    _kernel32.GetPriorityClass.restype = wintypes.DWORD
    _kernel32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    _kernel32.SetPriorityClass.restype = wintypes.BOOL
    _kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _kernel32.TerminateProcess.restype = wintypes.BOOL
    _kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    _kernel32.WaitForSingleObject.restype = wintypes.DWORD

    _psapi.EnumProcesses.argtypes = [
        ctypes.POINTER(wintypes.DWORD),
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    _psapi.EnumProcesses.restype = wintypes.BOOL
    _psapi.GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(_PROCESS_MEMORY_COUNTERS),
        wintypes.DWORD,
    ]
    _psapi.GetProcessMemoryInfo.restype = wintypes.BOOL

    _user32.EnumWindows.argtypes = [_WNDENUMPROC, wintypes.LPARAM]
    _user32.EnumWindows.restype = wintypes.BOOL
    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    _user32.IsWindowVisible.argtypes = [wintypes.HWND]
    _user32.IsWindowVisible.restype = wintypes.BOOL
    _user32.IsHungAppWindow.argtypes = [wintypes.HWND]
    _user32.IsHungAppWindow.restype = wintypes.BOOL

    _version.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
    _version.GetFileVersionInfoSizeW.restype = wintypes.DWORD
    _version.GetFileVersionInfoW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
    ]
    _version.GetFileVersionInfoW.restype = wintypes.BOOL
    _version.VerQueryValueW.argtypes = [
        wintypes.LPVOID,
        wintypes.LPCWSTR,
        ctypes.POINTER(wintypes.LPVOID),
        ctypes.POINTER(wintypes.UINT),
    ]
    _version.VerQueryValueW.restype = wintypes.BOOL


# ---------------------------------------------------------------------------
# Helpers de baixo nível
# ---------------------------------------------------------------------------
def _filetime_value(value: Any) -> int:
    return (int(value.dwHighDateTime) << 32) | int(value.dwLowDateTime)


def _open_process(pid: int, access: int) -> int | None:
    handle = _kernel32.OpenProcess(access, False, int(pid))
    return handle or None


def _close(handle: int | None) -> None:
    if handle:
        _kernel32.CloseHandle(handle)


def _win_error(code: int) -> str:
    try:
        return ctypes.FormatError(code).strip() or f"erro {code}"
    except Exception:
        return f"erro {code}"


def _enum_pids() -> list[int]:
    size = 512
    while size <= 65536:
        array = (wintypes.DWORD * size)()
        needed = wintypes.DWORD()
        if not _psapi.EnumProcesses(array, ctypes.sizeof(array), ctypes.byref(needed)):
            return []
        count = needed.value // ctypes.sizeof(wintypes.DWORD)
        if count < size:
            return [int(array[index]) for index in range(count)]
        size *= 2
    return []


def _process_path(pid: int) -> str | None:
    handle = _open_process(pid, PROCESS_QUERY_LIMITED_INFORMATION)
    if not handle:
        handle = _open_process(pid, PROCESS_QUERY_INFORMATION)
    if not handle:
        return None
    try:
        buffer = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(buffer))
        if _kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return buffer.value or None
        return None
    finally:
        _close(handle)


def _process_name(pid: int, path: str | None = None) -> str:
    if path:
        return Path(path).name
    if pid == 0:
        return "System Idle Process"
    if pid == 4:
        return "System"
    return f"PID {pid}"


def _process_ram_bytes(pid: int) -> int | None:
    access_options = (
        PROCESS_QUERY_INFORMATION | PROCESS_VM_READ,
        PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_VM_READ,
    )
    for access in access_options:
        handle = _open_process(pid, access)
        if not handle:
            continue
        try:
            counters = _PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(counters)
            if _psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
                return int(counters.WorkingSetSize)
        finally:
            _close(handle)
    return None


def _process_cpu_seconds(pid: int) -> float | None:
    handle = _open_process(pid, PROCESS_QUERY_LIMITED_INFORMATION)
    if not handle:
        handle = _open_process(pid, PROCESS_QUERY_INFORMATION)
    if not handle:
        return None
    try:
        creation, exit_time, kernel, user = _FILETIME(), _FILETIME(), _FILETIME(), _FILETIME()
        if not _kernel32.GetProcessTimes(
            handle,
            ctypes.byref(creation),
            ctypes.byref(exit_time),
            ctypes.byref(kernel),
            ctypes.byref(user),
        ):
            return None
        return (_filetime_value(kernel) + _filetime_value(user)) / 10_000_000.0
    finally:
        _close(handle)


def _cpu_sample(interval: float = 0.35) -> dict[int, float]:
    """Percentual de CPU de cada processo em relação à máquina inteira."""
    first: dict[int, float] = {}
    for pid in _enum_pids():
        seconds = _process_cpu_seconds(pid)
        if seconds is not None:
            first[pid] = seconds
    start = time.perf_counter()
    time.sleep(max(0.05, float(interval)))
    elapsed = max(time.perf_counter() - start, 0.05)
    cpus = os.cpu_count() or 1
    result: dict[int, float] = {}
    for pid, before in first.items():
        after = _process_cpu_seconds(pid)
        if after is None:
            continue
        delta = max(0.0, after - before)
        result[pid] = round(min(100.0, delta / elapsed / cpus * 100.0), 1)
    return result


def _hung_pids() -> set[int]:
    hung: set[int] = set()

    @_WNDENUMPROC
    def callback(hwnd: int, lparam: int) -> bool:
        pid = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value and _user32.IsWindowVisible(hwnd) and _user32.IsHungAppWindow(hwnd):
            hung.add(pid.value)
        return True

    _user32.EnumWindows(callback, 0)
    return hung


def _process_priority(pid: int) -> tuple[str | None, str]:
    handle = _open_process(pid, PROCESS_QUERY_LIMITED_INFORMATION)
    if not handle:
        handle = _open_process(pid, PROCESS_QUERY_INFORMATION)
    if not handle:
        return None, "Não disponível"
    try:
        value = int(_kernel32.GetPriorityClass(handle))
    finally:
        _close(handle)
    key = _PRIORITY_KEYS_BY_VALUE.get(value)
    if key:
        return key, _PRIORITY_LABELS[key]
    if value == 0x100:
        return "realtime", "Tempo real"
    return None, f"Desconhecida (0x{value:X})"


_PUBLISHER_CACHE: dict[str, str | None] = {}


def _query_publisher(path: str) -> str | None:
    try:
        ignored = wintypes.DWORD()
        size = _version.GetFileVersionInfoSizeW(path, ctypes.byref(ignored))
        if not size:
            return None
        buffer = ctypes.create_string_buffer(size)
        if not _version.GetFileVersionInfoW(path, 0, size, buffer):
            return None
        value = wintypes.LPVOID()
        length = wintypes.UINT()
        if (
            not _version.VerQueryValueW(
                buffer, "\\VarFileInfo\\Translation", ctypes.byref(value), ctypes.byref(length)
            )
            or length.value < 4
        ):
            return None
        translations = ctypes.cast(value, ctypes.POINTER(wintypes.WORD))
        language, codepage = int(translations[0]), int(translations[1])
        for field in ("CompanyName", "ProductName"):
            query = f"\\StringFileInfo\\{language:04x}{codepage:04x}\\{field}"
            if (
                _version.VerQueryValueW(buffer, query, ctypes.byref(value), ctypes.byref(length))
                and length.value
            ):
                text = ctypes.wstring_at(value, length.value).strip("\x00").strip()
                if text:
                    return text
        return None
    except (OSError, ValueError):
        return None


def _file_publisher(path: str | None) -> str | None:
    if not path:
        return None
    key = path.casefold()
    if key not in _PUBLISHER_CACHE:
        _PUBLISHER_CACHE[key] = _query_publisher(path)
    return _PUBLISHER_CACHE[key]


# ---------------------------------------------------------------------------
# GPU (quando disponível)
# ---------------------------------------------------------------------------
def _gpu_engine_utilization() -> dict[int, float]:
    """Uso de GPU por PID via contador 'GPU Engine' (PowerShell, só sob demanda)."""
    if not _IS_WINDOWS or not shutil.which("powershell"):
        return {}
    script = (
        "$inv=[System.Globalization.CultureInfo]::InvariantCulture; "
        "try { $s=(Get-Counter '\\GPU Engine(*)\\Utilization Percentage' -ErrorAction Stop).CounterSamples } catch { exit 0 }; "
        "foreach ($c in $s) { "
        "if ($c.InstanceName -match 'pid_(\\d+)') { "
        "$p=$matches[1]; $v=$c.CookedValue.ToString($inv); Write-Output \"$p|$v\" "
        "} }"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=25,
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    totals: dict[int, float] = {}
    for line in (proc.stdout or "").splitlines():
        pid_text, _, value_text = line.strip().partition("|")
        if not pid_text.isdigit():
            continue
        try:
            value = float(value_text.replace(",", "."))
        except ValueError:
            continue
        pid = int(pid_text)
        totals[pid] = totals.get(pid, 0.0) + value
    return {pid: round(min(100.0, value), 1) for pid, value in totals.items()}


def _gpu_info() -> dict[str, Any]:
    util_by_pid: dict[int, float] = {}
    vram_by_pid: dict[int, float] = {}
    sources: list[str] = []
    nvidia = shutil.which("nvidia-smi")
    if nvidia:
        try:
            proc = subprocess.run(
                [nvidia, "--query-compute-apps=pid,used_gpu_memory", "--format=csv,noheader,nounits"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=8,
            )
            for line in (proc.stdout or "").splitlines():
                parts = [part.strip() for part in line.split(",")]
                if len(parts) >= 2 and parts[0].isdigit():
                    try:
                        vram_by_pid[int(parts[0])] = float(parts[1])
                    except ValueError:
                        continue
            if proc.returncode == 0:
                sources.append("nvidia-smi (VRAM)")
        except (OSError, subprocess.SubprocessError):
            pass
    utilization = _gpu_engine_utilization()
    if utilization:
        util_by_pid = utilization
        sources.append("contadores GPU Engine (uso %)")
    return {
        "available": bool(sources),
        "util_by_pid": util_by_pid,
        "vram_by_pid": vram_by_pid,
        "sources": sources,
        "note": "" if sources else "GPU não disponível neste sistema.",
    }


# ---------------------------------------------------------------------------
# Coleta e listagem
# ---------------------------------------------------------------------------
def _normalized_process_name(name: str | None) -> str:
    value = (name or "").strip().casefold()
    if value.endswith(".exe"):
        value = value[:-4]
    return value


def protection_reason(pid: int, name: str | None = None) -> str | None:
    """Motivo pelo qual o processo é protegido, ou None se pode ser encerrado."""
    if pid in _PROTECTED_PIDS:
        return "processo do núcleo do Windows"
    if pid == os.getpid():
        return "é o próprio processo do Carbon Pulse"
    normalized = _normalized_process_name(name or _process_name(pid, _process_path(pid)))
    if normalized in PROTECTED_PROCESS_NAMES:
        return f"processo crítico do Windows ({normalized})"
    return None


def _collect(include_gpu: bool = False, interval: float = 0.35) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    if not _IS_WINDOWS:
        return [], None
    cpu = _cpu_sample(interval)
    hung = _hung_pids()
    gpu_data = _gpu_info() if include_gpu else None
    items: list[dict[str, Any]] = []
    for pid in _enum_pids():
        path = _process_path(pid)
        name = _process_name(pid, path)
        ram = _process_ram_bytes(pid)
        priority_key, priority_label = _process_priority(pid)
        gpu = None
        if gpu_data is not None:
            gpu = {
                "util_pct": gpu_data["util_by_pid"].get(pid),
                "vram_mb": gpu_data["vram_by_pid"].get(pid),
            }
        items.append(
            {
                "pid": pid,
                "name": name,
                "ram_bytes": ram,
                "ram_mb": round(ram / (1024 * 1024), 1) if ram is not None else None,
                "cpu_pct": cpu.get(pid),
                "gpu": gpu,
                "path": path,
                "publisher": _file_publisher(path),
                "state": "Não responde" if pid in hung else "Executando",
                "priority": priority_label,
                "priority_key": priority_key,
                "protected": protection_reason(pid, name) is not None,
            }
        )

    ram_rank = sorted(
        (item for item in items if item["ram_mb"] is not None),
        key=lambda item: item["ram_mb"],
        reverse=True,
    )
    top_ram = {item["pid"] for item in ram_rank[:5]}
    for item in items:
        reasons: list[str] = []
        if item["ram_mb"] is not None and item["ram_mb"] >= 500:
            reasons.append(f"usa {item['ram_mb']:.0f} MB de RAM")
        elif item["pid"] in top_ram and item["ram_mb"] is not None and item["ram_mb"] >= 150:
            reasons.append(f"está entre os 5 maiores em RAM ({item['ram_mb']:.0f} MB)")
        if item["cpu_pct"] is not None and item["cpu_pct"] >= 10:
            reasons.append(f"usa {item['cpu_pct']:.1f}% de CPU do total")
        item["heavy"] = bool(reasons)
        item["heavy_reasons"] = reasons
    return items, gpu_data


def _sort_value(item: dict[str, Any], key: str) -> Any:
    if key == "ram":
        return item.get("ram_mb")
    if key == "cpu":
        return item.get("cpu_pct")
    if key == "gpu":
        gpu = item.get("gpu") or {}
        value = gpu.get("util_pct")
        return value if value is not None else gpu.get("vram_mb")
    if key in {"name", "path", "publisher", "state", "priority"}:
        value = item.get(key)
        return value.casefold() if isinstance(value, str) else value
    return item.get(key)


def _sort_items(items: list[dict[str, Any]], key: str, order: str) -> list[dict[str, Any]]:
    present: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []
    for item in items:
        (present if _sort_value(item, key) is not None else missing).append(item)
    present.sort(key=lambda item: _sort_value(item, key), reverse=order == "desc")
    return present + missing


def _filter_items(items: list[dict[str, Any]], text: str, only_heavy: bool) -> list[dict[str, Any]]:
    result = items
    if only_heavy:
        result = [item for item in result if item.get("heavy")]
    needle = (text or "").strip().casefold()
    if needle:
        result = [
            item
            for item in result
            if needle
            in " ".join(
                str(item.get(field) or "") for field in ("name", "path", "publisher", "pid")
            ).casefold()
        ]
    return result


def list_processes(
    sort: str = "ram",
    order: str = "desc",
    filter_text: str = "",
    only_heavy: bool = False,
    include_gpu: bool = False,
    limit: int | None = None,
) -> dict[str, Any]:
    """Lista processos com nome, PID, RAM, CPU, GPU, caminho, editor e estado."""
    if not _IS_WINDOWS:
        return {"ok": False, "message": "Gerenciamento de processos disponível apenas no Windows."}
    sort_key = str(sort or "ram").casefold()
    if sort_key not in SORT_KEYS:
        return {"ok": False, "message": f"Ordenação inválida: {sort}. Use: {', '.join(SORT_KEYS)}."}
    order_key = str(order or "desc").casefold()
    if order_key not in {"asc", "desc"}:
        return {"ok": False, "message": "Ordem inválida: use 'asc' ou 'desc'."}

    items, gpu_data = _collect(include_gpu=include_gpu)
    filtered = _filter_items(items, filter_text, only_heavy)
    ordered = _sort_items(filtered, sort_key, order_key)
    limit_int: int | None
    try:
        limit_int = max(1, int(limit)) if limit else None
    except (TypeError, ValueError):
        limit_int = None
    limited = ordered[:limit_int] if limit_int else ordered

    ram_values = [item["ram_mb"] for item in filtered if item.get("ram_mb") is not None]
    cpu_values = [item["cpu_pct"] for item in filtered if item.get("cpu_pct") is not None]
    heavy_items = sorted(
        (item for item in filtered if item.get("heavy")),
        key=lambda item: (item.get("ram_mb") or 0, item.get("cpu_pct") or 0),
        reverse=True,
    )
    summary = {
        "total": len(filtered),
        "returned": len(limited),
        "ram_total_mb": round(sum(ram_values), 1),
        "cpu_total_pct": round(sum(cpu_values), 1),
        "heavy_count": len(heavy_items),
        "protected_count": sum(1 for item in filtered if item.get("protected")),
        "gpu_queried": bool(include_gpu),
        "gpu_available": bool(gpu_data and gpu_data.get("available")),
    }
    heavy_compact = [
        {
            "pid": item["pid"],
            "name": item["name"],
            "ram_mb": item["ram_mb"],
            "cpu_pct": item["cpu_pct"],
            "reasons": item["heavy_reasons"],
        }
        for item in heavy_items[:10]
    ]
    return {
        "ok": True,
        "message": f"{len(limited)} processo(s) listado(s) de {len(filtered)}.",
        "items": limited,
        "summary": summary,
        "heavy": heavy_compact,
        "gpu": {
            "queried": bool(include_gpu),
            "available": bool(gpu_data and gpu_data.get("available")),
            "sources": (gpu_data or {}).get("sources", []),
            "note": (gpu_data or {}).get("note", ""),
        },
    }


def find_pids_by_name(name: str) -> list[int]:
    """PIDs cujo nome de executável coincide (sem .exe, sem diferenciar caixa)."""
    if not _IS_WINDOWS:
        return []
    wanted = _normalized_process_name(name)
    found: list[int] = []
    for pid in _enum_pids():
        if _normalized_process_name(_process_name(pid, _process_path(pid))) == wanted:
            found.append(pid)
    return sorted(found)


# ---------------------------------------------------------------------------
# Ações
# ---------------------------------------------------------------------------
def _coerce_pid(value: Any) -> int | None:
    try:
        pid = int(value)
    except (TypeError, ValueError):
        return None
    return pid if pid >= 0 else None


def _access_error(pid: int, name: str, error: int) -> dict[str, Any]:
    return {
        "ok": False,
        "admin": error == 5,
        "message": f"Não foi possível abrir {name} (PID {pid}): {_win_error(error)}",
    }


def kill_process(pid: Any, confirm: bool = False) -> dict[str, Any]:
    """Encerra um processo SOMENTE com confirmação explícita e nunca um crítico."""
    target = _coerce_pid(pid)
    if target is None:
        return {"ok": False, "message": "PID inválido."}
    name = _process_name(target, _process_path(target))
    reason = protection_reason(target, name)
    if reason:
        return {
            "ok": False,
            "protected": True,
            "pid": target,
            "name": name,
            "message": f"Processo protegido: {name} (PID {target}) não pode ser encerrado ({reason}).",
        }
    if not confirm:
        return {
            "ok": False,
            "needs_confirmation": True,
            "pid": target,
            "name": name,
            "message": f"Confirmação necessária para encerrar {name} (PID {target}). Nada foi encerrado.",
        }
    handle = _open_process(target, PROCESS_TERMINATE | SYNCHRONIZE)
    if not handle:
        return _access_error(target, name, ctypes.get_last_error())
    try:
        if not _kernel32.TerminateProcess(handle, 1):
            error = ctypes.get_last_error()
            return {
                "ok": False,
                "admin": error == 5,
                "message": f"O Windows recusou encerrar {name} (PID {target}): {_win_error(error)}",
            }
        _kernel32.WaitForSingleObject(handle, 3000)
    finally:
        _close(handle)
    return {"ok": True, "pid": target, "name": name, "message": f"Processo {name} (PID {target}) encerrado."}


def set_priority(pid: Any, priority: Any) -> dict[str, Any]:
    """Altera a prioridade dentro de uma allowlist (nunca Tempo real)."""
    target = _coerce_pid(pid)
    if target is None:
        return {"ok": False, "message": "PID inválido."}
    key = str(priority or "").strip().casefold()
    allowed = sorted(_PRIORITY_CLASSES)
    if key not in _PRIORITY_CLASSES:
        return {
            "ok": False,
            "allowlist": allowed,
            "message": f"Prioridade '{priority}' não permitida. Allowlist: {', '.join(allowed)}.",
        }
    name = _process_name(target, _process_path(target))
    reason = protection_reason(target, name)
    if reason:
        return {
            "ok": False,
            "protected": True,
            "pid": target,
            "name": name,
            "message": f"Processo protegido: {name} (PID {target}) ({reason}).",
        }
    handle = _open_process(target, PROCESS_SET_INFORMATION | PROCESS_QUERY_LIMITED_INFORMATION)
    if not handle:
        handle = _open_process(target, PROCESS_SET_INFORMATION | PROCESS_QUERY_INFORMATION)
    if not handle:
        return _access_error(target, name, ctypes.get_last_error())
    try:
        previous_value = int(_kernel32.GetPriorityClass(handle))
        if not _kernel32.SetPriorityClass(handle, _PRIORITY_CLASSES[key]):
            error = ctypes.get_last_error()
            return {
                "ok": False,
                "admin": error == 5,
                "message": f"O Windows recusou alterar a prioridade de {name}: {_win_error(error)}",
            }
    finally:
        _close(handle)
    previous_key = _PRIORITY_KEYS_BY_VALUE.get(previous_value)
    return {
        "ok": True,
        "pid": target,
        "name": name,
        "previous_key": previous_key,
        "previous": _PRIORITY_LABELS.get(previous_key or "", f"0x{previous_value:X}"),
        "current_key": key,
        "current": _PRIORITY_LABELS[key],
        "message": f"Prioridade de {name} (PID {target}) alterada para {_PRIORITY_LABELS[key]}.",
    }


def open_process_location(pid: Any) -> dict[str, Any]:
    """Abre o Explorador com o executável do processo selecionado."""
    target = _coerce_pid(pid)
    if target is None:
        return {"ok": False, "message": "PID inválido."}
    path = _process_path(target)
    if not path:
        return {"ok": False, "message": f"Caminho do executável não disponível para o PID {target}."}
    if not Path(path).exists():
        return {"ok": False, "message": f"O arquivo não existe mais: {path}"}
    try:
        subprocess.Popen(["explorer", f"/select,{path}"])
    except OSError as exc:
        return {"ok": False, "message": f"Não foi possível abrir o Explorador: {exc}"}
    return {
        "ok": True,
        "path": path,
        "message": f"Abrindo a localização de {Path(path).name} no Explorador.",
    }


# ---------------------------------------------------------------------------
# Rotas da API local
# ---------------------------------------------------------------------------
def _api_list(payload: dict[str, Any]) -> dict[str, Any]:
    payload = payload or {}
    return list_processes(
        sort=str(payload.get("sort") or "ram"),
        order=str(payload.get("order") or "desc"),
        filter_text=str(payload.get("filter") or ""),
        only_heavy=bool(payload.get("only_heavy")),
        include_gpu=bool(payload.get("include_gpu")),
        limit=payload.get("limit"),
    )


def _api_kill(payload: dict[str, Any]) -> dict[str, Any]:
    payload = payload or {}
    return kill_process(payload.get("pid"), confirm=bool(payload.get("confirm")))


def _api_priority(payload: dict[str, Any]) -> dict[str, Any]:
    payload = payload or {}
    return set_priority(payload.get("pid"), payload.get("priority"))


def _api_location(payload: dict[str, Any]) -> dict[str, Any]:
    return open_process_location((payload or {}).get("pid"))


def routes() -> dict[str, Callable[..., dict[str, Any]]]:
    """Contrato do roteador: GET recebe () e POST recebe payload dict."""
    return {
        "/api/processes": list_processes,
        "/api/processes/query": _api_list,
        "/api/processes/kill": _api_kill,
        "/api/processes/priority": _api_priority,
        "/api/processes/location": _api_location,
    }


if __name__ == "__main__":
    print(json.dumps(list_processes(limit=15), ensure_ascii=False, indent=2))
