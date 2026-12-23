"""Limpeza de memória RAM do Carbon Pulse (Windows).

O que este módulo faz
--------------------
- Lê a memória real do sistema com ``GlobalMemoryStatusEx`` (API documentada):
  RAM total, usada e disponível, carga em %, commit usado/limite.
- Complementa com ``GetPerformanceInfo`` (cache do sistema, tamanho de página)
  e, quando o Windows permite, com ``NtQuerySystemInformation`` para mostrar
  standby/modified ("Não disponível" quando não for legível).
- Limpa o working set de processos comuns com ``EmptyWorkingSet``, pulando
  SEMPRE processos críticos, o próprio Carbon Pulse e qualquer processo cujo
  nome não possa ser identificado.
- Ajusta o cache de arquivos do sistema com ``SetSystemFileCacheSize``
  (documentada), guardando e restaurando os limites originais.

Modos
-----
- ``inteligente``: só age quando o uso de RAM passa do limite configurado.
- ``avancado``: limpeza normal + standby list via ``NtSetSystemInformation``.
  Essa API NÃO é documentada pela Microsoft; exige confirmação explícita e
  o usuário recebe um aviso claro. A parte não documentada fica isolada na
  seção "API NÃO DOCUMENTADA" deste arquivo.
- ``automatico``: respeita a configuração (ativo, limite de RAM, intervalo
  mínimo e janela de horário) antes de agir.

Nenhum modo promete "liberar toda a RAM": o antes/depois é medido de verdade,
a diferença real é devolvida e, quando não há ganho, o usuário é avisado.

Dependências
------------
Usa ``src/core/paths.py`` e ``src/core/db.py`` (A1) quando existem, com
fallback local simples (SQLite em ``data/carbonpulse.db``) caso ainda não
tenham sido criados. Nada de biblioteca de terceiros: só a stdlib e ctypes.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import importlib
import json
import os
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

MODULE_VERSION = "0.1"
IS_WINDOWS = os.name == "nt"

# ---------------------------------------------------------------------------
# Dependências do A1 (paths.py / db.py) com fallback local seguro
# ---------------------------------------------------------------------------


def _import_core(name: str):
    """Importa ``src.core.<name>`` ou ``core.<name>`` se algum existir."""
    for candidate in (f"src.core.{name}", f"core.{name}"):
        try:
            return importlib.import_module(candidate)
        except Exception:
            continue
    return None


_paths = _import_core("paths")
_db = _import_core("db")

if _paths is not None and getattr(_paths, "BASE", None):
    BASE = Path(_paths.BASE)
    DB_FILE = Path(getattr(_paths, "DB_FILE", BASE / "data" / "carbonpulse.db"))
else:  # fallback: raiz do projeto é dois níveis acima de src/memory
    BASE = Path(__file__).resolve().parents[2]
    DB_FILE = BASE / "data" / "carbonpulse.db"

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

# Lista inegociável do CONTRACT.md + pseudo-processos do núcleo + segurança.
CRITICAL_PROCESS_NAMES = frozenset(
    {
        "csrss.exe",
        "winlogon.exe",
        "wininit.exe",
        "services.exe",
        "lsass.exe",
        "smss.exe",
        "fontdrvhost.exe",
        "dwm.exe",
        "audiodg.exe",
        "system",
        "registry",
        "memory compression",
        "secure system",
        "msmpeng.exe",  # Microsoft Defender
        "securityhealthservice.exe",
        "sgrmbroker.exe",
        "carbonpulse.exe",  # o próprio app, nunca limpar a si mesmo
        "carbon-pulse.exe",
    }
)

MODE_SMART = "inteligente"
MODE_ADVANCED = "avancado"
MODE_AUTO = "automatico"
MODES = (MODE_SMART, MODE_ADVANCED, MODE_AUTO)

ADVANCED_WARNING = (
    "Modo avançado: além da limpeza normal, usa NtSetSystemInformation "
    "(SystemMemoryListInformation) para esvaziar a standby list. Essa API "
    "NÃO é documentada pela Microsoft: pode mudar sem aviso e forçar o "
    "recarregamento de páginas do disco. Use com consciência e só quando "
    "houver necessidade real."
)

DEFAULT_CONFIG = {
    "enabled": False,
    "threshold_percent": 80,
    "interval_min": 30,
    "window_start": "00:00",
    "window_end": "23:59",
}

CONFIG_SETTING_KEY = "ram_auto_config"
LAST_RUN_SETTING_KEY = "ram_auto_last"

HISTORY_SCHEMA = """CREATE TABLE IF NOT EXISTS ram_cleanups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    mode TEXT NOT NULL,
    before_available_mb REAL,
    after_available_mb REAL,
    freed_mb REAL,
    processes_trimmed INTEGER,
    cache_cleared INTEGER,
    standby_purged INTEGER,
    admin INTEGER,
    detail TEXT
)"""

# ---------------------------------------------------------------------------
# Win32 documentado: estruturas e protótipos (ctypes)
# ---------------------------------------------------------------------------

if IS_WINDOWS:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    ntdll = ctypes.WinDLL("ntdll")
else:  # mantém o módulo importável fora do Windows (testes/CI)
    kernel32 = psapi = advapi32 = ntdll = None


class MEMORYSTATUSEX(ctypes.Structure):
    """Estrutura de ``GlobalMemoryStatusEx`` (documentada)."""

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


class PERFORMANCE_INFORMATION(ctypes.Structure):
    """Estrutura de ``GetPerformanceInfo`` (psapi, documentada)."""

    _fields_ = [
        ("cb", wt.DWORD),
        ("CommitTotal", ctypes.c_size_t),
        ("CommitLimit", ctypes.c_size_t),
        ("CommitPeak", ctypes.c_size_t),
        ("PhysicalTotal", ctypes.c_size_t),
        ("PhysicalAvailable", ctypes.c_size_t),
        ("SystemCache", ctypes.c_size_t),
        ("KernelTotal", ctypes.c_size_t),
        ("KernelPaged", ctypes.c_size_t),
        ("KernelNonpaged", ctypes.c_size_t),
        ("PageSize", ctypes.c_size_t),
        ("HandleCount", wt.DWORD),
        ("ProcessCount", wt.DWORD),
        ("ThreadCount", wt.DWORD),
    ]


class SYSTEM_INFO(ctypes.Structure):
    """Estrutura de ``GetSystemInfo`` (documentada) - só o tamanho de página."""

    _fields_ = [
        ("wProcessorArchitecture", wt.WORD),
        ("wReserved", wt.WORD),
        ("dwPageSize", wt.DWORD),
        ("lpMinimumApplicationAddress", wt.LPVOID),
        ("lpMaximumApplicationAddress", wt.LPVOID),
        ("dwActiveProcessorMask", ctypes.c_size_t),
        ("dwNumberOfProcessors", wt.DWORD),
        ("dwProcessorType", wt.DWORD),
        ("dwAllocationGranularity", wt.DWORD),
        ("wProcessorLevel", wt.WORD),
        ("wProcessorRevision", wt.WORD),
    ]


class LUID(ctypes.Structure):
    _fields_ = [("LowPart", wt.DWORD), ("HighPart", wt.LONG)]


class LUID_AND_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Luid", LUID), ("Attributes", wt.DWORD)]


class TOKEN_PRIVILEGES(ctypes.Structure):
    _fields_ = [("PrivilegeCount", wt.DWORD), ("Privileges", LUID_AND_ATTRIBUTES * 1)]


TOKEN_ADJUST_PRIVILEGES = 0x0020
TOKEN_QUERY = 0x0008
SE_PRIVILEGE_ENABLED = 0x0002

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_SET_QUOTA = 0x0100

if IS_WINDOWS:
    kernel32.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(MEMORYSTATUSEX)]
    kernel32.GlobalMemoryStatusEx.restype = wt.BOOL

    kernel32.GetSystemInfo.argtypes = [ctypes.POINTER(SYSTEM_INFO)]
    kernel32.GetSystemInfo.restype = None

    kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    kernel32.OpenProcess.restype = wt.HANDLE

    kernel32.CloseHandle.argtypes = [wt.HANDLE]
    kernel32.CloseHandle.restype = wt.BOOL

    kernel32.QueryFullProcessImageNameW.argtypes = [
        wt.HANDLE,
        wt.DWORD,
        wt.LPWSTR,
        ctypes.POINTER(wt.DWORD),
    ]
    kernel32.QueryFullProcessImageNameW.restype = wt.BOOL

    kernel32.GetCurrentProcess.argtypes = []
    kernel32.GetCurrentProcess.restype = wt.HANDLE

    psapi.GetPerformanceInfo.argtypes = [ctypes.POINTER(PERFORMANCE_INFORMATION), wt.DWORD]
    psapi.GetPerformanceInfo.restype = wt.BOOL

    psapi.EnumProcesses.argtypes = [ctypes.POINTER(wt.DWORD), wt.DWORD, ctypes.POINTER(wt.DWORD)]
    psapi.EnumProcesses.restype = wt.BOOL

    # EmptyWorkingSet mora na psapi; em versões novas o kernel32 expõe
    # K32EmptyWorkingSet com a mesma função.
    _empty_working_set = getattr(psapi, "EmptyWorkingSet", None)
    if _empty_working_set is None:
        _empty_working_set = getattr(kernel32, "K32EmptyWorkingSet", None)
    if _empty_working_set is not None:
        _empty_working_set.argtypes = [wt.HANDLE]
        _empty_working_set.restype = wt.BOOL

    kernel32.GetSystemFileCacheSize.argtypes = [
        ctypes.POINTER(ctypes.c_size_t),
        ctypes.POINTER(ctypes.c_size_t),
        ctypes.POINTER(wt.DWORD),
    ]
    kernel32.GetSystemFileCacheSize.restype = wt.BOOL

    kernel32.SetSystemFileCacheSize.argtypes = [ctypes.c_size_t, ctypes.c_size_t, wt.DWORD]
    kernel32.SetSystemFileCacheSize.restype = wt.BOOL

    advapi32.OpenProcessToken.argtypes = [wt.HANDLE, wt.DWORD, ctypes.POINTER(wt.HANDLE)]
    advapi32.OpenProcessToken.restype = wt.BOOL

    advapi32.LookupPrivilegeValueW.argtypes = [wt.LPCWSTR, wt.LPCWSTR, ctypes.POINTER(LUID)]
    advapi32.LookupPrivilegeValueW.restype = wt.BOOL

    advapi32.AdjustTokenPrivileges.argtypes = [
        wt.HANDLE,
        wt.BOOL,
        ctypes.POINTER(TOKEN_PRIVILEGES),
        wt.DWORD,
        wt.LPVOID,
        wt.LPVOID,
    ]
    advapi32.AdjustTokenPrivileges.restype = wt.BOOL

    # NtQuerySystemInformation/NtSetSystemInformation são usadas apenas para
    # a standby list (seção "API NÃO DOCUMENTADA" mais abaixo). Os protótipos
    # seguem o formato interno do NT: (classe, buffer, tamanho, [retorno]).
    ntdll.NtQuerySystemInformation.argtypes = [
        wt.ULONG,
        wt.LPVOID,
        wt.ULONG,
        ctypes.POINTER(wt.ULONG),
    ]
    ntdll.NtQuerySystemInformation.restype = ctypes.c_long

    ntdll.NtSetSystemInformation.argtypes = [wt.ULONG, wt.LPVOID, wt.ULONG]
    ntdll.NtSetSystemInformation.restype = ctypes.c_long

NON_WINDOWS_RESULT = {
    "ok": False,
    "message": "Este módulo só funciona no Windows.",
}

# ---------------------------------------------------------------------------
# Utilidades gerais
# ---------------------------------------------------------------------------


def _mb(bytes_value: float) -> float:
    """Converte bytes para MB com uma casa decimal."""
    return round(float(bytes_value) / (1024 * 1024), 1)


def _page_size() -> int:
    """Tamanho de página do sistema (4096 por padrão)."""
    if not IS_WINDOWS:
        return 4096
    try:
        info = SYSTEM_INFO()
        kernel32.GetSystemInfo(ctypes.byref(info))
        if info.dwPageSize:
            return int(info.dwPageSize)
    except Exception:
        pass
    return 4096


def is_admin() -> bool:
    """True quando o processo pode elevar ações que exigem administrador."""
    if not IS_WINDOWS:
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _enable_privilege(name: str) -> bool:
    """Habilita um privilégio no token atual (documentado).

    Retorna False quando o processo não possui o privilégio - nesse caso a
    ação protegida falharia de qualquer forma e é melhor informar o motivo.
    """
    if not IS_WINDOWS:
        return False
    token = wt.HANDLE()
    current = kernel32.GetCurrentProcess()
    if not advapi32.OpenProcessToken(
        current, TOKEN_ADJUST_PRIVILEGES | TOKEN_QUERY, ctypes.byref(token)
    ):
        return False
    try:
        luid = LUID()
        if not advapi32.LookupPrivilegeValueW(None, name, ctypes.byref(luid)):
            return False
        privileges = TOKEN_PRIVILEGES()
        privileges.PrivilegeCount = 1
        privileges.Privileges[0].Luid = luid
        privileges.Privileges[0].Attributes = SE_PRIVILEGE_ENABLED
        if not advapi32.AdjustTokenPrivileges(
            token, False, ctypes.byref(privileges), 0, None, None
        ):
            return False
        # ERROR_NOT_ALL_ASSIGNED (1300) = privilégio ausente no token.
        return ctypes.get_last_error() == 0
    finally:
        kernel32.CloseHandle(token)


# ---------------------------------------------------------------------------
# Leitura de memória (GlobalMemoryStatusEx + GetPerformanceInfo)
# ---------------------------------------------------------------------------


def _performance_info() -> PERFORMANCE_INFORMATION | None:
    """Retorna a estrutura de ``GetPerformanceInfo`` ou None se falhar."""
    if not IS_WINDOWS:
        return None
    info = PERFORMANCE_INFORMATION()
    info.cb = ctypes.sizeof(info)
    try:
        if psapi.GetPerformanceInfo(ctypes.byref(info), info.cb):
            return info
    except Exception:
        pass
    return None


def mem_info() -> dict:
    """Fotografia real da memória do sistema, em MB.

    Usa ``GlobalMemoryStatusEx`` para total/usada/disponível e commit; o cache
    vem de ``GetPerformanceInfo`` e standby/modified de ``NtQuerySystemInformation``
    quando o sistema responde algo plausível. Nunca inventa números: o que
    não for legível vira ``None`` (a UI mostra "Não disponível").
    """
    if not IS_WINDOWS:
        return dict(NON_WINDOWS_RESULT)

    status = MEMORYSTATUSEX()
    status.dwLength = ctypes.sizeof(status)
    if not kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        error = ctypes.get_last_error()
        return {"ok": False, "message": f"GlobalMemoryStatusEx falhou (erro {error})."}

    total = status.ullTotalPhys
    available = status.ullAvailPhys
    commit_limit = status.ullTotalPageFile
    commit_available = status.ullAvailPageFile

    perf = _performance_info()
    cache_mb = None
    if perf is not None and perf.PageSize:
        cache_mb = _mb(perf.SystemCache * perf.PageSize)
        # GetPerformanceInfo é mais preciso para commit quando disponível.
        commit_used = perf.CommitTotal * perf.PageSize
        commit_limit = perf.CommitLimit * perf.PageSize
    else:
        commit_used = commit_limit - commit_available

    lists = _query_memory_lists()

    return {
        "ok": True,
        "total_mb": _mb(total),
        "used_mb": _mb(total - available),
        "available_mb": _mb(available),
        "load_percent": int(status.dwMemoryLoad),
        "commit_used_mb": _mb(commit_used),
        "commit_limit_mb": _mb(commit_limit),
        "cache_mb": cache_mb,
        "standby_mb": lists["standby_mb"] if lists else None,
        "modified_mb": lists["modified_mb"] if lists else None,
        "page_size": _page_size(),
    }


# ---------------------------------------------------------------------------
# Processos: enumerar, identificar e limpar working set
# ---------------------------------------------------------------------------


def _iter_pids() -> list[int]:
    """Lista os PIDs vivos via ``EnumProcesses`` (documentada)."""
    if not IS_WINDOWS:
        return []
    capacity = 4096
    while True:
        buffer = (wt.DWORD * capacity)()
        needed = wt.DWORD()
        if not psapi.EnumProcesses(buffer, ctypes.sizeof(buffer), ctypes.byref(needed)):
            return []
        count = needed.value // ctypes.sizeof(wt.DWORD)
        if count < capacity:
            return [int(pid) for pid in buffer[:count]]
        capacity *= 2  # lista cresceu entre as chamadas: tenta de novo


def _process_name(pid: int) -> str | None:
    """Nome do executável do processo, ou None se não for acessível."""
    if not IS_WINDOWS:
        return None
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        size = wt.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(1024)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return os.path.basename(buffer.value) or None
        return None
    finally:
        kernel32.CloseHandle(handle)


def is_protected_process(name: str | None, pid: int | None = None) -> bool:
    """True quando o processo NUNCA pode ser tocado pela limpeza.

    Protege a lista crítica do contrato, o próprio app (PID atual) e
    processos sem nome identificável (não dá para garantir que são seguros).
    """
    if pid is not None:
        if pid in (0, 4) or pid == os.getpid():
            return True
    if not name:
        return True
    return name.strip().lower() in CRITICAL_PROCESS_NAMES


def list_trim_targets() -> list[dict]:
    """Lista (sem limpar nada) os processos que a limpeza poderia ajustar.

    Útil para a UI e para os testes verificarem a barreira de segurança.
    """
    targets = []
    for pid in _iter_pids():
        name = _process_name(pid)
        if is_protected_process(name, pid):
            continue
        targets.append({"pid": pid, "name": name})
    return targets


def trim_processes(dry_run: bool = False) -> dict:
    """Chama ``EmptyWorkingSet`` em cada processo não protegido.

    ``EmptyWorkingSet`` pede o working set do processo de volta ao sistema
    (as páginas voltam sob demanda, não há perda de dados). Processos que não
    podem ser abertos são contados como falha, nunca como sucesso.
    """
    if not IS_WINDOWS:
        return {"ok": False, "message": NON_WINDOWS_RESULT["message"], "trimmed": 0, "skipped": 0, "failed": 0}
    if _empty_working_set is None:
        return {"ok": False, "message": "EmptyWorkingSet indisponível neste sistema.", "trimmed": 0, "skipped": 0, "failed": 0}

    trimmed = 0
    skipped = 0
    failed = 0
    targets = []
    for pid in _iter_pids():
        name = _process_name(pid)
        if is_protected_process(name, pid):
            skipped += 1
            continue
        if dry_run:
            targets.append({"pid": pid, "name": name})
            trimmed += 1
            continue
        handle = kernel32.OpenProcess(
            PROCESS_QUERY_INFORMATION | PROCESS_SET_QUOTA, False, pid
        )
        if not handle:
            failed += 1
            continue
        try:
            if _empty_working_set(handle):
                trimmed += 1
            else:
                failed += 1
        finally:
            kernel32.CloseHandle(handle)

    result = {"ok": True, "trimmed": trimmed, "skipped": skipped, "failed": failed}
    if dry_run:
        result["targets"] = targets
    return result


# ---------------------------------------------------------------------------
# Cache de arquivos do sistema (SetSystemFileCacheSize - documentada)
# ---------------------------------------------------------------------------


def clear_file_cache() -> dict:
    """Reduz o cache de arquivos do sistema e restaura os limites originais.

    ``SetSystemFileCacheSize`` define o mínimo/máximo do working set do cache.
    Guardamos os valores atuais com ``GetSystemFileCacheSize``, pedimos o
    mínimo temporário e restauramos em seguida - reversível e sem apagar
    nada do disco. Exige administrador (privilégio SeIncreaseQuotaPrivilege).
    """
    if not IS_WINDOWS:
        return {"ok": False, "cleared": False, "requires_admin": False, "message": NON_WINDOWS_RESULT["message"]}
    if not is_admin():
        return {
            "ok": False,
            "cleared": False,
            "requires_admin": True,
            "message": "Limpar o cache do sistema exige administrador.",
        }

    minimum = ctypes.c_size_t()
    maximum = ctypes.c_size_t()
    flags = wt.DWORD()
    if not kernel32.GetSystemFileCacheSize(
        ctypes.byref(minimum), ctypes.byref(maximum), ctypes.byref(flags)
    ):
        return {
            "ok": False,
            "cleared": False,
            "requires_admin": False,
            "message": f"GetSystemFileCacheSize falhou (erro {ctypes.get_last_error()}).",
        }

    saved = (minimum.value, maximum.value, flags.value)
    if not _enable_privilege("SeIncreaseQuotaPrivilege"):
        return {
            "ok": False,
            "cleared": False,
            "requires_admin": True,
            "message": "Privilégio SeIncreaseQuotaPrivilege indisponível.",
        }

    cleared = False
    try:
        # Mínimo 0 permite ao sistema descartar o cache ocioso; o máximo é
        # mantido pequeno mas válido durante a operação e restaurado depois.
        if kernel32.SetSystemFileCacheSize(0, 0, 0):
            cleared = True
        else:
            error = ctypes.get_last_error()
            return {
                "ok": False,
                "cleared": False,
                "requires_admin": False,
                "message": f"SetSystemFileCacheSize falhou (erro {error}).",
            }
    finally:
        kernel32.SetSystemFileCacheSize(saved[0], saved[1], saved[2])

    return {
        "ok": True,
        "cleared": cleared,
        "requires_admin": False,
        "message": "Cache de arquivos do sistema reduzido." if cleared else "Cache não foi alterado.",
        "saved_limits": {"min": saved[0], "max": saved[1], "flags": saved[2]},
    }


# ---------------------------------------------------------------------------
# API NÃO DOCUMENTADA: standby list via NtSetSystemInformation
# ---------------------------------------------------------------------------
# Tudo que depende da API interna do NT fica nesta seção. A Microsoft não
# documenta estas classes/constantes: os valores abaixo vêm do comportamento
# observado do Windows (engenharia reversa pública) e podem mudar entre
# versões. Por isso: somente no modo "avancado", com confirmação explícita e
# aviso ao usuário; qualquer falha é reportada, nunca escondida.
#
# SystemMemoryListInformation = 80:
#   - para consultar as listas: NtQuerySystemInformation com o buffer
#     SYSTEM_MEMORY_LIST_INFO preenchido pelo núcleo;
#   - para limpar: NtSetSystemInformation recebendo um ULONG de comando,
#     onde 4 = esvaziar a standby list.

SYSTEM_MEMORY_LIST_INFORMATION = 80
MEMORY_PURGE_STANDBY_LIST = 4


class SYSTEM_MEMORY_LIST_INFO(ctypes.Structure):
    """Layout interno retornado pela classe 80 (não documentado)."""

    _fields_ = [
        ("ZeroPageCount", ctypes.c_size_t),
        ("FreePageCount", ctypes.c_size_t),
        ("ModifiedPageCount", ctypes.c_size_t),
        ("ModifiedNoWritePageCount", ctypes.c_size_t),
        ("BadPageCount", ctypes.c_size_t),
        ("PageCountByPriority", ctypes.c_size_t * 8),
        ("RepurposedPagesByPriority", ctypes.c_size_t * 8),
        ("ModifiedPageCountPageFile", ctypes.c_size_t),
    ]


def _query_memory_lists() -> dict | None:
    """Lê standby/modified; devolve None quando o resultado não é confiável.

    O núcleo pode não suportar essa consulta; nesse caso (status != 0) ou se
    os números não fizerem sentido (mais páginas do que a RAM física), nada
    é exibido - melhor "Não disponível" do que número inventado.
    """
    if not IS_WINDOWS or ntdll is None:
        return None
    buffer = SYSTEM_MEMORY_LIST_INFO()
    returned = wt.ULONG()
    status = ntdll.NtQuerySystemInformation(
        SYSTEM_MEMORY_LIST_INFORMATION,
        ctypes.byref(buffer),
        ctypes.sizeof(buffer),
        ctypes.byref(returned),
    )
    if status != 0 or returned.value == 0:
        return None

    page_size = _page_size()
    total_pages = (
        sum(buffer.PageCountByPriority)
        + buffer.ModifiedPageCount
        + buffer.ModifiedNoWritePageCount
        + buffer.FreePageCount
        + buffer.ZeroPageCount
    )
    info = mem_info_without_lists()
    total_phys = (info.get("total_mb") or 0) * 1024 * 1024
    if total_phys and total_pages * page_size > total_phys * 2:
        return None  # resultado implausível: descarta

    # Cada campo só é exposto se o núcleo escreveu até ele.
    size_t = ctypes.sizeof(ctypes.c_size_t)
    modified = None
    if returned.value >= 5 * size_t:
        modified = _mb((buffer.ModifiedPageCount + buffer.ModifiedNoWritePageCount) * page_size)
    standby = None
    if returned.value >= 13 * size_t:
        standby = _mb(sum(buffer.PageCountByPriority) * page_size)

    if standby is None and modified is None:
        return None
    return {"standby_mb": standby, "modified_mb": modified}


def mem_info_without_lists() -> dict:
    """Igual a ``mem_info`` mas sem consultar as listas (evita recursão)."""
    if not IS_WINDOWS:
        return dict(NON_WINDOWS_RESULT)
    status = MEMORYSTATUSEX()
    status.dwLength = ctypes.sizeof(status)
    if not kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return {"ok": False, "message": "GlobalMemoryStatusEx falhou."}
    return {
        "ok": True,
        "total_mb": _mb(status.ullTotalPhys),
        "used_mb": _mb(status.ullTotalPhys - status.ullAvailPhys),
        "available_mb": _mb(status.ullAvailPhys),
        "load_percent": int(status.dwMemoryLoad),
    }


def purge_standby_list() -> dict:
    """Esvazia a standby list (API não documentada, só no modo avançado).

    Exige administrador e o privilégio SeProfileSingleProcessPrivilege.
    Retorna o status NT real: nada de "ok" quando o núcleo recusou.
    """
    if not IS_WINDOWS:
        return {"ok": False, "purged": False, "requires_admin": False, "message": NON_WINDOWS_RESULT["message"]}
    if not is_admin():
        return {
            "ok": False,
            "purged": False,
            "requires_admin": True,
            "message": "A standby list só pode ser limpa como administrador.",
        }
    if not _enable_privilege("SeProfileSingleProcessPrivilege"):
        return {
            "ok": False,
            "purged": False,
            "requires_admin": True,
            "message": "Privilégio SeProfileSingleProcessPrivilege indisponível.",
        }

    command = wt.ULONG(MEMORY_PURGE_STANDBY_LIST)
    status = ntdll.NtSetSystemInformation(
        SYSTEM_MEMORY_LIST_INFORMATION, ctypes.byref(command), ctypes.sizeof(command)
    )
    ok = status == 0
    return {
        "ok": ok,
        "purged": ok,
        "requires_admin": False,
        "ntstatus": f"0x{status & 0xFFFFFFFF:08X}",
        "message": "Standby list esvaziada (API não documentada)."
        if ok
        else f"O núcleo recusou a limpeza da standby list (NTSTATUS 0x{status & 0xFFFFFFFF:08X}).",
    }


# ---------------------------------------------------------------------------
# Configuração e persistência (db.py do A1 ou fallback SQLite local)
# ---------------------------------------------------------------------------


def _fallback_conn() -> sqlite3.Connection:
    """Conexão SQLite de fallback no banco padrão do projeto."""
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_FILE), timeout=5)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS ram_settings (key TEXT PRIMARY KEY, value TEXT)"
    )
    conn.execute(HISTORY_SCHEMA)
    return conn


def _get_setting(key: str, default=None):
    """Lê uma configuração via db.py (A1) ou pelo fallback local."""
    if _db is not None and hasattr(_db, "get_setting"):
        try:
            return _db.get_setting(key, default)
        except Exception:
            pass
    try:
        with closing(_fallback_conn()) as conn:
            row = conn.execute("SELECT value FROM ram_settings WHERE key = ?", (key,)).fetchone()
        if row is not None:
            return json.loads(row[0])
    except Exception:
        pass
    return default


def _set_setting(key: str, value) -> bool:
    """Grava uma configuração via db.py (A1) ou pelo fallback local."""
    if _db is not None and hasattr(_db, "set_setting"):
        try:
            _db.set_setting(key, value)
            return True
        except Exception:
            pass
    try:
        with closing(_fallback_conn()) as conn:
            conn.execute(
                "INSERT INTO ram_settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, json.dumps(value)),
            )
            conn.commit()
        return True
    except Exception:
        return False


def _hhmm_to_minutes(text: str) -> int | None:
    """Converte "HH:MM" em minutos desde a meia-noite (None se inválido)."""
    try:
        hours, minutes = str(text).strip().split(":")
        hours, minutes = int(hours), int(minutes)
        if 0 <= hours <= 23 and 0 <= minutes <= 59:
            return hours * 60 + minutes
    except Exception:
        pass
    return None


def _normalize_config(raw) -> dict:
    """Mescla a configuração recebida com os padrões, validando os tipos."""
    config = dict(DEFAULT_CONFIG)
    if isinstance(raw, dict):
        for key in DEFAULT_CONFIG:
            if raw.get(key) is not None:
                config[key] = raw[key]
    config["enabled"] = bool(config["enabled"])
    try:
        config["threshold_percent"] = min(99, max(1, int(config["threshold_percent"])))
    except (TypeError, ValueError):
        config["threshold_percent"] = DEFAULT_CONFIG["threshold_percent"]
    try:
        config["interval_min"] = min(1440, max(1, int(config["interval_min"])))
    except (TypeError, ValueError):
        config["interval_min"] = DEFAULT_CONFIG["interval_min"]
    for key in ("window_start", "window_end"):
        if _hhmm_to_minutes(config[key]) is None:
            config[key] = DEFAULT_CONFIG[key]
    return config


def load_config() -> dict:
    """Configuração da automação (padrões quando nada foi salvo)."""
    return _normalize_config(_get_setting(CONFIG_SETTING_KEY, None))


def save_config(raw) -> dict:
    """Valida e persiste a configuração da automação."""
    config = _normalize_config(raw)
    _set_setting(CONFIG_SETTING_KEY, config)
    return config


def _load_last_run() -> datetime | None:
    value = _get_setting(LAST_RUN_SETTING_KEY, None)
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def _save_last_run(when: datetime) -> None:
    _set_setting(LAST_RUN_SETTING_KEY, when.isoformat(timespec="seconds"))


# ---------------------------------------------------------------------------
# Histórico (tabela ram_cleanups quando existir)
# ---------------------------------------------------------------------------
# O banco é compartilhado com o A1 (src/core/db.py). A tabela ram_cleanups
# pode ter sido criada por ele, com colunas diferentes das nossas: por isso
# lemos as colunas reais antes de gravar e usamos só as que existem.
# Semântica das colunas "before/after": seguem o helper do A1
# (add_ram_cleanup), ou seja, RAM *em uso* em MB; freed_mb = ganho real.
# Nas colunas com nome explícito "*_available_mb" guardamos a RAM disponível.


def _ram_cleanup_columns() -> set[str]:
    """Nomes das colunas reais da tabela ram_cleanups (vazio se não existir)."""
    if _db is not None and hasattr(_db, "query"):
        try:
            rows = _db.query("PRAGMA table_info(ram_cleanups)")
            if rows:
                return {row["name"] if isinstance(row, dict) else row[1] for row in rows}
        except Exception:
            pass
    try:
        with closing(_fallback_conn()) as conn:
            return {row[1] for row in conn.execute("PRAGMA table_info(ram_cleanups)")}
    except Exception:
        return set()


def _record_general_history(entry: dict) -> None:
    """Espelha a limpeza no histórico geral (history), quando houver."""
    if _db is not None and hasattr(_db, "add_history"):
        try:
            _db.add_history(
                "ram_clean",
                f"Limpeza de RAM ({entry['mode']}): {entry['freed_mb']:+.1f} MB",
                json.dumps(entry, ensure_ascii=False),
                "ok",
            )
        except Exception:
            pass


def _record_history(entry: dict) -> bool:
    """Grava a limpeza no histórico; False quando não foi possível."""
    freed = entry["freed_mb"]

    # Caminho preferido: helper oficial do A1 (valores em RAM *usada*).
    if _db is not None and hasattr(_db, "add_ram_cleanup"):
        try:
            _db.add_ram_cleanup(entry["before_used_mb"], entry["after_used_mb"], entry["mode"])
        except Exception:
            pass
        else:
            _record_general_history(entry)
            return True

    # Caminho genérico: descobre as colunas existentes e grava só nelas.
    columns = _ram_cleanup_columns()
    if not columns:
        try:
            with closing(_fallback_conn()):
                pass
        except Exception:
            return False
        columns = _ram_cleanup_columns()
    if "ts" not in columns:
        return False

    values = {
        "ts": entry["ts"],
        "mode": entry["mode"],
        "freed_mb": freed,
        "before_mb": entry["before_used_mb"],
        "after_mb": entry["after_used_mb"],
        "before_available_mb": entry["before_available_mb"],
        "after_available_mb": entry["after_available_mb"],
        "processes_trimmed": entry["processes_trimmed"],
        "cache_cleared": int(bool(entry["cache_cleared"])),
        "standby_purged": int(bool(entry["standby_purged"])),
        "admin": int(bool(entry["admin"])),
        "detail": json.dumps(entry.get("detail") or {}, ensure_ascii=False),
    }
    insert_columns = [name for name in values if name in columns]
    sql = (
        f"INSERT INTO ram_cleanups ({', '.join(insert_columns)}) "
        f"VALUES ({', '.join('?' for _ in insert_columns)})"
    )
    params = tuple(values[name] for name in insert_columns)

    if _db is not None and hasattr(_db, "query"):
        try:
            _db.query(sql, params)
        except Exception:
            pass
        else:
            _record_general_history(entry)
            return True
    try:
        with closing(_fallback_conn()) as conn:
            conn.execute(sql, params)
            conn.commit()
    except Exception:
        return False
    _record_general_history(entry)
    return True


def history(limit: int = 10) -> list[dict]:
    """Últimas limpezas registradas (mais recentes primeiro)."""
    limit = max(1, min(100, int(limit or 10)))
    columns = _ram_cleanup_columns()
    if not columns:
        return []
    wanted = [
        name
        for name in (
            "id", "ts", "mode", "before_mb", "after_mb", "before_available_mb",
            "after_available_mb", "freed_mb", "processes_trimmed", "cache_cleared",
            "standby_purged", "admin", "detail",
        )
        if name in columns
    ]
    select = (
        f"SELECT {', '.join(wanted)} FROM ram_cleanups ORDER BY id DESC LIMIT ?"
    )

    rows = None
    if _db is not None and hasattr(_db, "query"):
        try:
            rows = _db.query(select, (limit,))
        except Exception:
            rows = None
    if rows is None:
        try:
            with closing(_fallback_conn()) as conn:
                rows = conn.execute(select, (limit,)).fetchall()
        except Exception:
            rows = []

    items = []
    for row in rows or []:
        if isinstance(row, dict):
            item = dict(row)
        else:
            if isinstance(row, sqlite3.Row):
                row = tuple(row)
            item = dict(zip(wanted, row))
        if item.get("detail"):
            try:
                item["detail"] = json.loads(item["detail"])
            except (TypeError, ValueError):
                item["detail"] = {}
        else:
            item["detail"] = {}
        items.append(item)
    return items


# ---------------------------------------------------------------------------
# Decisão e execução da limpeza
# ---------------------------------------------------------------------------


def should_clean(load_percent: float, threshold_percent: float = 80) -> bool:
    """Decisão pura: só limpa quando a carga de RAM atinge o limite."""
    try:
        return float(load_percent) >= float(threshold_percent)
    except (TypeError, ValueError):
        return False


def _minutes_in_window(now_min: int, start: int, end: int) -> bool:
    """Janela de horário, aceitando intervalos que cruzam a meia-noite."""
    if start == end:
        return True
    if start < end:
        return start <= now_min < end
    return now_min >= start or now_min < end


def auto_decision(config=None, now: datetime | None = None) -> dict:
    """Diz se a automação deve limpar agora (e por quê), sem limpar nada."""
    config = _normalize_config(config if config is not None else load_config())
    now = now or datetime.now()

    if not config["enabled"]:
        return {"should_clean": False, "reason": "Automação desativada.", "config": config}

    now_min = now.hour * 60 + now.minute
    start = _hhmm_to_minutes(config["window_start"]) or 0
    end = _hhmm_to_minutes(config["window_end"])
    end = 23 * 60 + 59 if end is None else end
    if not _minutes_in_window(now_min, start, end):
        return {
            "should_clean": False,
            "reason": f"Fora do horário permitido ({config['window_start']}–{config['window_end']}).",
            "config": config,
        }

    last = _load_last_run()
    if last is not None:
        elapsed_min = (now - last).total_seconds() / 60
        if elapsed_min < config["interval_min"]:
            remaining = int(config["interval_min"] - elapsed_min) + 1
            return {
                "should_clean": False,
                "reason": f"Intervalo mínimo de {config['interval_min']} min: faltam ~{remaining} min.",
                "config": config,
            }

    info = mem_info_without_lists()
    load = info.get("load_percent", 100) if info.get("ok") else 100
    if not should_clean(load, config["threshold_percent"]):
        return {
            "should_clean": False,
            "reason": f"RAM em {load}% (limite {config['threshold_percent']}%): sem necessidade.",
            "config": config,
            "memory": info,
        }

    return {
        "should_clean": True,
        "reason": f"RAM em {load}% atingiu o limite de {config['threshold_percent']}%.",
        "config": config,
        "memory": info,
    }


def _empty_result(mode: str, message: str, before: dict, **extra) -> dict:
    result = {
        "ok": True,
        "mode": mode,
        "needed": False,
        "cleaned": False,
        "message": message,
        "before": before,
        "after": before,
        "freed_mb": 0.0,
        "gain": False,
        "processes_trimmed": 0,
        "processes_skipped": 0,
        "processes_failed": 0,
        "cache_cleared": False,
        "standby_purged": False,
        "admin": is_admin(),
        "warnings": [],
    }
    result.update(extra)
    return result


def clean(
    mode: str = MODE_SMART,
    config: dict | None = None,
    confirm_advanced: bool = False,
    force: bool = False,
) -> dict:
    """Executa uma limpeza de RAM e devolve antes/depois medidos de verdade.

    - ``inteligente``: recusa quando a RAM está abaixo do limite.
    - ``avancado``: exige ``confirm_advanced=True``; inclui a standby list
      (API não documentada, com aviso).
    - ``automatico``: aplica a configuração salva (ativo, limite, intervalo,
      horário) antes de decidir.
    """
    mode = str(mode or MODE_SMART).strip().lower()
    if mode not in MODES:
        mode = MODE_SMART
    if not IS_WINDOWS:
        return {"ok": False, "mode": mode, "message": NON_WINDOWS_RESULT["message"], "admin": False}

    stored = load_config()
    effective = _normalize_config({**stored, **(config if isinstance(config, dict) else {})})
    admin = is_admin()
    started = time.time()

    if mode == MODE_ADVANCED and not confirm_advanced:
        return {
            "ok": False,
            "mode": mode,
            "needed": None,
            "cleaned": False,
            "message": "O modo avançado exige confirmação explícita do usuário.",
            "warning": ADVANCED_WARNING,
            "admin": admin,
        }

    if mode == MODE_AUTO:
        decision = auto_decision(effective)
        if not decision["should_clean"]:
            return _empty_result(
                mode,
                decision["reason"],
                mem_info(),
                auto=decision,
            )

    before = mem_info()
    if not before.get("ok"):
        return {"ok": False, "mode": mode, "message": before.get("message", "Falha ao ler a memória."), "admin": admin}

    needed = should_clean(before["load_percent"], effective["threshold_percent"])
    if mode == MODE_SMART and not needed and not force:
        return _empty_result(
            mode,
            f"RAM em {before['load_percent']}% (limite {effective['threshold_percent']}%): "
            "nada a limpar por enquanto.",
            before,
        )

    trim = trim_processes()
    cache = clear_file_cache()
    standby = purge_standby_list() if mode == MODE_ADVANCED else None

    time.sleep(0.4)  # deixa o sistema contabilizar as páginas devolvidas
    after = mem_info()
    if not after.get("ok"):
        after = before  # sem leitura confiável: não inventa números

    freed_mb = round((after.get("available_mb") or 0) - (before.get("available_mb") or 0), 1)
    gain = freed_mb > 0.5

    warnings = []
    if not gain:
        warnings.append(
            "Não houve ganho relevante de RAM disponível nesta execução. "
            "O Windows já gerencia a memória; nenhum modo promete liberar tudo."
        )
    if mode == MODE_ADVANCED:
        warnings.append(ADVANCED_WARNING)
    if cache.get("requires_admin"):
        warnings.append("Cache do sistema não foi limpo: requer administrador.")
    if standby and standby.get("requires_admin"):
        warnings.append("Standby list não foi limpa: requer administrador.")

    if gain:
        message = (
            f"Limpeza concluída: {freed_mb:+.1f} MB disponíveis "
            f"({trim['trimmed']} processo(s) ajustado(s))."
        )
    else:
        message = (
            f"Limpeza executada, mas sem ganho medido (variação {freed_mb:+.1f} MB de RAM disponível)."
        )

    result = {
        "ok": True,
        "mode": mode,
        "needed": needed,
        "cleaned": True,
        "message": message,
        "before": before,
        "after": after,
        "freed_mb": freed_mb,
        "gain": gain,
        "processes_trimmed": trim.get("trimmed", 0),
        "processes_skipped": trim.get("skipped", 0),
        "processes_failed": trim.get("failed", 0),
        "cache_cleared": bool(cache.get("cleared")),
        "cache_message": cache.get("message"),
        "standby_purged": bool(standby and standby.get("purged")),
        "standby_message": standby.get("message") if standby else None,
        "admin": admin,
        "warnings": warnings,
        "duration_ms": int((time.time() - started) * 1000),
    }

    if mode == MODE_AUTO:
        _save_last_run(datetime.now())

    result["history_recorded"] = _record_history(
        {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "mode": mode,
            "before_used_mb": before.get("used_mb"),
            "after_used_mb": after.get("used_mb"),
            "before_available_mb": before.get("available_mb"),
            "after_available_mb": after.get("available_mb"),
            "freed_mb": freed_mb,
            "processes_trimmed": result["processes_trimmed"],
            "cache_cleared": result["cache_cleared"],
            "standby_purged": result["standby_purged"],
            "admin": admin,
            "detail": {
                "before_load": before.get("load_percent"),
                "after_load": after.get("load_percent"),
                "processes_failed": result["processes_failed"],
                "duration_ms": result["duration_ms"],
            },
        }
    )
    return result


# ---------------------------------------------------------------------------
# Rotas HTTP do módulo (CONTRACT.md: GET sem argumento, POST com payload)
# ---------------------------------------------------------------------------


def ram_status() -> dict:
    """GET /api/ram_status - memória atual, configuração e decisão da automação."""
    return {
        "ok": True,
        "message": "Status de memória.",
        "memory": mem_info(),
        "config": load_config(),
        "auto": auto_decision(),
        "admin": is_admin(),
        "advanced_warning": ADVANCED_WARNING,
    }


def ram_clean(payload: dict | None = None) -> dict:
    """POST /api/ram_clean - executa a limpeza no modo pedido."""
    payload = payload if isinstance(payload, dict) else {}
    config = payload.get("config") if isinstance(payload.get("config"), dict) else None
    return clean(
        mode=payload.get("mode", MODE_SMART),
        config=config,
        confirm_advanced=bool(payload.get("confirm_advanced")),
        force=bool(payload.get("force")),
    )


def ram_auto_config() -> dict:
    """GET /api/ram_auto_config - configuração atual da automação."""
    return {"ok": True, "message": "Configuração da automação.", "config": load_config(), "auto": auto_decision()}


def ram_auto_config_save(payload: dict | None = None) -> dict:
    """POST /api/ram_auto_config_save - valida e salva a automação."""
    payload = payload if isinstance(payload, dict) else {}
    raw = payload.get("config") if isinstance(payload.get("config"), dict) else payload
    config = save_config(raw)
    return {"ok": True, "message": "Configuração salva.", "config": config, "auto": auto_decision(config)}


def ram_history() -> dict:
    """GET /api/ram_history - últimas limpezas registradas."""
    return {"ok": True, "message": "Histórico de limpezas.", "items": history(10)}


def routes() -> dict[str, callable]:
    """Mapa de rotas deste módulo para o roteador do servidor."""
    return {
        "/api/ram_status": ram_status,
        "/api/ram_clean": ram_clean,
        "/api/ram_auto_config": ram_auto_config,
        "/api/ram_auto_config_save": ram_auto_config_save,
        "/api/ram_history": ram_history,
    }


if __name__ == "__main__":
    # Execução direta (dev): mostra a leitura real sem limpar nada.
    print(json.dumps({"memory": mem_info(), "admin": is_admin(), "config": load_config()}, ensure_ascii=False, indent=2))
