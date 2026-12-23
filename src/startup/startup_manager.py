r"""Gerenciador de programas de inicialização do Windows (Carbon Pulse, Agente 6).

Lista entradas de inicialização reais:
- HKCU/HKLM\\Software\\Microsoft\\Windows\\CurrentVersion\\Run (inclui a visão
  32 bits em WOW6432Node);
- pastas Inicialização do usuário e de todos os usuários;
- tarefas agendadas com gatilho de logon/inicialização.

Desativar/reativar sempre passa por um backup real em JSON. Atalhos das pastas
são movidos para uma pasta de quarentena e devolvidos na reativação. Programas
NUNCA são removidos ou desinstalados: apenas a abertura automática é alterada.

Quando os módulos de A1 (src/core/paths.py e src/core/db.py) estiverem
disponíveis eles são usados; caso contrário o módulo usa equivalentes mínimos
com a biblioteca padrão (data/backups na raiz do projeto e histórico JSONL).
"""

from __future__ import annotations

import json
import os
import shutil
import struct
import subprocess
import time
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

try:
    import winreg
except ImportError:  # pragma: no cover - fora do Windows
    winreg = None  # type: ignore[assignment]

# ---------------------------------------------------------------------------
# Integração com os módulos compartilhados (A1) + fallback honesto
# ---------------------------------------------------------------------------
_PROJECT_ROOT = Path(__file__).resolve().parents[2]

try:  # pragma: no cover - depende do módulo de A1
    from src.core.paths import BASE, BACKUP_DIR, ensure_dirs  # type: ignore
except Exception:
    try:  # quando executado como script dentro de src/
        from core.paths import BASE, BACKUP_DIR, ensure_dirs  # type: ignore
    except Exception:
        BASE = _PROJECT_ROOT
        BACKUP_DIR = BASE / "data" / "backups"

        def ensure_dirs() -> None:
            """Cria as pastas de dados/backup do projeto."""
            (BASE / "data").mkdir(parents=True, exist_ok=True)
            BACKUP_DIR.mkdir(parents=True, exist_ok=True)

BASE = Path(BASE)
BACKUP_DIR = Path(BACKUP_DIR)
STARTUP_BACKUP_DIR = BACKUP_DIR / "startup"
STARTUP_QUARANTINE_DIR = STARTUP_BACKUP_DIR / "files"

try:  # pragma: no cover - depende do módulo de A1
    from src.core.db import add_history as _db_add_history  # type: ignore
except Exception:
    try:
        from core.db import add_history as _db_add_history  # type: ignore
    except Exception:
        _db_add_history = None

try:  # pragma: no cover - depende do módulo de A1
    from src.core import regutil as _regutil  # type: ignore
except Exception:
    try:
        from core import regutil as _regutil  # type: ignore
    except Exception:
        _regutil = None


def _ensure_backup_dirs() -> None:
    """Garante as pastas de backup JSON e de quarentena de arquivos."""
    try:
        ensure_dirs()
    except Exception:
        pass
    STARTUP_BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    STARTUP_QUARANTINE_DIR.mkdir(parents=True, exist_ok=True)


def backup_root() -> Path:
    """Pasta onde ficam os backups JSON e os arquivos desativados."""
    return STARTUP_BACKUP_DIR


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _record_history(action: str, detail: str, undo: dict[str, Any], status: str = "done") -> None:
    """Registra no histórico: SQLite de A1 quando existir, senão JSONL local."""
    if _db_add_history is not None:
        try:
            _db_add_history(action, detail, json.dumps(undo, ensure_ascii=False), status)
            return
        except Exception:
            pass
    try:
        _ensure_backup_dirs()
        line = {"ts": _now_iso(), "action": action, "detail": detail, "undo": undo, "status": status}
        with (STARTUP_BACKUP_DIR / "history.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(line, ensure_ascii=False) + "\n")
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Registro do Windows
# ---------------------------------------------------------------------------
_RUN_KEYS = (
    ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\Run", "Run (usuário)"),
    ("HKLM", r"Software\Microsoft\Windows\CurrentVersion\Run", "Run (sistema)"),
    ("HKLM", r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run", "Run 32 bits (sistema)"),
)

_HIVE_LABELS = {"HKCU": "HKEY_CURRENT_USER", "HKLM": "HKEY_LOCAL_MACHINE"}


def _hive_handle(hive: str) -> Any:
    if winreg is None:
        raise RuntimeError("Registro do Windows indisponível nesta plataforma.")
    handles = {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}
    if hive not in handles:
        raise ValueError(f"Colmeia desconhecida: {hive}")
    return handles[hive]


def _read_reg_value(hive: str, key: str, name: str) -> tuple[Any, int] | None:
    """Lê (dado, tipo) de um valor ou devolve None se ele não existe."""
    try:
        with winreg.OpenKey(_hive_handle(hive), key, 0, winreg.KEY_READ) as handle:  # type: ignore[union-attr]
            try:
                data, value_type = winreg.QueryValueEx(handle, name)  # type: ignore[union-attr]
            except FileNotFoundError:
                return None
    except FileNotFoundError:
        return None
    return data, int(value_type)


def _reg_path(hive: str, key: str) -> str:
    return f"{_HIVE_LABELS.get(hive, hive)}\\{key}"


def _delete_reg_value(hive: str, key: str, name: str) -> None:
    """Remove um valor; usa regutil de A1 quando disponível."""
    if _regutil is not None:
        _regutil.reg_del(_reg_path(hive, key), name)
        return
    with winreg.OpenKey(_hive_handle(hive), key, 0, winreg.KEY_SET_VALUE) as handle:  # type: ignore[union-attr]
        winreg.DeleteValue(handle, name)  # type: ignore[union-attr]


def _set_reg_value(hive: str, key: str, name: str, value_type: int, data: Any) -> None:
    """Regrava um valor; usa regutil de A1 quando disponível."""
    if _regutil is not None:
        _regutil.reg_set(_reg_path(hive, key), name, data, int(value_type))
        return
    with winreg.OpenKey(_hive_handle(hive), key, 0, winreg.KEY_SET_VALUE) as handle:  # type: ignore[union-attr]
        winreg.SetValueEx(handle, name, 0, int(value_type), data)  # type: ignore[union-attr]


def _scan_registry_entries() -> tuple[list[dict[str, Any]], list[str]]:
    entries: list[dict[str, Any]] = []
    warnings: list[str] = []
    if winreg is None:
        return entries, ["Registro do Windows indisponível nesta plataforma."]
    for hive, key, label in _RUN_KEYS:
        try:
            handle = winreg.OpenKey(_hive_handle(hive), key, 0, winreg.KEY_READ)
        except FileNotFoundError:
            continue
        except OSError as exc:
            warnings.append(f"{label}: não foi possível abrir a chave ({exc})")
            continue
        with handle:
            index = 0
            while True:
                try:
                    name, data, value_type = winreg.EnumValue(handle, index)
                except OSError:
                    break
                index += 1
                if not name:
                    continue
                entries.append(
                    {
                        "id": f"reg:{hive}:{key.casefold()}:{name.casefold()}",
                        "kind": "registry",
                        "name": name,
                        "source": label,
                        "command": str(data),
                        "enabled": True,
                        "executable": None,
                        "publisher": None,
                        "backup_id": None,
                        "virtual": False,
                        "details": {
                            "hive": hive,
                            "key": key,
                            "value_name": name,
                            "value_type": int(value_type),
                        },
                    }
                )
    return entries, warnings


# ---------------------------------------------------------------------------
# Pastas Inicialização
# ---------------------------------------------------------------------------
def _startup_folders() -> list[tuple[str, Path, str]]:
    folders: list[tuple[str, Path, str]] = []
    appdata = os.environ.get("APPDATA")
    programdata = os.environ.get("ProgramData")
    if appdata:
        folders.append(
            (
                "user",
                Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup",
                "Pasta Inicialização (usuário)",
            )
        )
    if programdata:
        folders.append(
            (
                "common",
                Path(programdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup",
                "Pasta Inicialização (todos)",
            )
        )
    return folders


_SHORTCUT_CACHE: dict[tuple[str, int], str | None] = {}


def _resolve_shortcut_command(path: Path) -> str | None:
    """Resolve o alvo de um .lnk/.url (com cache por caminho + mtime)."""
    try:
        mtime = path.stat().st_mtime_ns
    except OSError:
        mtime = 0
    cache_key = (str(path).casefold(), mtime)
    if cache_key in _SHORTCUT_CACHE:
        return _SHORTCUT_CACHE[cache_key]
    result = _resolve_shortcut_uncached(path)
    _SHORTCUT_CACHE[cache_key] = result
    return result


def _ansi_codec() -> str:
    return "mbcs" if os.name == "nt" else "cp1252"


def _read_cstring(data: bytes, offset: int) -> str:
    if offset <= 0 or offset >= len(data):
        return ""
    end = data.find(b"\x00", offset)
    if end < 0:
        end = len(data)
    return data[offset:end].decode(_ansi_codec(), errors="replace")


def _read_wide_cstring(data: bytes, offset: int) -> str:
    if not offset or offset + 1 >= len(data):
        return ""
    end = offset
    while end + 1 < len(data) and data[end : end + 2] != b"\x00\x00":
        end += 2
    return data[offset:end].decode("utf-16-le", errors="replace")


def _read_lnk_string(raw: bytes, offset: int, unicode: bool) -> tuple[str | None, int]:
    if offset + 2 > len(raw):
        return None, offset
    count = struct.unpack_from("<H", raw, offset)[0]
    offset += 2
    if unicode:
        end = offset + count * 2
        if end > len(raw):
            return None, offset
        return raw[offset:end].decode("utf-16-le", errors="replace"), end
    end = offset + count
    if end > len(raw):
        return None, offset
    return raw[offset:end].decode(_ansi_codec(), errors="replace"), end


def _lnk_target_from_link_info(raw: bytes, offset: int) -> str | None:
    if offset + 4 > len(raw):
        return None
    size = struct.unpack_from("<I", raw, offset)[0]
    if size < 0x1C or offset + size > len(raw):
        return None
    info = raw[offset : offset + size]
    header_size, info_flags = struct.unpack_from("<II", info, 4)
    if not info_flags & 0x01:  # VolumeIDAndLocalBasePath
        return None
    local_offset = struct.unpack_from("<I", info, 16)[0]
    suffix_offset = struct.unpack_from("<I", info, 24)[0]
    base = _read_cstring(info, local_offset)
    suffix = _read_cstring(info, suffix_offset) if suffix_offset else ""
    if header_size >= 0x24 and len(info) >= 0x24:
        unicode_local = struct.unpack_from("<I", info, 28)[0]
        unicode_suffix = struct.unpack_from("<I", info, 32)[0]
        if unicode_local:
            base = _read_wide_cstring(info, unicode_local) or base
        if unicode_suffix:
            suffix = _read_wide_cstring(info, unicode_suffix) or suffix
    if not base:
        return None
    if not suffix:
        return base
    if base.endswith("\\") or suffix.startswith("\\"):
        return base + suffix
    return base + "\\" + suffix


def _parse_lnk_target(path: Path) -> str | None:
    """Extrai o alvo de um .lnk (formato MS-SHLLINK) sem COM/PowerShell."""
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if len(raw) < 0x4C or struct.unpack_from("<I", raw, 0)[0] != 0x4C:
        return None
    flags = struct.unpack_from("<I", raw, 0x14)[0]
    unicode = bool(flags & 0x80)
    offset = 0x4C
    if flags & 0x01:  # HasLinkTargetIDList
        if offset + 2 > len(raw):
            return None
        offset += 2 + struct.unpack_from("<H", raw, offset)[0]
    target = None
    if flags & 0x02:  # HasLinkInfo
        target = _lnk_target_from_link_info(raw, offset)
        if offset + 4 <= len(raw):
            offset += struct.unpack_from("<I", raw, offset)[0]
    if target:
        return os.path.expandvars(target)
    # Fallback: RelativePath + WorkingDir quando não há LinkInfo utilizável.
    if flags & 0x04:  # HasName
        _, offset = _read_lnk_string(raw, offset, unicode)
    relative = None
    working_dir = None
    if flags & 0x08:  # HasRelativePath
        relative, offset = _read_lnk_string(raw, offset, unicode)
    if flags & 0x10:  # HasWorkingDir
        working_dir, offset = _read_lnk_string(raw, offset, unicode)
    if relative:
        candidate = Path(relative)
        if not candidate.is_absolute() and working_dir:
            candidate = Path(working_dir) / relative
        if candidate.is_absolute():
            return os.path.expandvars(str(candidate))
    return None


def _resolve_shortcut_uncached(path: Path) -> str | None:
    suffix = path.suffix.casefold()
    if suffix == ".url":
        try:
            for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.strip().casefold().startswith("url="):
                    return line.split("=", 1)[1].strip()
        except OSError:
            return None
        return None
    if suffix == ".lnk":
        return _parse_lnk_target(path)
    return str(path)


def _scan_folder_entries() -> tuple[list[dict[str, Any]], list[str]]:
    entries: list[dict[str, Any]] = []
    warnings: list[str] = []
    for scope, folder, label in _startup_folders():
        if not folder.is_dir():
            continue
        try:
            children = sorted(folder.iterdir(), key=lambda item: item.name.casefold())
        except OSError as exc:
            warnings.append(f"{label}: pasta ilegível ({exc})")
            continue
        for child in children:
            if not child.is_file() or child.name.casefold() == "desktop.ini":
                continue
            command = _resolve_shortcut_command(child)
            entries.append(
                {
                    "id": f"folder:{scope}:{child.name.casefold()}",
                    "kind": "folder",
                    "name": child.name,
                    "source": label,
                    "command": command or str(child),
                    "enabled": True,
                    "executable": None,
                    "publisher": None,
                    "backup_id": None,
                    "virtual": False,
                    "details": {"scope": scope, "folder": str(folder), "file": str(child)},
                }
            )
    return entries, warnings


# ---------------------------------------------------------------------------
# Tarefas agendadas com gatilho de logon/inicialização
# ---------------------------------------------------------------------------
_TASK_NS_URI = "http://schemas.microsoft.com/windows/2004/02/mit/task"
_TASK_NS = f"{{{_TASK_NS_URI}}}"
_STARTUP_TRIGGERS = {"LogonTrigger", "BootTrigger"}


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _decode_task_xml(raw: bytes) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig")
    return raw.decode("utf-8", errors="replace")


def _scan_task_entries() -> tuple[list[dict[str, Any]], list[str]]:
    entries: list[dict[str, Any]] = []
    warnings: list[str] = []
    system_root = os.environ.get("SystemRoot", r"C:\Windows")
    tasks_dir = Path(system_root) / "System32" / "Tasks"
    if not tasks_dir.is_dir():
        return entries, ["Pasta de tarefas agendadas não encontrada."]
    unreadable = 0
    invalid = 0
    for xml_path in tasks_dir.rglob("*"):
        if not xml_path.is_file() or xml_path.name.casefold() == "desktop.ini":
            continue
        try:
            root = ET.fromstring(_decode_task_xml(xml_path.read_bytes()))
        except (OSError, PermissionError):
            unreadable += 1
            continue
        except ET.ParseError:
            invalid += 1
            continue
        triggers = {_local_tag(node.tag) for node in root.findall(f"{_TASK_NS}Triggers/*")}
        startup_triggers = sorted(trigger for trigger in triggers if trigger in _STARTUP_TRIGGERS)
        if not startup_triggers:
            continue
        try:
            task_name = "\\".join(xml_path.relative_to(tasks_dir).parts)
        except ValueError:
            continue
        enabled_text = root.findtext(f"{_TASK_NS}Settings/{_TASK_NS}Enabled")
        enabled = (enabled_text or "true").strip().lower() != "false"
        command = root.findtext(f"{_TASK_NS}Actions/{_TASK_NS}Exec/{_TASK_NS}Command") or ""
        arguments = root.findtext(f"{_TASK_NS}Actions/{_TASK_NS}Exec/{_TASK_NS}Arguments") or ""
        author = (root.findtext(f"{_TASK_NS}RegistrationInfo/{_TASK_NS}Author") or "").strip()
        full_command = " ".join(part for part in (command.strip(), arguments.strip()) if part)
        entries.append(
            {
                "id": f"task:{task_name}",
                "kind": "task",
                "name": task_name,
                "source": "Tarefa agendada (logon/inicialização)",
                "command": full_command or "Não disponível",
                "enabled": enabled,
                "executable": None,
                "publisher": author or None,
                "backup_id": None,
                "virtual": False,
                "details": {
                    "task_name": task_name,
                    "task_file": str(xml_path),
                    "triggers": startup_triggers,
                    "author": author or None,
                },
            }
        )
    if unreadable:
        warnings.append(f"{unreadable} tarefa(s) agendada(s) sem permissão de leitura.")
    if invalid:
        warnings.append(f"{invalid} arquivo(s) de tarefa agendada inválido(s) e ignorado(s).")
    return entries, warnings


# ---------------------------------------------------------------------------
# Estimativa de impacto (honesta e explicável)
# ---------------------------------------------------------------------------
_LAUNCHERS = {
    "rundll32.exe",
    "cmd.exe",
    "powershell.exe",
    "pwsh.exe",
    "wscript.exe",
    "cscript.exe",
    "mshta.exe",
    "explorer.exe",
    "conhost.exe",
}


def _split_command(command: str) -> list[str]:
    """Divide a linha de comando como o Windows (CommandLineToArgvW)."""
    if not command:
        return []
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            shell32 = ctypes.WinDLL("shell32", use_last_error=True)
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            shell32.CommandLineToArgvW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
            shell32.CommandLineToArgvW.restype = ctypes.POINTER(wintypes.LPWSTR)
            kernel32.LocalFree.argtypes = [ctypes.c_void_p]
            kernel32.LocalFree.restype = ctypes.c_void_p
            argc = ctypes.c_int()
            argv = shell32.CommandLineToArgvW(command, ctypes.byref(argc))
            if not argv:
                return []
            try:
                return [argv[index] for index in range(argc.value)]
            finally:
                kernel32.LocalFree(ctypes.cast(argv, ctypes.c_void_p))
        except Exception:
            pass
    return command.split()


def _resolve_executable(command: str) -> Path | None:
    """Descobre o executável real a partir do comando de inicialização."""
    if not command or command == "Não disponível":
        return None
    parts = _split_command(command)
    if not parts:
        return None
    candidate = os.path.expandvars(parts[0].strip().strip('"'))
    if not candidate:
        return None
    path = Path(candidate)
    try:
        if path.is_file():
            return path.resolve()
    except OSError:
        pass
    found = shutil.which(candidate)
    if found:
        try:
            return Path(found).resolve()
        except OSError:
            return Path(found)
    return None


def _running_process_names() -> set[str]:
    """Nomes de processos em execução (consulta leve via tasklist)."""
    names: set[str] = set()
    for encoding in ("oem", "cp1252"):
        try:
            proc = subprocess.run(
                ["tasklist", "/fo", "csv", "/nh"],
                capture_output=True,
                text=True,
                encoding=encoding,
                errors="replace",
                timeout=15,
            )
        except (OSError, subprocess.SubprocessError, LookupError):
            continue
        for line in (proc.stdout or "").splitlines():
            first = line.strip().split(",", 1)[0].strip().strip('"')
            if first:
                names.add(first.casefold())
        break
    return names


def _estimate_impact(entry: dict[str, Any], running_names: set[str]) -> dict[str, Any]:
    executable = _resolve_executable(entry.get("command") or "")
    entry["executable"] = str(executable) if executable else None
    if executable is None:
        return {
            "level": "Não disponível",
            "score": None,
            "exe_size_mb": None,
            "running": None,
            "reasons": ["executável não localizado a partir do comando"],
        }
    exe_name = executable.name.casefold()
    running = exe_name in running_names
    if exe_name in _LAUNCHERS:
        return {
            "level": "Não disponível",
            "score": None,
            "exe_size_mb": None,
            "running": running,
            "reasons": [f"comando iniciado por {executable.name}; o alvo real não é verificável com segurança"],
        }
    size_mb: float | None
    try:
        size_mb = round(executable.stat().st_size / (1024 * 1024), 2)
    except OSError:
        size_mb = None
    reasons: list[str] = [f"executável: {executable}"]
    score = 10
    if size_mb is None:
        reasons.append("tamanho do executável indisponível")
    elif size_mb >= 100:
        score += 40
        reasons.append(f"executável grande ({size_mb:.1f} MB)")
    elif size_mb >= 50:
        score += 30
        reasons.append(f"executável médio-grande ({size_mb:.1f} MB)")
    elif size_mb >= 10:
        score += 20
        reasons.append(f"executável médio ({size_mb:.1f} MB)")
    elif size_mb >= 1:
        score += 10
        reasons.append(f"executável pequeno ({size_mb:.1f} MB)")
    else:
        score += 5
        reasons.append(f"executável muito pequeno ({size_mb:.2f} MB)")
    if running:
        score += 30
        reasons.append("processo com o mesmo nome está em execução agora")
    else:
        reasons.append("processo com o mesmo nome não está em execução agora")
    level = "Alto" if score >= 60 else "Médio" if score >= 30 else "Baixo"
    return {
        "level": level,
        "score": score,
        "exe_size_mb": size_mb,
        "running": running,
        "reasons": reasons,
    }


# ---------------------------------------------------------------------------
# Backups
# ---------------------------------------------------------------------------
def _new_backup_id() -> str:
    return f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"


def _slug(name: str) -> str:
    safe = "".join(char if char.isalnum() or char in "-_" else "_" for char in name)[:40].strip("_")
    return safe or "item"


def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, path)


def _load_backups(warnings: list[str] | None = None) -> list[dict[str, Any]]:
    backups: list[dict[str, Any]] = []
    if not STARTUP_BACKUP_DIR.is_dir():
        return backups
    for path in sorted(STARTUP_BACKUP_DIR.glob("startup_*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            if warnings is not None:
                warnings.append(f"Backup ilegível: {path.name}")
            continue
        if not isinstance(data, dict) or not data.get("id"):
            continue
        data["_file"] = path
        backups.append(data)
    return backups


def _find_backup(backup_id: str) -> tuple[dict[str, Any] | None, Path | None]:
    wanted = str(backup_id or "").strip()
    if not wanted:
        return None, None
    for path in sorted(STARTUP_BACKUP_DIR.glob("startup_*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("id") == wanted:
            return data, path
    return None, None


# ---------------------------------------------------------------------------
# Ações no sistema
# ---------------------------------------------------------------------------
def _os_error_result(exc: BaseException, action: str) -> dict[str, Any]:
    winerror = getattr(exc, "winerror", None)
    if isinstance(exc, PermissionError) or winerror == 5:
        return {
            "ok": False,
            "admin": True,
            "message": f"Permissão negada ao {action}. Execute o Carbon Pulse como administrador.",
        }
    return {"ok": False, "message": f"Falha ao {action}: {exc}"}


def _run_schtasks(arguments: list[str]) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["schtasks", *arguments],
            capture_output=True,
            text=True,
            encoding="oem",
            errors="replace",
            timeout=30,
        )
    except LookupError:
        return subprocess.run(
            ["schtasks", *arguments],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=30,
        )


def _schtasks_error(proc: subprocess.CompletedProcess[str], action: str) -> dict[str, Any]:
    output = (proc.stdout or "").strip() or (proc.stderr or "").strip()
    lowered = output.casefold()
    denied = "negado" in lowered or "denied" in lowered or "acesso" in lowered
    return {
        "ok": False,
        "admin": bool(denied),
        "message": f"Falha ao {action}: {output or f'código {proc.returncode}'}",
    }


def _scan_all_entries() -> tuple[list[dict[str, Any]], list[str]]:
    entries: list[dict[str, Any]] = []
    warnings: list[str] = []
    for scanner in (_scan_registry_entries, _scan_folder_entries, _scan_task_entries):
        found, warns = scanner()
        entries.extend(found)
        warnings.extend(warns)
    return entries, warnings


def _find_entry(item_id: str) -> dict[str, Any] | None:
    wanted = str(item_id or "").strip()
    if not wanted:
        return None
    entries, _ = _scan_all_entries()
    for entry in entries:
        if entry["id"] == wanted:
            return entry
    return None


def _virtual_entry_from_backup(backup: dict[str, Any]) -> dict[str, Any]:
    impact = dict(backup.get("impact") or {})
    impact.setdefault("level", "Não disponível")
    impact.setdefault("score", None)
    impact.setdefault("exe_size_mb", None)
    impact.setdefault("running", None)
    reasons = list(impact.get("reasons") or [])
    reasons.append("entrada desativada; impacto estimado no momento da desativação")
    impact["reasons"] = reasons
    return {
        "id": backup.get("item_id"),
        "kind": backup.get("kind"),
        "name": backup.get("item_name") or "?",
        "source": backup.get("source") or "?",
        "command": backup.get("command") or "Não disponível",
        "enabled": False,
        "executable": backup.get("executable"),
        "publisher": None,
        "backup_id": backup.get("id"),
        "virtual": True,
        "details": backup.get("details") or {},
        "impact": impact,
    }


def list_startup_items() -> dict[str, Any]:
    """Lista tudo o que abre com o Windows, incluindo itens desativados com backup."""
    warnings: list[str] = []
    entries, scan_warnings = _scan_all_entries()
    warnings.extend(scan_warnings)
    backups = _load_backups(warnings)

    active: dict[str, dict[str, Any]] = {}
    for backup in backups:
        if backup.get("status") == "disabled" and backup.get("item_id"):
            active[str(backup["item_id"])] = backup

    live_ids = {str(entry["id"]) for entry in entries}
    for entry in entries:
        backup = active.get(str(entry["id"]))
        if backup and not entry.get("enabled", True):
            entry["backup_id"] = backup.get("id")
    for item_id, backup in active.items():
        if item_id not in live_ids:
            entries.append(_virtual_entry_from_backup(backup))

    running_names = _running_process_names()
    for entry in entries:
        if not entry.get("virtual"):
            entry["impact"] = _estimate_impact(entry, running_names)

    entries.sort(key=lambda entry: (not entry.get("enabled", True), (entry.get("name") or "").casefold()))

    by_source: dict[str, int] = {}
    by_level: dict[str, int] = {}
    for entry in entries:
        source = str(entry.get("source") or "?")
        by_source[source] = by_source.get(source, 0) + 1
        level = str((entry.get("impact") or {}).get("level") or "Não disponível")
        by_level[level] = by_level.get(level, 0) + 1
    enabled = sum(1 for entry in entries if entry.get("enabled"))
    summary = {
        "total": len(entries),
        "enabled": enabled,
        "disabled": len(entries) - enabled,
        "high_impact": by_level.get("Alto", 0),
        "by_source": by_source,
        "by_level": by_level,
    }
    return {
        "ok": True,
        "message": f"{len(entries)} entrada(s) de inicialização encontrada(s).",
        "items": entries,
        "summary": summary,
        "warnings": warnings,
    }


def _disable_registry(backup: dict[str, Any]) -> dict[str, Any]:
    details = backup["details"]
    hive, key, name = details["hive"], details["key"], details["value_name"]
    try:
        current = _read_reg_value(hive, key, name)
    except OSError as exc:
        return _os_error_result(exc, "ler o valor de registro")
    if current is None:
        return {"ok": False, "message": "O valor de registro já não existe."}
    data, value_type = current
    backup["registry"] = {
        "hive": hive,
        "hive_label": _HIVE_LABELS.get(hive, hive),
        "key": key,
        "value_name": name,
        "value_data": data,
        "value_type": value_type,
    }
    try:
        _delete_reg_value(hive, key, name)
    except OSError as exc:
        return _os_error_result(exc, "desativar o valor de registro")
    return {"ok": True, "admin": hive == "HKLM"}


def _disable_folder(backup: dict[str, Any]) -> dict[str, Any]:
    details = backup["details"]
    source = Path(details["file"])
    if not source.is_file():
        return {"ok": False, "message": "O arquivo da pasta Inicialização não existe mais."}
    destination = STARTUP_QUARANTINE_DIR / source.name
    if destination.exists():
        destination = STARTUP_QUARANTINE_DIR / f"{source.stem}_{backup['id'][-8:]}{source.suffix}"
    try:
        shutil.move(str(source), str(destination))
    except OSError as exc:
        return _os_error_result(exc, "mover o atalho para o backup")
    backup["file_backup"] = {
        "original_path": str(source),
        "backup_path": str(destination),
        "size": destination.stat().st_size if destination.exists() else None,
    }
    return {"ok": True, "admin": details.get("scope") == "common"}


def _disable_task(backup: dict[str, Any]) -> dict[str, Any]:
    name = backup["details"]["task_name"]
    proc = _run_schtasks(["/change", "/tn", name, "/disable"])
    if proc.returncode != 0:
        return _schtasks_error(proc, "desativar a tarefa agendada")
    backup["task"] = {"name": name, "was_enabled": True}
    return {"ok": True, "admin": True}


def _rollback_disable(backup: dict[str, Any]) -> None:
    try:
        kind = backup.get("kind")
        if kind == "registry":
            reg = backup.get("registry") or {}
            _set_reg_value(reg["hive"], reg["key"], reg["value_name"], int(reg["value_type"]), reg["value_data"])
        elif kind == "folder":
            file_backup = backup.get("file_backup") or {}
            if file_backup.get("backup_path") and file_backup.get("original_path"):
                shutil.move(file_backup["backup_path"], file_backup["original_path"])
        elif kind == "task":
            task = backup.get("task") or {}
            if task.get("name"):
                _run_schtasks(["/change", "/tn", task["name"], "/enable"])
    except Exception:
        pass


def disable_startup_item(item_id: str) -> dict[str, Any]:
    """Desativa a abertura automática de um item, guardando backup em JSON."""
    _ensure_backup_dirs()
    entry = _find_entry(str(item_id or ""))
    if entry is None:
        return {"ok": False, "message": "Entrada de inicialização não encontrada (pode já ter sido desativada)."}
    if entry.get("kind") == "task" and not entry.get("enabled", True):
        return {"ok": False, "message": "Essa tarefa agendada já está desativada."}

    entry["impact"] = _estimate_impact(entry, _running_process_names())
    backup: dict[str, Any] = {
        "id": _new_backup_id(),
        "created_at": _now_iso(),
        "status": "disabled",
        "restored_at": None,
        "item_id": entry["id"],
        "item_name": entry["name"],
        "kind": entry["kind"],
        "source": entry["source"],
        "command": entry["command"],
        "executable": entry.get("executable"),
        "details": entry.get("details") or {},
        "impact": entry["impact"],
    }

    if entry["kind"] == "registry":
        result = _disable_registry(backup)
    elif entry["kind"] == "folder":
        result = _disable_folder(backup)
    elif entry["kind"] == "task":
        result = _disable_task(backup)
    else:
        return {"ok": False, "message": f"Tipo de entrada não suportado: {entry['kind']}"}
    if not result.get("ok"):
        return result

    path = STARTUP_BACKUP_DIR / f"startup_{backup['id']}_{_slug(str(backup['item_name']))}.json"
    try:
        _write_json_atomic(path, backup)
    except OSError as exc:
        _rollback_disable(backup)
        return {"ok": False, "message": f"Falha ao gravar o backup; alteração revertida. ({exc})"}

    _record_history(
        "startup_disable",
        f"Desativada a inicialização de {backup['item_name']} ({backup['source']})",
        {"backup_id": backup["id"], "file": str(path)},
        "done",
    )
    return {
        "ok": True,
        "admin": bool(result.get("admin")),
        "message": f"Inicialização de '{backup['item_name']}' desativada. O programa NÃO foi removido.",
        "backup": {"id": backup["id"], "path": str(path), "item_id": backup["item_id"]},
    }


def _enable_registry(backup: dict[str, Any]) -> dict[str, Any]:
    reg = backup.get("registry") or {}
    if not reg:
        return {"ok": False, "message": "Backup sem dados de registro; nada foi alterado."}
    hive, key, name = reg["hive"], reg["key"], reg["value_name"]
    try:
        current = _read_reg_value(hive, key, name)
    except OSError as exc:
        return _os_error_result(exc, "verificar o valor de registro")
    if current is not None:
        return {"ok": False, "message": f"Já existe um valor '{name}' nesse local; nada foi alterado."}
    try:
        _set_reg_value(hive, key, name, int(reg["value_type"]), reg["value_data"])
    except OSError as exc:
        return _os_error_result(exc, "restaurar o valor de registro")
    return {"ok": True, "admin": hive == "HKLM"}


def _enable_folder(backup: dict[str, Any]) -> dict[str, Any]:
    file_backup = backup.get("file_backup") or {}
    original = Path(file_backup.get("original_path") or "")
    saved = Path(file_backup.get("backup_path") or "")
    if not str(original) or not original:
        return {"ok": False, "message": "Backup sem caminho original; nada foi alterado."}
    if original.exists():
        return {"ok": False, "message": f"Já existe um arquivo em {original}; nada foi alterado."}
    if not saved.is_file():
        return {"ok": False, "message": "O arquivo guardado no backup não foi encontrado."}
    try:
        original.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(saved), str(original))
    except OSError as exc:
        return _os_error_result(exc, "restaurar o atalho da inicialização")
    return {"ok": True, "admin": (backup.get("details") or {}).get("scope") == "common"}


def _enable_task(backup: dict[str, Any]) -> dict[str, Any]:
    task = backup.get("task") or {}
    name = task.get("name")
    if not name:
        return {"ok": False, "message": "Backup sem nome de tarefa; nada foi alterado."}
    proc = _run_schtasks(["/change", "/tn", name, "/enable"])
    if proc.returncode != 0:
        return _schtasks_error(proc, "reativar a tarefa agendada")
    return {"ok": True, "admin": True}


def enable_startup_item(backup_id: str) -> dict[str, Any]:
    """Reativa um item usando o backup JSON criado na desativação."""
    _ensure_backup_dirs()
    backup, path = _find_backup(str(backup_id or ""))
    if backup is None or path is None:
        return {"ok": False, "message": "Backup não encontrado para esse item."}
    if backup.get("status") == "restored":
        return {"ok": False, "message": "Esse item já foi reativado."}

    kind = backup.get("kind")
    if kind == "registry":
        result = _enable_registry(backup)
    elif kind == "folder":
        result = _enable_folder(backup)
    elif kind == "task":
        result = _enable_task(backup)
    else:
        return {"ok": False, "message": f"Tipo de backup não suportado: {kind}"}
    if not result.get("ok"):
        return result

    backup["status"] = "restored"
    backup["restored_at"] = _now_iso()
    try:
        _write_json_atomic(path, backup)
    except OSError as exc:
        return {
            "ok": True,
            "admin": bool(result.get("admin")),
            "message": f"Item reativado, mas o backup não pôde ser atualizado: {exc}",
            "backup": {"id": backup.get("id"), "path": str(path)},
        }

    _record_history(
        "startup_enable",
        f"Reativada a inicialização de {backup.get('item_name')} ({backup.get('source')})",
        {"backup_id": backup.get("id"), "file": str(path)},
        "done",
    )
    return {
        "ok": True,
        "admin": bool(result.get("admin")),
        "message": f"Inicialização de '{backup.get('item_name')}' reativada.",
        "backup": {"id": backup.get("id"), "path": str(path)},
    }


def list_startup_backups() -> dict[str, Any]:
    """Lista os backups JSON de inicialização (desativados e já reativados)."""
    warnings: list[str] = []
    items: list[dict[str, Any]] = []
    for backup in _load_backups(warnings):
        path = backup.get("_file")
        items.append(
            {
                "id": backup.get("id"),
                "created_at": backup.get("created_at"),
                "item_id": backup.get("item_id"),
                "item_name": backup.get("item_name"),
                "kind": backup.get("kind"),
                "source": backup.get("source"),
                "status": backup.get("status"),
                "restored_at": backup.get("restored_at"),
                "impact_level": (backup.get("impact") or {}).get("level"),
                "file": str(path) if path else None,
            }
        )
    items.sort(key=lambda item: item.get("created_at") or "", reverse=True)
    return {
        "ok": True,
        "message": f"{len(items)} backup(s) de inicialização encontrado(s).",
        "items": items,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# Rotas da API local
# ---------------------------------------------------------------------------
def _api_disable(payload: dict[str, Any]) -> dict[str, Any]:
    return disable_startup_item(str((payload or {}).get("id") or ""))


def _api_enable(payload: dict[str, Any]) -> dict[str, Any]:
    return enable_startup_item(str((payload or {}).get("backup_id") or ""))


def routes() -> dict[str, Callable[..., dict[str, Any]]]:
    """Contrato do roteador: GET recebe () e POST recebe payload dict."""
    return {
        "/api/startup": list_startup_items,
        "/api/startup/disable": _api_disable,
        "/api/startup/enable": _api_enable,
        "/api/startup/backups": list_startup_backups,
    }


if __name__ == "__main__":
    print(json.dumps(list_startup_items(), ensure_ascii=False, indent=2))
