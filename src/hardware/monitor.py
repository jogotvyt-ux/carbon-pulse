"""Monitor de hardware em tempo real do Carbon Pulse (Windows, ctypes + cache).

O caminho leve não cria processos: CPU por núcleo (``NtQuerySystemInformation``),
RAM (``GlobalMemoryStatusEx``), rede (``GetIfTable2``), espaço em disco
(``GetDiskFreeSpaceEx``) e bateria (``GetSystemPowerStatus``) são lidos direto
das APIs do Windows em poucos milissegundos.

Métricas que o Windows só expõe por contadores CIM/WMI (uso da GPU, memória da
GPU, I/O de disco) vêm de um único PowerShell, no máximo a cada ``extras_ttl``
segundos. No modo leve esse PowerShell nunca roda: valores expirados viram
``None`` ("Não disponível") em vez de números velhos.

Uso da GPU é aproximado: soma do tempo ocupado dos mecanismos 3D por adaptador,
limitada a 100 (mesma semântica do Gerenciador de Tarefas).
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import threading
import time

try:
    import winreg
except ImportError:  # pragma: no cover - ambiente não Windows
    winreg = None

try:
    from .detect import classify_gpu, read_gpu_registry, run_powershell_json
except ImportError:  # execução direta: python src\hardware\monitor.py
    from detect import classify_gpu, read_gpu_registry, run_powershell_json

DEFAULT_CACHE_TTL = 0.25
DEFAULT_EXTRAS_TTL = 3.0
_BASELINE_MAX_AGE = 3.0
_BASELINE_INTERVAL = 0.1
_MIN_DELTA_INTERVAL = 0.05  # granularidade dos contadores de CPU do Windows (~15 ms)

_IS_WINDOWS = os.name == "nt"

# ---------------------------------------------------------------------------
# Estruturas e funções Win32
# ---------------------------------------------------------------------------


class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", wt.DWORD),
        ("dwMemoryLoad", wt.DWORD),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


class _SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", wt.BYTE),
        ("BatteryFlag", wt.BYTE),
        ("BatteryLifePercent", wt.BYTE),
        ("SystemStatusFlag", wt.BYTE),
        ("BatteryLifeTime", wt.DWORD),
        ("BatteryFullLifeTime", wt.DWORD),
    ]


class _SYSTEM_PROCESSOR_PERFORMANCE_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("IdleTime", ctypes.c_longlong),
        ("KernelTime", ctypes.c_longlong),
        ("UserTime", ctypes.c_longlong),
        ("DpcTime", ctypes.c_longlong),
        ("InterruptTime", ctypes.c_longlong),
        ("InterruptCount", ctypes.c_ulong),
    ]


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wt.DWORD),
        ("Data2", wt.WORD),
        ("Data3", wt.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _MIB_IF_ROW2(ctypes.Structure):
    """MIB_IF_ROW2 (netioapi.h): contadores de 64 bits por interface."""

    _fields_ = [
        ("InterfaceLuid", ctypes.c_ulonglong),
        ("InterfaceIndex", wt.DWORD),
        ("InterfaceGuid", _GUID),
        ("Alias", ctypes.c_wchar * 257),
        ("Description", ctypes.c_wchar * 257),
        ("PhysicalAddressLength", wt.ULONG),
        ("PhysicalAddress", ctypes.c_ubyte * 32),
        ("PermanentPhysicalAddress", ctypes.c_ubyte * 32),
        ("Mtu", wt.ULONG),
        ("Type", wt.ULONG),
        ("TunnelType", wt.ULONG),
        ("MediaType", wt.ULONG),
        ("PhysicalMediumType", wt.ULONG),
        ("AccessType", wt.ULONG),
        ("DirectionType", wt.ULONG),
        ("InterfaceAndOperStatusFlags", ctypes.c_ubyte),
        ("OperStatus", wt.ULONG),
        ("AdminStatus", wt.ULONG),
        ("MediaConnectState", wt.ULONG),
        ("NetworkGuid", _GUID),
        ("ConnectionType", wt.ULONG),
        ("TransmitLinkSpeed", ctypes.c_ulonglong),
        ("ReceiveLinkSpeed", ctypes.c_ulonglong),
        ("InOctets", ctypes.c_ulonglong),
        ("InUcastPkts", ctypes.c_ulonglong),
        ("InNUcastPkts", ctypes.c_ulonglong),
        ("InDiscards", ctypes.c_ulonglong),
        ("InErrors", ctypes.c_ulonglong),
        ("InUnknownProtos", ctypes.c_ulonglong),
        ("InUcastOctets", ctypes.c_ulonglong),
        ("InMulticastOctets", ctypes.c_ulonglong),
        ("InBroadcastOctets", ctypes.c_ulonglong),
        ("OutOctets", ctypes.c_ulonglong),
        ("OutUcastPkts", ctypes.c_ulonglong),
        ("OutNUcastPkts", ctypes.c_ulonglong),
        ("OutDiscards", ctypes.c_ulonglong),
        ("OutErrors", ctypes.c_ulonglong),
        ("OutUcastOctets", ctypes.c_ulonglong),
        ("OutMulticastOctets", ctypes.c_ulonglong),
        ("OutBroadcastOctets", ctypes.c_ulonglong),
        ("OutQLen", ctypes.c_ulonglong),
    ]


if _IS_WINDOWS:  # pragma: no branch
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _ntdll = ctypes.WinDLL("ntdll")
    _iphlpapi = ctypes.WinDLL("iphlpapi")

    _kernel32.GetActiveProcessorCount.argtypes = [wt.WORD]
    _kernel32.GetActiveProcessorCount.restype = wt.DWORD
    _kernel32.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(_MEMORYSTATUSEX)]
    _kernel32.GlobalMemoryStatusEx.restype = wt.BOOL
    _kernel32.GetSystemPowerStatus.argtypes = [ctypes.POINTER(_SYSTEM_POWER_STATUS)]
    _kernel32.GetSystemPowerStatus.restype = wt.BOOL
    _kernel32.GetLogicalDrives.restype = wt.DWORD
    _kernel32.GetDriveTypeW.argtypes = [wt.LPCWSTR]
    _kernel32.GetDriveTypeW.restype = wt.UINT
    _kernel32.GetDiskFreeSpaceExW.argtypes = [
        wt.LPCWSTR,
        ctypes.POINTER(ctypes.c_ulonglong),
        ctypes.POINTER(ctypes.c_ulonglong),
        ctypes.POINTER(ctypes.c_ulonglong),
    ]
    _kernel32.GetDiskFreeSpaceExW.restype = wt.BOOL
    _ntdll.NtQuerySystemInformation.argtypes = [
        wt.ULONG,
        ctypes.c_void_p,
        wt.ULONG,
        ctypes.POINTER(wt.ULONG),
    ]
    _ntdll.NtQuerySystemInformation.restype = ctypes.c_long
    _iphlpapi.GetIfTable2.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
    _iphlpapi.GetIfTable2.restype = wt.DWORD
    _iphlpapi.FreeMibTable.argtypes = [ctypes.c_void_p]
    _iphlpapi.FreeMibTable.restype = None


# ---------------------------------------------------------------------------
# Leituras rápidas (ctypes)
# ---------------------------------------------------------------------------


def _read_cpu_times() -> list[tuple[int, int]] | None:
    """Tempos (ocioso, total) por processador lógico, em unidades de 100 ns."""
    if not _IS_WINDOWS:
        return None
    count = _kernel32.GetActiveProcessorCount(0xFFFF) or os.cpu_count() or 0
    if count <= 0:
        return None
    buffer = (_SYSTEM_PROCESSOR_PERFORMANCE_INFORMATION * count)()
    returned = wt.ULONG()
    status = _ntdll.NtQuerySystemInformation(
        8,  # SystemProcessorPerformanceInformation
        ctypes.byref(buffer),
        ctypes.sizeof(buffer),
        ctypes.byref(returned),
    )
    if status != 0:
        return None
    used = min(count, returned.value // ctypes.sizeof(_SYSTEM_PROCESSOR_PERFORMANCE_INFORMATION))
    times = []
    for index in range(used):
        entry = buffer[index]
        times.append((int(entry.IdleTime), int(entry.KernelTime + entry.UserTime)))
    return times or None


def _cpu_snapshot(current, previous) -> dict:
    model = _cpu_model_name()
    if not current:
        return {
            "model": model,
            "logical_processors": None,
            "overall_percent": None,
            "per_core_percent": [],
        }
    per_core: list[float | None] = []
    busy_total = 0
    total_total = 0
    if previous and len(previous) == len(current):
        for (prev_idle, prev_total), (cur_idle, cur_total) in zip(previous, current):
            idle_delta = cur_idle - prev_idle
            total_delta = cur_total - prev_total
            if total_delta <= 0:
                per_core.append(None)
                continue
            busy = max(0, total_delta - idle_delta)
            per_core.append(round(min(1.0, busy / total_delta) * 100.0, 1))
            busy_total += busy
            total_total += total_delta
    else:
        per_core = [None] * len(current)
    overall = round(busy_total / total_total * 100.0, 1) if total_total > 0 else None
    return {
        "model": model,
        "logical_processors": len(current),
        "overall_percent": overall,
        "per_core_percent": per_core,
    }


def _read_memory() -> dict:
    if not _IS_WINDOWS:
        return {"total_bytes": None, "available_bytes": None, "used_bytes": None, "percent_used": None}
    status = _MEMORYSTATUSEX()
    status.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
    if not _kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return {"total_bytes": None, "available_bytes": None, "used_bytes": None, "percent_used": None}
    total = int(status.ullTotalPhys)
    available = int(status.ullAvailPhys)
    return {
        "total_bytes": total,
        "available_bytes": available,
        "used_bytes": total - available,
        "percent_used": float(status.dwMemoryLoad),
    }


def _if_type_name(code: int) -> str | None:
    return {6: "ethernet", 23: "ppp", 71: "wifi", 131: "tunnel"}.get(code)


def _read_net_counters() -> dict | None:
    """Contadores de bytes por interface ativa (exclui loopback e miniportos)."""
    if not _IS_WINDOWS:
        return None
    table_ptr = ctypes.c_void_p()
    if _iphlpapi.GetIfTable2(ctypes.byref(table_ptr)) != 0 or not table_ptr.value:
        return None
    try:
        # MIB_IF_TABLE2: ULONG NumEntries + padding + MIB_IF_ROW2 Table[]
        num_entries = ctypes.c_uint32.from_address(table_ptr.value).value
        rows = (_MIB_IF_ROW2 * num_entries).from_address(table_ptr.value + 8)
        interfaces: dict[int, dict] = {}
        for row in rows:
            flags = int(row.InterfaceAndOperStatusFlags)
            if flags & 0x02:  # FilterInterface: miniporto que duplica o mesmo tráfego
                continue
            if row.Type == 24:  # loopback
                continue
            if row.OperStatus != 1:  # IfOperStatusUp
                continue
            speed = int(max(row.ReceiveLinkSpeed, row.TransmitLinkSpeed))
            if speed < 1_000_000:  # descarta pseudo-interfaces (ex.: Teredo, ~1 Kbps)
                continue
            interfaces[int(row.InterfaceIndex)] = {
                "name": row.Alias or None,
                "description": row.Description or None,
                "type": _if_type_name(int(row.Type)),
                "speed_bps": speed,
                "in_octets": int(row.InOctets),
                "out_octets": int(row.OutOctets),
            }
        return interfaces or None
    finally:
        _iphlpapi.FreeMibTable(table_ptr)


def _network_snapshot(current, previous, elapsed: float) -> dict:
    if not current:
        return {"rx_bytes_per_sec": None, "tx_bytes_per_sec": None, "interfaces": []}
    has_rate = bool(previous) and elapsed > 0
    rx_total = 0.0
    tx_total = 0.0
    interfaces = []
    for index, info in current.items():
        prev = previous.get(index) if previous else None
        rx_rate = None
        tx_rate = None
        if prev and has_rate:
            rx_delta = info["in_octets"] - prev["in_octets"]
            tx_delta = info["out_octets"] - prev["out_octets"]
            if rx_delta >= 0 and tx_delta >= 0:  # negativo = contador reiniciado
                rx_rate = rx_delta / elapsed
                tx_rate = tx_delta / elapsed
                rx_total += rx_rate
                tx_total += tx_rate
        interfaces.append(
            {
                "name": info["name"],
                "description": info["description"],
                "type": info["type"],
                "speed_bps": info["speed_bps"],
                "rx_bytes_per_sec": round(rx_rate, 1) if rx_rate is not None else None,
                "tx_bytes_per_sec": round(tx_rate, 1) if tx_rate is not None else None,
            }
        )
    return {
        "rx_bytes_per_sec": round(rx_total, 1) if has_rate else None,
        "tx_bytes_per_sec": round(tx_total, 1) if has_rate else None,
        "interfaces": interfaces,
    }


def _read_volumes() -> list[dict]:
    if not _IS_WINDOWS:
        return []
    volumes = []
    mask = int(_kernel32.GetLogicalDrives())
    for index in range(26):
        if not mask & (1 << index):
            continue
        letter = chr(ord("A") + index)
        root = letter + ":\\"
        drive_type = int(_kernel32.GetDriveTypeW(root))
        if drive_type not in (2, 3):  # removível ou fixo
            continue
        free = ctypes.c_ulonglong()
        total = ctypes.c_ulonglong()
        total_free = ctypes.c_ulonglong()
        if not _kernel32.GetDiskFreeSpaceExW(
            root, ctypes.byref(free), ctypes.byref(total), ctypes.byref(total_free)
        ):
            continue
        total_bytes = int(total.value)
        free_bytes = int(free.value)
        volumes.append(
            {
                "mount": letter + ":",
                "type": "removable" if drive_type == 2 else "fixed",
                "total_bytes": total_bytes,
                "free_bytes": free_bytes,
                "used_percent": round((total_bytes - free_bytes) / total_bytes * 100, 1)
                if total_bytes
                else None,
            }
        )
    return volumes


def _read_battery() -> dict:
    empty = {
        "present": None,
        "charge_percent": None,
        "ac_online": None,
        "charging": None,
        "seconds_left": None,
    }
    if not _IS_WINDOWS:
        return empty
    status = _SYSTEM_POWER_STATUS()
    if not _kernel32.GetSystemPowerStatus(ctypes.byref(status)):
        return empty
    flags = int(status.BatteryFlag)
    known_flags = flags != 255
    return {
        "present": (not flags & 128) if known_flags else None,
        "charge_percent": int(status.BatteryLifePercent)
        if status.BatteryLifePercent != 255
        else None,
        "ac_online": {0: False, 1: True}.get(int(status.ACLineStatus)),
        "charging": bool(flags & 8) if known_flags else None,
        "seconds_left": int(status.BatteryLifeTime)
        if status.BatteryLifeTime != 0xFFFFFFFF
        else None,
    }


_CPU_MODEL_CACHE: tuple[str | None, float] | None = None


def _cpu_model_name() -> str | None:
    global _CPU_MODEL_CACHE
    now = time.monotonic()
    if _CPU_MODEL_CACHE is not None and now - _CPU_MODEL_CACHE[1] < 60.0:
        return _CPU_MODEL_CACHE[0]
    model = None
    if winreg is not None:
        try:
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
            ) as key:
                model = str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip() or None
        except OSError:
            model = None
    _CPU_MODEL_CACHE = (model, now)
    return model


# ---------------------------------------------------------------------------
# Extras via um único PowerShell (GPU e I/O de disco), com cache
# ---------------------------------------------------------------------------

_EXTRAS_SCRIPT = r"""
$ErrorActionPreference = 'SilentlyContinue'
$out = [ordered]@{
  gpu_utilization_percent = $null
  gpu_memory_used_bytes = $null
  disk_io = $null
}
try {
  $eng = @(Get-CimInstance -ClassName Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine -ErrorAction Stop |
    Where-Object { $_.Name -match 'engtype_3D' })
  if ($eng.Count -gt 0) {
    $groups = $eng | Group-Object {
      $m = [regex]::Match($_.Name, 'luid_0x[0-9A-Fa-f]+_0x[0-9A-Fa-f]+_phys_\d+')
      if ($m.Success) { $m.Value } else { 'unknown' }
    }
    $sums = @()
    foreach ($g in $groups) {
      $sums += [double](($g.Group | Measure-Object -Property UtilizationPercentage -Sum).Sum)
    }
    $max = ($sums | Measure-Object -Maximum).Maximum
    if ($null -ne $max) {
      if ($max -gt 100) { $max = 100 }
      $out.gpu_utilization_percent = [math]::Round($max, 1)
    }
  }
} catch {}
try {
  $maxMem = $null
  foreach ($m in @(Get-CimInstance -ClassName Win32_PerfFormattedData_GPUPerformanceCounters_GPUAdapterMemory -ErrorAction Stop)) {
    $v = [long]$m.DedicatedUsage + [long]$m.SharedUsage
    if ($null -eq $maxMem -or $v -gt $maxMem) { $maxMem = $v }
  }
  $out.gpu_memory_used_bytes = $maxMem
} catch {}
try {
  $d = Get-CimInstance -ClassName Win32_PerfFormattedData_PerfDisk_PhysicalDisk -ErrorAction Stop |
    Where-Object { $_.Name -eq '_Total' } | Select-Object -First 1
  if ($d) {
    $out.disk_io = [ordered]@{
      bytes_per_sec = [long]$d.DiskBytesPerSec
      read_bytes_per_sec = [long]$d.DiskReadBytesPerSec
      write_bytes_per_sec = [long]$d.DiskWriteBytesPerSec
      percent_idle = [int]$d.PercentIdleTime
      queue_length = [double]$d.AvgDiskQueueLength
    }
  }
} catch {}
$json = $out | ConvertTo-Json -Depth 5 -Compress
[Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($json))
"""


class HardwareMonitor:
    """Coletor com estado (deltas) e cache curto para leituras em tempo real."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cpu_prev = None
        self._net_prev = None
        self._prev_ts = 0.0
        self._extras: dict | None = None
        self._extras_ts = 0.0
        self._gpu_static: list[dict] | None = None
        self._gpu_static_ts = 0.0
        self._last: dict | None = None
        self._last_ts = 0.0

    # -- auxiliares ---------------------------------------------------------

    def _gpu_static_info(self) -> list[dict]:
        now = time.monotonic()
        if self._gpu_static is not None and now - self._gpu_static_ts < 60.0:
            return self._gpu_static
        self._gpu_static = read_gpu_registry()
        self._gpu_static_ts = now
        return self._gpu_static

    def _extras_for(self, light: bool, ttl: float) -> dict | None:
        now = time.monotonic()
        if self._extras is not None and now - self._extras_ts < ttl:
            return self._extras
        if light:
            return None
        try:
            data = run_powershell_json(_EXTRAS_SCRIPT, timeout=20)
        except RuntimeError:
            data = {}
        self._extras = data if isinstance(data, dict) else {}
        self._extras_ts = time.monotonic()
        return self._extras or None

    def _gpu_snapshot(self, extras: dict | None) -> dict:
        adapters = []
        for entry in self._gpu_static_info():
            name = entry.get("name")
            adapters.append(
                {
                    "name": name,
                    "type": classify_gpu(name),
                    "vram_total_bytes": entry.get("vram_bytes"),
                }
            )
        return {
            "adapters": adapters,
            "utilization_percent": (extras or {}).get("gpu_utilization_percent"),
            "vram_used_bytes": (extras or {}).get("gpu_memory_used_bytes"),
        }

    # -- API ----------------------------------------------------------------

    def sample(
        self,
        light: bool = True,
        cache_ttl: float = DEFAULT_CACHE_TTL,
        extras_ttl: float = DEFAULT_EXTRAS_TTL,
    ) -> dict:
        """Tira uma amostra do PC.

        ``light=True`` nunca dispara PowerShell: métricas caras vêm do cache (se
        recentes) ou ``None``. ``light=False`` atualiza GPU/I-O quando o cache
        expirou.
        """
        if not _IS_WINDOWS:
            return {"ok": False, "message": "O monitor de hardware está disponível apenas no Windows."}
        with self._lock:
            now = time.monotonic()
            cache_valid = (
                self._last is not None
                and (now - self._last_ts) < cache_ttl
                # um instantâneo leve não serve para uma chamada completa
                and not (not light and self._last.get("light"))
            )
            if cache_valid:
                return self._last

            # Primeira leitura (ou muito tempo parado): cria uma base curta para
            # que CPU e rede já retornem valores reais desta chamada.
            if self._cpu_prev is None or (now - self._prev_ts) > _BASELINE_MAX_AGE:
                self._cpu_prev = _read_cpu_times()
                self._net_prev = _read_net_counters()
                self._prev_ts = time.monotonic()
                time.sleep(_BASELINE_INTERVAL)

            cpu_current = _read_cpu_times()
            net_current = _read_net_counters()
            now = time.monotonic()
            elapsed = max(now - self._prev_ts, 1e-6)

            cpu = _cpu_snapshot(cpu_current, self._cpu_prev)
            network = _network_snapshot(net_current, self._net_prev, elapsed)
            if elapsed >= _MIN_DELTA_INTERVAL:
                # Janela curta demais só mostraria zeros: mantém a base antiga e
                # acumula até ter um intervalo confiável.
                self._cpu_prev = cpu_current
                self._net_prev = net_current
                self._prev_ts = now

            extras = self._extras_for(light, extras_ttl)
            snapshot = {
                "ok": True,
                "timestamp": time.time(),
                "light": bool(light),
                "cpu": cpu,
                "memory": _read_memory(),
                "gpu": self._gpu_snapshot(extras),
                "network": network,
                "disk": {
                    "volumes": _read_volumes(),
                    "io": (extras or {}).get("disk_io"),
                },
                "battery": _read_battery(),
            }
            self._last = snapshot
            self._last_ts = time.monotonic()
            return snapshot


_MONITOR = HardwareMonitor()


def sample(
    light: bool = True,
    cache_ttl: float = DEFAULT_CACHE_TTL,
    extras_ttl: float = DEFAULT_EXTRAS_TTL,
) -> dict:
    """Amostra única usando o monitor compartilhado (atalho do módulo)."""
    return _MONITOR.sample(light=light, cache_ttl=cache_ttl, extras_ttl=extras_ttl)


def get_monitor(payload: dict | None = None) -> dict:
    """Endpoint do monitor: ``payload`` aceita ``{"light": bool}`` (padrão leve)."""
    payload = payload or {}
    light = payload.get("light", True)
    return _MONITOR.sample(light=bool(light))


def routes() -> dict:
    """Rotas HTTP do módulo, integradas pelo roteador em ``src/server_http.py``."""
    return {"/api/hardware/monitor": get_monitor}


if __name__ == "__main__":  # pragma: no cover - uso manual
    import json

    print(json.dumps(sample(light=True), ensure_ascii=False, indent=2))
