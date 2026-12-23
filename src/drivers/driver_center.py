"""Carbon Pulse - Centro de Drivers (AGENTE 10).

Inventaria os drivers reais do Windows (Win32_PnPSignedDriver), lista os
dispositivos com erro (ConfigManagerErrorCode), detecta fabricante/modelo do PC
e monta links para as fontes oficiais de drivers.

Regras de segurança deste módulo:
- NUNCA baixa nem instala driver sozinho. Backup/restauração só via ``pnputil``,
  com privilégio de administrador e confirmação explícita.
- Ponto de restauração do Windows (``Checkpoint-Computer``) só com
  administrador e ``confirm=True`` no payload.
- BIOS/UEFI é somente orientação manual; nada é automatizado.
- A idade de um driver NUNCA o marca como "desatualizado": a categoria só muda
  com problema reportado pelo Windows ou comparação manual na fonte oficial.
- O que não pode ser verificado sem consultar a fonte oficial é reportado como
  "Não disponível" (nunca um número inventado).

Contrato do projeto: ``routes()`` devolve ``{"/api/<nome>": callable}``.
GET chama a função sem argumentos; POST passa ``payload: dict``.
"""

from __future__ import annotations

import base64
import ctypes
import importlib
import json
import locale
import os
import re
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote_plus

# ---------------------------------------------------------------------------
# Caminhos
# ---------------------------------------------------------------------------


def _core_base() -> Path | None:
    """Usa src/core/paths.py (A1) quando existir; senão calcula a raiz local."""
    for module_name in ("src.core.paths", "core.paths"):
        try:
            module = importlib.import_module(module_name)
            base = getattr(module, "BASE", None)
            if base:
                return Path(base)
        except Exception:
            continue
    return None


def _core_export_dir() -> Path | None:
    """Usa ``EXPORT_DIR`` de src/core/paths.py (A1) quando existir."""
    for module_name in ("src.core.paths", "core.paths"):
        try:
            module = importlib.import_module(module_name)
            export_dir = getattr(module, "EXPORT_DIR", None)
            if export_dir:
                return Path(export_dir)
        except Exception:
            continue
    return None


BASE = _core_base() or Path(__file__).resolve().parents[2]
DATA_DIR = BASE / "data"
EXPORT_DIR = _core_export_dir() or DATA_DIR / "exports"
DRIVER_BACKUP_DIR = DATA_DIR / "driver-backups"
DRIVER_HISTORY_FILE = DRIVER_BACKUP_DIR / "history.jsonl"

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

# Referência apenas informativa: a idade de um driver NUNCA o marca como
# "desatualizado". A categoria só muda com problema reportado pelo Windows ou
# com comparação manual feita pelo usuário na página oficial do fabricante.
DRIVER_AGE_LIMIT_YEARS = 3
SNAPSHOT_TTL_SECONDS = 60
PNPUTIL_TIMEOUT = 600
POWERSHELL_TIMEOUT = 120
RESTORE_POINT_TIMEOUT = 300

ALLOWED_CATEGORIES = (
    "atualizados",
    "desatualizados",
    "ausentes",
    "com_erro",
    "incompativeis",
    "nao_verificado",
)

CATEGORY_LABELS = {
    "atualizados": "Atualizados",
    "desatualizados": "Desatualizados",
    "ausentes": "Ausentes",
    "com_erro": "Com erro",
    "incompativeis": "Incompatíveis",
    "nao_verificado": "Não disponível",
    "atualizacoes_disponiveis": "Atualizações disponíveis",
}

# Descrições PT-BR dos ConfigManagerErrorCode mais comuns (documentação Microsoft).
ERROR_CODE_DESCRIPTIONS = {
    0: "O dispositivo está funcionando corretamente.",
    1: "O dispositivo não está configurado corretamente.",
    3: "O driver do dispositivo pode estar corrompido.",
    10: "O dispositivo não pode iniciar.",
    12: "O dispositivo não encontrou recursos livres suficientes.",
    14: "O dispositivo não funciona até o computador ser reiniciado.",
    18: "Reinstale os drivers do dispositivo.",
    19: "O registro do dispositivo está com problema; reinstale o driver.",
    21: "O Windows está removendo o dispositivo.",
    22: "O dispositivo está desativado.",
    24: "O dispositivo está ausente ou não foi instalado corretamente.",
    28: "Os drivers do dispositivo não estão instalados.",
    31: "O Windows não consegue carregar os drivers do dispositivo.",
    32: "O serviço do driver está desativado; outro driver pode estar provendo a função.",
    37: "O Windows não consegue inicializar o driver do dispositivo.",
    39: "O driver está corrompido ou ausente.",
    43: "O dispositivo parou após reportar um problema.",
    52: "O driver não tem assinatura digital verificada.",
}

ABSENT_CODES = {28}
INCOMPATIBLE_CODES = {18, 19, 31, 37, 39, 52}

# Aliases usados para reconhecer a marca do PC ou do fabricante do driver.
BRAND_ALIASES = {
    "lenovo": ("LENOVO", "THINKPAD", "IDEAPAD", "LEGION", "YOGA"),
    "dell": ("DELL", "ALIENWARE"),
    "hp": ("HEWLETT", "HP INC", "HP ", "COMPAQ"),
    "acer": ("ACER", "PREDATOR"),
    "asus": ("ASUS", "ASUSTEK"),
    "samsung": ("SAMSUNG",),
    "msi": ("MICRO-STAR", "MSI"),
    "gigabyte": ("GIGABYTE", "AORUS"),
    "intel": ("INTEL",),
    "amd": ("AMD", "ADVANCED MICRO DEVICES", "ATI"),
    "nvidia": ("NVIDIA",),
    "realtek": ("REALTEK",),
    "microsoft": ("MICROSOFT",),
}

# MARCA -> fonte oficial. Somente URLs oficiais dos fabricantes.
# O Microsoft Update Catalog é a única busca com parâmetro de consulta
# documentado e verificável; por isso é a busca oficial montada pelo módulo.
BRAND_SOURCES = {
    "lenovo": {
        "brand": "Lenovo",
        "kind": "pc",
        "official_url": "https://support.lenovo.com/",
        "tools": ["Lenovo Vantage", "Lenovo System Update"],
        "notes": "Drivers e BIOS no site oficial da Lenovo ou pelo Lenovo Vantage.",
    },
    "dell": {
        "brand": "Dell",
        "kind": "pc",
        "official_url": "https://www.dell.com/support/home/en-us",
        "tools": ["Dell SupportAssist"],
        "notes": "Drivers e BIOS pelo site da Dell ou Dell SupportAssist.",
    },
    "hp": {
        "brand": "HP",
        "kind": "pc",
        "official_url": "https://support.hp.com/us-en/drivers",
        "tools": ["HP Support Assistant"],
        "notes": "Drivers e BIOS pelo site da HP ou HP Support Assistant.",
    },
    "acer": {
        "brand": "Acer",
        "kind": "pc",
        "official_url": "https://www.acer.com/us-en/support",
        "tools": ["Acer Care Center"],
        "notes": "Drivers e BIOS pelo site de suporte da Acer.",
    },
    "asus": {
        "brand": "ASUS",
        "kind": "pc",
        "official_url": "https://www.asus.com/support/download-center/",
        "tools": ["MyASUS"],
        "notes": "Drivers e BIOS pelo site da ASUS ou MyASUS.",
    },
    "samsung": {
        "brand": "Samsung",
        "kind": "pc",
        "official_url": "https://www.samsung.com/us/support/downloads/",
        "tools": ["Samsung Update"],
        "notes": "Drivers pelo site de suporte da Samsung.",
    },
    "msi": {
        "brand": "MSI",
        "kind": "pc",
        "official_url": "https://www.msi.com/support/download/",
        "tools": ["MSI Center"],
        "notes": "Drivers e BIOS pelo site da MSI ou MSI Center.",
    },
    "gigabyte": {
        "brand": "Gigabyte",
        "kind": "pc",
        "official_url": "https://www.gigabyte.com/Support",
        "tools": ["Gigabyte Control Center"],
        "notes": "Drivers e BIOS pelo site da Gigabyte.",
    },
    "intel": {
        "brand": "Intel",
        "kind": "component",
        "official_url": "https://www.intel.com/content/www/us/en/download-center.html",
        "tools": ["Intel Driver & Support Assistant"],
        "notes": "Drivers Intel pela Central de Downloads oficial ou Intel Driver & Support Assistant.",
    },
    "amd": {
        "brand": "AMD",
        "kind": "component",
        "official_url": "https://www.amd.com/en/support",
        "tools": ["AMD Software: Adrenalin Edition"],
        "notes": "Drivers AMD pelo site oficial de suporte.",
    },
    "nvidia": {
        "brand": "NVIDIA",
        "kind": "component",
        "official_url": "https://www.nvidia.com/Download/index.aspx",
        "tools": ["NVIDIA App"],
        "notes": "Drivers NVIDIA pelo site oficial de download.",
    },
    "realtek": {
        "brand": "Realtek",
        "kind": "component",
        "official_url": "https://www.realtek.com/Download/List?cate_id=593",
        "tools": ["Instalador oficial da Realtek"],
        "notes": "Downloads oficiais da Realtek (áudio HD; rede também no site da Realtek).",
    },
    "microsoft": {
        "brand": "Microsoft",
        "kind": "component",
        "official_url": "https://www.catalog.update.microsoft.com/",
        "tools": ["Windows Update"],
        "notes": "Catálogo oficial de atualizações da Microsoft.",
    },
}

MICROSOFT_CATALOG_BASE = "https://www.catalog.update.microsoft.com/Search.aspx?q="

# Ordem de exibição das fontes oficiais; o fabricante detectado do PC vai
# para a frente desta lista em _ordered_source_entries().
SOURCE_ORDER = (
    "lenovo",
    "dell",
    "hp",
    "acer",
    "asus",
    "intel",
    "amd",
    "nvidia",
    "realtek",
    "microsoft",
    "samsung",
    "msi",
    "gigabyte",
)

# Marcas de componente que aparecem nos drivers instalados deste PC.
COMPONENT_BRANDS = {"intel", "amd", "nvidia", "realtek", "microsoft"}

# Orientação manual de BIOS/UEFI (nunca automatizada).
BIOS_MANUAL_HINTS = {
    "lenovo": {"setup_key": "F2 (ou Fn+F2)", "boot_key": "F12", "tool": "Lenovo Vantage / BIOS Update Utility oficial"},
    "dell": {"setup_key": "F2", "boot_key": "F12", "tool": "Dell SupportAssist / página de drivers oficial"},
    "hp": {"setup_key": "F10", "boot_key": "Esc (menu de inicialização)", "tool": "HP Support Assistant"},
    "acer": {"setup_key": "F2", "boot_key": "F12", "tool": "Acer Care Center"},
    "asus": {"setup_key": "F2 ou Del", "boot_key": "Esc", "tool": "MyASUS / utilitário oficial de BIOS"},
    "samsung": {"setup_key": "F2", "boot_key": "F12", "tool": "Samsung Update"},
    "msi": {"setup_key": "Del", "boot_key": "F11", "tool": "MSI Center"},
    "gigabyte": {"setup_key": "Del", "boot_key": "F12", "tool": "Gigabyte Control Center / @BIOS"},
    "generic": {"setup_key": "Del ou F2", "boot_key": "F12 ou Esc", "tool": "utilitário oficial do fabricante"},
}

# ---------------------------------------------------------------------------
# Utilidades gerais
# ---------------------------------------------------------------------------


def is_admin() -> bool:
    """True somente quando o processo tem privilégio de administrador."""
    if os.name != "nt":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _decode_output(data: bytes) -> str:
    """Decodifica saída do console Windows (UTF-8, locale ou OEM)."""
    if not data:
        return ""
    candidates = ["utf-8", locale.getpreferredencoding(False), "oem", "cp1252"]
    for encoding in candidates:
        try:
            return data.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("utf-8", errors="replace")


def _run_command(args: list[str], timeout: int = 120) -> dict:
    """Executa um comando local sem janela de console e devolve o resultado."""
    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        process = subprocess.run(
            args,
            capture_output=True,
            timeout=timeout,
            creationflags=creation_flags,
        )
    except FileNotFoundError:
        return {"ok": False, "returncode": None, "stdout": "", "stderr": f"Comando não encontrado: {args[0]}"}
    except subprocess.TimeoutExpired:
        return {"ok": False, "returncode": None, "stdout": "", "stderr": f"Tempo esgotado após {timeout}s."}
    return {
        "ok": process.returncode == 0,
        "returncode": process.returncode,
        "stdout": _decode_output(process.stdout),
        "stderr": _decode_output(process.stderr),
    }


def _powershell() -> str | None:
    return shutil.which("powershell") or shutil.which("pwsh")


def _ps_json(script: str, timeout: int = POWERSHELL_TIMEOUT):
    """Roda um script PowerShell e devolve o JSON (base64 UTF-8, sem mojibake)."""
    powershell = _powershell()
    if not powershell:
        raise RuntimeError("PowerShell não encontrado neste Windows.")
    wrapped = (
        "$ErrorActionPreference = 'Stop'; $ProgressPreference = 'SilentlyContinue'; "
        f"$carbonData = & {{ {script} }}; "
        "$carbonJson = $carbonData | ConvertTo-Json -Depth 6 -Compress; "
        "[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($carbonJson))"
    )
    result = _run_command([powershell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", wrapped], timeout=timeout)
    if not result["ok"]:
        raise RuntimeError(result["stderr"].strip() or "Falha ao executar o PowerShell.")
    encoded = result["stdout"].strip()
    if not encoded:
        raise RuntimeError("PowerShell não devolveu dados.")
    try:
        payload = base64.b64decode(encoded).decode("utf-8")
        return json.loads(payload)
    except (ValueError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Resposta inválida do PowerShell: {exc}") from exc


def _text(value) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    return text


def _as_dict(value) -> dict:
    if isinstance(value, dict):
        return value
    if isinstance(value, list) and value and isinstance(value[0], dict):
        return value[0]
    return {}


def _as_list(value) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


_DATE_MS = re.compile(r"/Date\((-?\d+)(?:[+-]\d+)?\)/")


def _parse_cim_date(value) -> datetime | None:
    """Converte datas vindas do CIM/PowerShell (JSON, DMTF, ISO ou pt-BR)."""
    if not value:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None) if value.tzinfo else value
    text = str(value).strip()
    match = _DATE_MS.search(text)
    if match:
        try:
            # WMI serializa a data em UTC; converter para o fuso local mudaria o dia.
            return datetime.fromtimestamp(int(match.group(1)) / 1000, tz=timezone.utc).replace(tzinfo=None)
        except (ValueError, OSError, OverflowError):
            return None
    match = re.match(r"^(\d{14})", text)
    if match:
        try:
            return datetime.strptime(match.group(1), "%Y%m%d%H%M%S")
        except ValueError:
            return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed.astimezone(timezone.utc).replace(tzinfo=None) if parsed.tzinfo else parsed
    except ValueError:
        pass
    for fmt in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _format_date_pt(moment: datetime | None) -> str:
    return moment.strftime("%d/%m/%Y") if moment else "Não disponível"


def _iso(moment: datetime | None) -> str | None:
    return moment.isoformat(timespec="seconds") if moment else None


def _age_years(moment: datetime) -> float:
    days = (datetime.now() - moment).total_seconds() / 86400
    return max(days, 0) / 365.25


# ---------------------------------------------------------------------------
# Coleta do sistema (somente leitura)
# ---------------------------------------------------------------------------

_SNAPSHOT_CACHE: dict = {"ts": 0.0, "data": None}

_SNAPSHOT_SCRIPT = r"""
$drivers = @(
  Get-CimInstance -ClassName Win32_PnPSignedDriver |
  Select-Object DeviceName, Manufacturer, DriverVersion, DriverDate, DriverProviderName,
    InfName, IsSigned, Signer, DeviceID, DeviceClass
)
$errors = @(
  Get-CimInstance -ClassName Win32_PnPEntity |
  Where-Object { $_.ConfigManagerErrorCode -ne 0 } |
  Select-Object Name, Manufacturer, ConfigManagerErrorCode, Status, DeviceID, PNPClass, Service
)
$computer = Get-CimInstance -ClassName Win32_ComputerSystem |
  Select-Object Manufacturer, Model, SystemFamily, SystemSKUNumber
$bios = Get-CimInstance -ClassName Win32_BIOS |
  Select-Object Manufacturer, SMBIOSBIOSVersion, ReleaseDate, SerialNumber
$board = Get-CimInstance -ClassName Win32_BaseBoard | Select-Object Manufacturer, Product
$product = Get-CimInstance -ClassName Win32_ComputerSystemProduct |
  Select-Object Vendor, Name, IdentifyingNumber
$os = Get-CimInstance -ClassName Win32_OperatingSystem | Select-Object Caption, Version, BuildNumber
[ordered]@{
  drivers = $drivers
  errors = $errors
  computer = $computer
  bios = $bios
  board = $board
  product = $product
  os = $os
}
"""


def _system_snapshot(force: bool = False) -> dict:
    """Coleta (com cache curto) drivers, erros, PC, BIOS, placa-mãe e SO."""
    now = time.time()
    cached = _SNAPSHOT_CACHE.get("data")
    if not force and cached is not None and (now - _SNAPSHOT_CACHE["ts"]) < SNAPSHOT_TTL_SECONDS:
        return cached
    raw = _ps_json(_SNAPSHOT_SCRIPT)
    if not isinstance(raw, dict):
        raw = _as_dict(raw)
    snapshot = {
        "drivers": _as_list(raw.get("drivers")),
        "errors": _as_list(raw.get("errors")),
        "computer": _as_dict(raw.get("computer")),
        "bios": _as_dict(raw.get("bios")),
        "board": _as_dict(raw.get("board")),
        "product": _as_dict(raw.get("product")),
        "os": _as_dict(raw.get("os")),
        "collected_at": datetime.now().isoformat(timespec="seconds"),
    }
    _SNAPSHOT_CACHE["data"] = snapshot
    _SNAPSHOT_CACHE["ts"] = now
    return snapshot


def _clear_snapshot_cache() -> None:
    _SNAPSHOT_CACHE["data"] = None
    _SNAPSHOT_CACHE["ts"] = 0.0


# ---------------------------------------------------------------------------
# Marca e fontes oficiais
# ---------------------------------------------------------------------------


def detect_brand(manufacturer: str, model: str = "") -> str | None:
    """Reconhece a marca a partir do fabricante/modelo (texto normalizado)."""
    haystack = f"{_text(manufacturer)} {_text(model)}".upper()
    if not haystack.strip():
        return None
    for brand, aliases in BRAND_ALIASES.items():
        for alias in aliases:
            if alias.upper() in haystack:
                return brand
    return None


def source_for_manufacturer(manufacturer: str) -> dict | None:
    """Fonte oficial correspondente ao fabricante de um driver, se conhecida."""
    brand = detect_brand(manufacturer)
    return BRAND_SOURCES.get(brand) if brand else None


_INVALID_SERIAL_VALUES = {
    "",
    "0",
    "NA",
    "N/A",
    "NONE",
    "OEM",
    "UNKNOWN",
    "NOT APPLICABLE",
    "DEFAULT STRING",
    "SYSTEM SERIAL NUMBER",
    "TO BE FILLED BY O.E.M.",
    "TO BE FILLED BY OEM",
}


def _clean_serial(value) -> str:
    """Normaliza o serial do PC; valores genéricos de OEM viram string vazia."""
    text = _text(value)
    return "" if text.upper() in _INVALID_SERIAL_VALUES else text


def _ordered_source_entries(pc: dict) -> list[dict]:
    """Fontes oficiais em ordem de prioridade para este PC.

    O fabricante detectado do notebook vem primeiro; as demais marcas
    (componentes e outros fabricantes) mantêm uma ordem estável.
    """
    brand = pc.get("brand")
    ordered_keys: list[str] = []
    if brand in BRAND_SOURCES:
        ordered_keys.append(brand)
    for key in SOURCE_ORDER:
        if key not in ordered_keys and key in BRAND_SOURCES:
            ordered_keys.append(key)
    for key in BRAND_SOURCES:
        if key not in ordered_keys:
            ordered_keys.append(key)

    entries: list[dict] = []
    for key in ordered_keys:
        source = BRAND_SOURCES[key]
        entry = {
            "key": key,
            "brand": source["brand"],
            "kind": source["kind"],
            "official_url": source["official_url"],
            "tools": list(source.get("tools") or []),
            "notes": source.get("notes", ""),
            "pc_match": key == brand,
        }
        if key == brand:
            serial = pc.get("serial") or "Não disponível"
            model = pc.get("model") or "Não disponível"
            entry["serial"] = serial
            entry["model"] = model
            entry["search_hint"] = (
                f"Informe o serial {serial} ou o modelo {model} na página da {source['brand']}."
                if serial != "Não disponível"
                else f"Informe o modelo {model} na página da {source['brand']}."
            )
        entries.append(entry)
    return entries


def build_search_links(brand: str | None, query: str = "") -> list[dict]:
    """Monta links oficiais de consulta (página do fabricante + catálogo MS)."""
    links: list[dict] = []
    seen: set[str] = set()
    source = BRAND_SOURCES.get(brand) if brand else None
    if source:
        links.append({
            "label": f"Página oficial - {source['brand']}",
            "url": source["official_url"],
            "kind": "oficial",
        })
        seen.add(source["official_url"])
    clean_query = _text(query)
    catalog_url = MICROSOFT_CATALOG_BASE + quote_plus(clean_query) if clean_query else "https://www.catalog.update.microsoft.com/"
    if catalog_url not in seen:
        links.append({
            "label": "Microsoft Update Catalog (busca oficial)",
            "url": catalog_url,
            "kind": "busca",
        })
    return links


def driver_sources() -> dict:
    """Mapa MARCA -> fonte oficial + lista ordenada para o PC atual (GET).

    O fabricante do notebook detectado aparece primeiro em ``sources``; cada
    item traz a URL oficial aplicável e, quando é o fabricante do PC, o serial
    e o modelo detectados para consulta na página.
    """
    pc = detect_pc()
    entries = _ordered_source_entries(pc)
    return {
        "ok": True,
        "brands": BRAND_SOURCES,
        "sources": entries,
        "ordered": [entry["key"] for entry in entries],
        "priority": entries[0]["key"] if entries else None,
        "pc": pc,
        "search_links": pc.get("search_links", []),
        "message": "Links oficiais; nenhum download ou instalação é feito automaticamente.",
    }


# ---------------------------------------------------------------------------
# Inventário de drivers e dispositivos com erro
# ---------------------------------------------------------------------------


def _normalize_driver(raw: dict) -> dict:
    date_dt = _parse_cim_date(raw.get("DriverDate"))
    signed = raw.get("IsSigned")
    if not isinstance(signed, bool):
        signed = None
    version = _text(raw.get("DriverVersion"))
    return {
        "device": _text(raw.get("DeviceName")) or "Dispositivo sem nome",
        "manufacturer": _text(raw.get("Manufacturer")) or "Não disponível",
        "provider": _text(raw.get("DriverProviderName")) or "Não disponível",
        "version": version or "Não disponível",
        "version_known": bool(version) and version != "0.0.0.0",
        "date": _format_date_pt(date_dt),
        "date_iso": _iso(date_dt),
        "date_dt": date_dt,
        "signed": signed,
        "signature": "Assinado" if signed is True else ("Não assinado" if signed is False else "Não disponível"),
        "signer": _text(raw.get("Signer")) or "Não disponível",
        "inf": _text(raw.get("InfName")) or "Não disponível",
        "class": _text(raw.get("DeviceClass")) or "Não disponível",
        "device_id": _text(raw.get("DeviceID")),
        "error_code": 0,
        "synthetic": False,
    }


def _normalize_error(raw: dict) -> dict:
    try:
        code = int(raw.get("ConfigManagerErrorCode") or 0)
    except (TypeError, ValueError):
        code = 0
    return {
        "device": _text(raw.get("Name")) or "Dispositivo desconhecido",
        "manufacturer": _text(raw.get("Manufacturer")) or "Não disponível",
        "code": code,
        "code_label": f"Código {code}",
        "description": ERROR_CODE_DESCRIPTIONS.get(
            code, "Código não catalogado; consulte a documentação da Microsoft."
        ),
        "status": _text(raw.get("Status")) or "Não disponível",
        "class": _text(raw.get("PNPClass")) or "Não disponível",
        "service": _text(raw.get("Service")) or "Não disponível",
        "device_id": _text(raw.get("DeviceID")),
    }


def _classify(driver: dict) -> tuple[str, str]:
    """Categoria + motivo, sempre a partir de dados reais do Windows.

    A idade do driver é apenas informativa: NUNCA gera a categoria
    "desatualizados", porque isso exigiria comparar com a versão publicada na
    página oficial do fabricante (comparação manual, não feita aqui).
    """
    code = driver.get("error_code") or 0
    if code in ABSENT_CODES or not driver.get("version_known"):
        return "ausentes", "Drivers não instalados (código 28) ou versão de driver ausente."
    if code in INCOMPATIBLE_CODES:
        return "incompativeis", f"ConfigManagerErrorCode {code}: driver incompatível/corrompido/sem assinatura."
    if code:
        return "com_erro", f"ConfigManagerErrorCode {code}: {ERROR_CODE_DESCRIPTIONS.get(code, 'erro reportado pelo Windows.')}"
    if driver.get("signed") is False:
        return "incompativeis", "Driver sem assinatura digital verificada."
    date_dt = driver.get("date_dt")
    if date_dt is None:
        return "nao_verificado", "Data do driver não disponível; idade não verificável."
    age = _age_years(date_dt)
    if age >= DRIVER_AGE_LIMIT_YEARS:
        return "atualizados", (
            f"Sem problema reportado pelo Windows. A data do driver é antiga ({age:.1f} ano(s)), "
            "mas idade sozinha NÃO indica desatualização: compare na página oficial se quiser."
        )
    return "atualizados", "Assinado e sem problema reportado pelo Windows."


def _attach_official_links(driver: dict) -> None:
    """Fonte oficial do fabricante; senão, busca no catálogo oficial da Microsoft."""
    source = source_for_manufacturer(driver.get("manufacturer", ""))
    catalog_url = MICROSOFT_CATALOG_BASE + quote_plus(
        f"{driver.get('manufacturer', '')} {driver.get('device', '')}".strip()
    )
    driver["vendor_brand"] = source["brand"] if source else None
    driver["vendor_url"] = source["official_url"] if source else None
    if source and source["brand"] == "Microsoft":
        # Para drivers Microsoft a busca no catálogo é mais útil que a home.
        driver["vendor_url"] = catalog_url
    driver["catalog_url"] = catalog_url
    driver["official_url"] = driver["vendor_url"] or catalog_url


def _public_driver(driver: dict) -> dict:
    """Remove campos internos (datetime) antes de serializar para a UI."""
    return {key: value for key, value in driver.items() if key != "date_dt"}


_MODEL_TOKEN_MIN_LENGTH = 4
_MODEL_TOKEN_STOPWORDS = {
    "ACER", "AMD", "ASUS", "COMPUTER", "CORPORATION", "DEFAULT", "DELL",
    "GIGABYTE", "HEWLETT", "INC", "INTEL", "LAPTOP", "LENOVO", "MICROSOFT",
    "MSI", "NVIDIA", "NOTEBOOK", "PACKARD", "PRODUCT", "SAMSUNG", "STANDARD",
    "SYSTEM",
}


def _pc_model_tokens(pc: dict) -> list[str]:
    """Palavras do modelo/família do PC usadas para casar com um driver."""
    tokens: list[str] = []
    for part in (pc.get("model"), pc.get("family")):
        text = _text(part)
        if not text or text == "Não disponível":
            continue
        for token in re.split(r"[^0-9A-Za-z]+", text.upper()):
            if len(token) < _MODEL_TOKEN_MIN_LENGTH or token in _MODEL_TOKEN_STOPWORDS:
                continue
            if token not in tokens:
                tokens.append(token)
    return tokens


def _driver_brand(driver: dict) -> str | None:
    """Marca do driver (fabricante ou provedor), quando reconhecida."""
    return detect_brand(driver.get("manufacturer", "")) or detect_brand(driver.get("provider", ""))


def _driver_matches_pc(driver: dict, pc: dict, model_tokens: list[str]) -> bool:
    """True quando o driver é do fabricante ou do modelo deste PC."""
    pc_brand = pc.get("brand")
    if pc_brand and pc_brand != "Não disponível" and _driver_brand(driver) == pc_brand:
        return True
    haystack = " ".join(
        _text(driver.get(key)) for key in ("device", "manufacturer", "provider")
    ).upper()
    return any(token in haystack for token in model_tokens)


def _driver_priority(driver: dict, pc_match: bool) -> tuple[int, str]:
    """Prioridade de exibição: problema > modelo do PC > componente > outro."""
    if driver.get("error_code"):
        return 0, "problema"
    if pc_match:
        return 1, "modelo"
    if _driver_brand(driver) in COMPONENT_BRANDS:
        return 2, "componente"
    return 3, "outro"


def list_drivers(force: bool = False) -> dict:
    """Inventário real dos drivers deste PC, já categorizado e priorizado."""
    snapshot = _system_snapshot(force=force)
    drivers = [_normalize_driver(raw) for raw in snapshot["drivers"]]
    errors = [_normalize_error(raw) for raw in snapshot["errors"]]
    pc = detect_pc(snapshot)
    model_tokens = _pc_model_tokens(pc)

    error_by_id: dict[str, dict] = {}
    for error in errors:
        key = (error.get("device_id") or "").upper()
        if key and key not in error_by_id:
            error_by_id[key] = error

    for driver in drivers:
        error = error_by_id.get((driver.get("device_id") or "").upper())
        if error:
            driver["error_code"] = error["code"]
        _attach_official_links(driver)
        category, reason = _classify(driver)
        driver["category"] = category
        driver["category_label"] = CATEGORY_LABELS.get(category, category)
        driver["category_reason"] = reason

    # Dispositivos com erro que nem aparecem no inventário (ex.: código 28).
    known_ids = {(driver.get("device_id") or "").upper() for driver in drivers}
    for error in errors:
        key = (error.get("device_id") or "").upper()
        if not key or key in known_ids:
            continue
        synthetic = {
            "device": error["device"],
            "manufacturer": error["manufacturer"],
            "provider": "Não disponível",
            "version": "Não disponível",
            "version_known": False,
            "date": "Não disponível",
            "date_iso": None,
            "signed": None,
            "signature": "Não disponível",
            "signer": "Não disponível",
            "inf": "Não disponível",
            "class": error["class"],
            "device_id": error["device_id"],
            "error_code": error["code"],
            "synthetic": True,
        }
        category, reason = _classify(synthetic)
        synthetic["category"] = category
        synthetic["category_label"] = CATEGORY_LABELS.get(category, category)
        synthetic["category_reason"] = reason
        _attach_official_links(synthetic)
        drivers.append(synthetic)

    # Prioriza o que importa para ESTE modelo: problemas do Windows primeiro,
    # depois drivers do fabricante/modelo do PC, componentes e o restante.
    for driver in drivers:
        pc_match = _driver_matches_pc(driver, pc, model_tokens)
        rank, label = _driver_priority(driver, pc_match)
        driver["pc_match"] = pc_match
        driver["priority"] = rank
        driver["priority_label"] = label

    drivers.sort(key=lambda item: (item["priority"], item["category"], item["device"].casefold()))

    categories = {key: 0 for key in ALLOWED_CATEGORIES}
    for driver in drivers:
        categories[driver["category"]] = categories.get(driver["category"], 0) + 1
    categories["atualizacoes_disponiveis"] = "Não disponível"

    return {
        "ok": True,
        "pc": pc,
        "drivers": [_public_driver(driver) for driver in drivers],
        "errors": errors,
        "categories": categories,
        "category_labels": CATEGORY_LABELS,
        "counts": {"drivers": len(drivers), "errors": len(errors)},
        "priority": {
            "pc_brand": pc.get("brand_label", "Não disponível"),
            "model_tokens": model_tokens,
            "matched_drivers": sum(1 for driver in drivers if driver.get("pc_match")),
        },
        "updates_available": "Não disponível",
        "notes": [
            "Nenhum driver é baixado ou instalado automaticamente.",
            "'Atualizações disponíveis' exige consultar a fonte oficial: Não disponível.",
            "'Atualizados' significa sem problema reportado pelo Windows; não é comparação de versão.",
            "'Desatualizado' nunca é concluído só pela idade: exige problema do Windows ou comparação manual na fonte oficial.",
            f"A idade do driver ({DRIVER_AGE_LIMIT_YEARS}+ anos) é apenas informativa.",
            "Categorias são baseadas em dados reais do Windows (erro, assinatura, versão e data).",
        ],
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }


def list_error_devices(force: bool = False) -> dict:
    """Dispositivos com ConfigManagerErrorCode diferente de zero."""
    snapshot = _system_snapshot(force=force)
    errors = [_normalize_error(raw) for raw in snapshot["errors"]]
    return {"ok": True, "errors": errors, "count": len(errors)}


def detect_pc(snapshot: dict | None = None) -> dict:
    """Detecta fabricante, modelo e serial do PC (WMI) e a fonte oficial.

    A fonte do fabricante do notebook é priorizada e, quando conhecida, leva o
    serial e o modelo detectados para consulta na página oficial.
    """
    snap = snapshot or _system_snapshot()
    computer = snap.get("computer") or {}
    board = snap.get("board") or {}
    bios = snap.get("bios") or {}
    product = snap.get("product") or {}
    os_info = snap.get("os") or {}

    manufacturer = _text(computer.get("Manufacturer")) or "Não disponível"
    model = _text(computer.get("Model")) or "Não disponível"
    board_manufacturer = _text(board.get("Manufacturer"))
    board_product = _text(board.get("Product"))
    serial = (
        _clean_serial(bios.get("SerialNumber"))
        or _clean_serial(product.get("IdentifyingNumber"))
        or "Não disponível"
    )

    brand = detect_brand(manufacturer, model) or detect_brand(board_manufacturer, board_product)
    source = dict(BRAND_SOURCES[brand]) if brand in BRAND_SOURCES else None
    if source:
        source["pc_match"] = True
        source["serial"] = serial
        source["model"] = model
        source["query"] = " ".join(part for part in (serial, model) if part != "Não disponível")
        source["search_hint"] = (
            f"Informe o serial {serial} ou o modelo {model} na página da {source['brand']}."
            if serial != "Não disponível"
            else f"Informe o modelo {model} na página da {source['brand']}."
        )
    query = " ".join(part for part in (manufacturer, model) if part and part != "Não disponível")

    return {
        "manufacturer": manufacturer,
        "model": model,
        "serial": serial,
        "family": _text(computer.get("SystemFamily")) or "Não disponível",
        "sku": _text(computer.get("SystemSKUNumber")) or "Não disponível",
        "board": {
            "manufacturer": board_manufacturer or "Não disponível",
            "product": board_product or "Não disponível",
        },
        "bios": {
            "manufacturer": _text(bios.get("Manufacturer")) or "Não disponível",
            "version": _text(bios.get("SMBIOSBIOSVersion")) or "Não disponível",
            "release_date": _format_date_pt(_parse_cim_date(bios.get("ReleaseDate"))),
        },
        "os": {
            "caption": _text(os_info.get("Caption")) or "Não disponível",
            "version": _text(os_info.get("Version")) or "Não disponível",
            "build": _text(os_info.get("BuildNumber")) or "Não disponível",
        },
        "brand": brand or "Não disponível",
        "brand_label": source["brand"] if source else "Não disponível",
        "source": source or "Não disponível",
        "source_url": source["official_url"] if source else None,
        "search_links": build_search_links(brand, query),
    }


# ---------------------------------------------------------------------------
# Histórico (JSONL local + encaminhamento para o banco central quando existir)
# ---------------------------------------------------------------------------


def _forward_history(record: dict) -> bool:
    """Registra também no histórico central (src/core/db.py) quando disponível."""
    undo = record.get("undo") or {}
    undo_json = json.dumps(undo, ensure_ascii=False) if undo else None
    for module_name in ("src.core.db", "core.db"):
        try:
            module = importlib.import_module(module_name)
            add_history = getattr(module, "add_history", None)
            if add_history:
                add_history(record.get("action", ""), record.get("detail", ""), undo_json, record.get("status", "ok"))
                add_driver_backup = getattr(module, "add_driver_backup", None)
                if add_driver_backup and record.get("action") == "driver_backup" and record.get("status") == "ok":
                    backup_path = undo.get("path")
                    if backup_path:
                        add_driver_backup(backup_path, record.get("detail", ""))
                return True
        except Exception:
            continue
    return False


def _history_add(action: str, detail: str, undo: dict | None = None, status: str = "ok") -> dict:
    record = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "action": action,
        "detail": detail,
        "undo": undo,
        "status": status,
    }
    try:
        DRIVER_BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        with open(DRIVER_HISTORY_FILE, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        pass
    record["central_history"] = _forward_history(record)
    return record


def driver_history(payload: dict | None = None) -> dict:
    """Últimas ações do Centro de Drivers (mais recentes primeiro)."""
    limit = 50
    if isinstance(payload, dict):
        try:
            limit = max(1, min(int(payload.get("limit", limit)), 200))
        except (TypeError, ValueError):
            limit = 50
    entries: list[dict] = []
    if DRIVER_HISTORY_FILE.exists():
        try:
            with open(DRIVER_HISTORY_FILE, "r", encoding="utf-8") as handle:
                for line in handle:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entries.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
        except OSError:
            entries = []
    entries.reverse()
    return {"ok": True, "entries": entries[:limit], "count": len(entries)}


# ---------------------------------------------------------------------------
# Backup e restauração de drivers (pnputil; administrador; confirmação)
# ---------------------------------------------------------------------------


def _export_drivers(destination: Path) -> dict:
    destination.mkdir(parents=True, exist_ok=True)
    result = _run_command(["pnputil", "/export-driver", "*", str(destination)], timeout=PNPUTIL_TIMEOUT)
    inf_files = sorted(destination.rglob("*.inf"))
    return {
        "ok": result["ok"],
        "returncode": result["returncode"],
        "output": (result["stdout"] + ("\n" + result["stderr"] if result["stderr"] else "")).strip(),
        "inf_count": len(inf_files),
    }


def backup_drivers(payload: dict | None = None) -> dict:
    """Exporta todos os drivers para data/driver-backups (exige administrador)."""
    if not is_admin():
        return {
            "ok": False,
            "admin": True,
            "message": "O backup de drivers exige privilégios de administrador. Nada foi executado.",
        }
    stamp = time.strftime("%Y%m%d-%H%M%S")
    destination = DRIVER_BACKUP_DIR / f"backup-{stamp}"
    suffix = 1
    while destination.exists():
        destination = DRIVER_BACKUP_DIR / f"backup-{stamp}-{suffix}"
        suffix += 1
    result = _export_drivers(destination)
    if not result["ok"] or result["inf_count"] == 0:
        if result["inf_count"] == 0:
            shutil.rmtree(destination, ignore_errors=True)
        detail = f"Backup de drivers falhou em {destination.name}: {result['output'][-500:] or 'nenhum INF exportado'}"
        _history_add("driver_backup", detail, {"backup": destination.name}, "error")
        return {
            "ok": False,
            "admin": True,
            "backup": destination.name,
            "path": str(destination) if destination.exists() else None,
            "inf_count": result["inf_count"],
            "output": result["output"][-4000:],
            "message": "Backup não concluído. Veja a saída do pnputil.",
        }
    detail = f"Backup de drivers em {destination.name}: {result['inf_count']} INF exportado(s)."
    _history_add("driver_backup", detail, {"backup": destination.name, "path": str(destination)}, "ok")
    return {
        "ok": True,
        "admin": True,
        "backup": destination.name,
        "path": str(destination),
        "inf_count": result["inf_count"],
        "output": result["output"][-4000:],
        "message": detail,
    }


def list_backups() -> dict:
    """Lista os backups existentes (sem criar pastas)."""
    backups: list[dict] = []
    if DRIVER_BACKUP_DIR.is_dir():
        for folder in sorted(DRIVER_BACKUP_DIR.iterdir(), key=lambda item: item.name, reverse=True):
            if not folder.is_dir() or folder.name.startswith("."):
                continue
            inf_files = list(folder.rglob("*.inf"))
            total = 0
            for path in folder.rglob("*"):
                try:
                    if path.is_file():
                        total += path.stat().st_size
                except OSError:
                    continue
            try:
                created = datetime.fromtimestamp(folder.stat().st_mtime).isoformat(timespec="seconds")
            except OSError:
                created = None
            backups.append({
                "name": folder.name,
                "path": str(folder),
                "inf_count": len(inf_files),
                "size_bytes": total,
                "created": created,
                "pre_restore": folder.name.startswith("pre-restore-"),
                "usable": bool(inf_files),
            })
    return {
        "ok": True,
        "backups": backups,
        "count": len(backups),
        "directory": str(DRIVER_BACKUP_DIR),
        "admin": is_admin(),
    }


def _create_restore_point(description: str = "Carbon Pulse - ponto de restauracao") -> dict:
    """Cria um ponto de restauração do Windows com ``Checkpoint-Computer``.

    Devolve ``ok`` e, quando falha, a mensagem real do Windows (nada é
    escondido nem substituído por um texto genérico).
    """
    powershell = _powershell()
    if not powershell:
        return {"ok": False, "message": "PowerShell não encontrado neste Windows."}
    safe_description = " ".join(_text(description).split())[:120].replace("'", "''")
    safe_description = safe_description or "Carbon Pulse"
    script = (
        f"Checkpoint-Computer -Description '{safe_description}' "
        "-RestorePointType MODIFY_SETTINGS"
    )
    result = _run_command(
        [powershell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
        timeout=RESTORE_POINT_TIMEOUT,
    )
    if result["ok"]:
        return {
            "ok": True,
            "returncode": result["returncode"],
            "message": "Ponto de restauração criado.",
        }
    output = (result["stderr"] or result["stdout"]).strip()
    return {
        "ok": False,
        "returncode": result["returncode"],
        "message": output[-600:] or "Checkpoint-Computer falhou sem mensagem do Windows.",
    }


def restore_point(payload: dict | None = None) -> dict:
    """Cria ponto de restauração do Windows (POST; administrador + confirmação).

    Só executa com ``confirm=True`` no payload E privilégio de administrador.
    Caso o Windows recuse, devolve ``ok: false`` com a mensagem real.
    """
    payload = payload or {}
    if payload.get("confirm") is not True:
        return {
            "ok": False,
            "admin": is_admin(),
            "message": "Confirmação explícita necessária (confirm=true). Nenhum ponto de restauração foi criado.",
        }
    if not is_admin():
        return {
            "ok": False,
            "admin": True,
            "message": "Criar ponto de restauração exige privilégios de administrador. Nada foi executado.",
        }
    description = _text(payload.get("description")) or "Carbon Pulse - ponto de restauracao"
    result = _create_restore_point(description)
    _history_add(
        "restore_point",
        result["message"][:300],
        {"description": description},
        "ok" if result["ok"] else "error",
    )
    return {
        "ok": result["ok"],
        "admin": True,
        "restore_point": result,
        "message": result["message"],
    }


def restore_drivers(payload: dict | None = None) -> dict:
    """Restaura um backup com pnputil /add-driver /install.

    Exige ``confirm=True``, nome de backup existente e administrador. Antes de
    instalar, tenta ponto de restauração e exporta o estado atual (snapshot).
    """
    payload = payload or {}
    if payload.get("confirm") is not True:
        return {
            "ok": False,
            "message": "Confirmação explícita necessária (confirm=true). Nenhum driver foi instalado.",
        }
    name = _text(payload.get("backup"))
    if not name:
        return {"ok": False, "message": "Informe o nome do backup a restaurar. Nada foi instalado."}
    try:
        base = DRIVER_BACKUP_DIR.resolve()
        folder = (DRIVER_BACKUP_DIR / name).resolve()
        folder.relative_to(base)
    except (ValueError, OSError):
        return {"ok": False, "message": "Backup inválido (fora de data/driver-backups). Nada foi instalado."}
    if not folder.is_dir():
        return {"ok": False, "message": f"Backup não encontrado: {name}. Nada foi instalado."}
    inf_files = sorted(folder.rglob("*.inf"))
    if not inf_files:
        return {"ok": False, "message": "O backup não contém arquivos .inf. Nada foi instalado."}
    if not is_admin():
        return {
            "ok": False,
            "admin": True,
            "message": "A restauração de drivers exige privilégios de administrador. Nada foi instalado.",
        }

    restore_point = _create_restore_point()

    stamp = time.strftime("%Y%m%d-%H%M%S")
    snapshot_dir = DRIVER_BACKUP_DIR / f"pre-restore-{stamp}"
    snapshot = _export_drivers(snapshot_dir)
    if not snapshot["ok"]:
        _history_add(
            "driver_restore",
            f"Restauração de {name} abortada: snapshot do estado atual falhou.",
            {"backup": name, "snapshot": snapshot_dir.name},
            "error",
        )
        return {
            "ok": False,
            "admin": True,
            "restore_point": restore_point,
            "snapshot": snapshot_dir.name,
            "message": "Restauração abortada: não foi possível salvar o estado atual dos drivers antes. Nada foi instalado.",
            "output": snapshot["output"][-2000:],
        }

    results = []
    installed = 0
    failed = 0
    for inf_file in inf_files:
        result = _run_command(["pnputil", "/add-driver", str(inf_file), "/install"], timeout=PNPUTIL_TIMEOUT)
        item = {
            "inf": inf_file.name,
            "ok": result["ok"],
            "returncode": result["returncode"],
            "output": (result["stdout"] + ("\n" + result["stderr"] if result["stderr"] else "")).strip()[-1000:],
        }
        results.append(item)
        if result["ok"]:
            installed += 1
        else:
            failed += 1
            break  # não continua instalando depois de uma falha

    ok = failed == 0 and installed > 0
    detail = (
        f"Restauração de {name}: {installed} driver(s) instalado(s)"
        + (f", {failed} falha(s)." if failed else ".")
    )
    _history_add(
        "driver_restore",
        detail,
        {"backup": name, "snapshot": snapshot_dir.name, "restore_point": restore_point.get("ok")},
        "ok" if ok else "error",
    )
    _clear_snapshot_cache()
    return {
        "ok": ok,
        "admin": True,
        "backup": name,
        "snapshot": snapshot_dir.name,
        "restore_point": restore_point,
        "installed": installed,
        "failed": failed,
        "results": results,
        "message": detail,
    }


# ---------------------------------------------------------------------------
# BIOS/UEFI (somente orientação)
# ---------------------------------------------------------------------------


def bios_guidance() -> dict:
    """Orientação manual de BIOS/UEFI. Nada é automatizado."""
    pc = detect_pc()
    brand = pc.get("brand") if pc.get("brand") in BIOS_MANUAL_HINTS else "generic"
    hints = BIOS_MANUAL_HINTS.get(brand) or BIOS_MANUAL_HINTS["generic"]
    source = BRAND_SOURCES.get(brand)
    return {
        "ok": True,
        "automated": False,
        "admin": False,
        "message": "BIOS/UEFI: apenas orientação. O Carbon Pulse nunca atualiza a BIOS automaticamente.",
        "brand": pc.get("brand_label", "Não disponível"),
        "current": pc.get("bios"),
        "official_url": source["official_url"] if source else None,
        "setup_key": hints["setup_key"],
        "boot_key": hints["boot_key"],
        "tool": hints["tool"],
        "steps": [
            "Anote a versão atual da BIOS exibida acima.",
            "Baixe a atualização somente na página oficial do fabricante.",
            "Conecte o carregador e mantenha o PC ligado durante todo o processo.",
            "Execute o utilitário oficial seguindo as instruções do fabricante.",
        ],
        "warnings": [
            "Atualização de BIOS é manual e tem risco de inutilizar o equipamento.",
            "Nunca interrompa a gravação da BIOS nem desligue o PC durante o processo.",
        ],
    }


# ---------------------------------------------------------------------------
# Relatório em texto (EXPORT_DIR)
# ---------------------------------------------------------------------------


def _report_driver_lines(number: int, driver: dict) -> list[str]:
    """Linhas de um driver dentro do relatório em texto."""
    status = f"{driver.get('category_label') or driver.get('category')}: {driver.get('category_reason') or ''}".strip()
    if driver.get("error_code"):
        status += f" (ConfigManagerErrorCode {driver['error_code']})"
    return [
        f"[{number:03d}] {driver.get('device') or 'Dispositivo sem nome'}",
        f"      Fabricante: {driver.get('manufacturer')} | Provedor: {driver.get('provider')}",
        f"      Versão: {driver.get('version')} | Data: {driver.get('date')} | Assinatura: {driver.get('signature')}",
        f"      INF: {driver.get('inf')} | Classe: {driver.get('class')} | Prioridade: {driver.get('priority_label', 'outro')}",
        f"      Situação: {status}",
        f"      Fonte oficial: {driver.get('official_url')}",
    ]


def _report_content(inventory: dict, sources: list[dict]) -> str:
    """Monta o texto completo do relatório do Centro de Drivers."""
    pc = inventory.get("pc") or {}
    drivers = inventory.get("drivers") or []
    errors = inventory.get("errors") or []
    categories = inventory.get("categories") or {}
    os_info = pc.get("os") or {}
    bios = pc.get("bios") or {}
    board = pc.get("board") or {}
    priority = inventory.get("priority") or {}
    generated = datetime.now().strftime("%d/%m/%Y %H:%M:%S")

    lines = [
        "CARBON PULSE v0.2 - CENTRO DE DRIVERS",
        "Relatório gerado pelo Carbon Pulse (@estais_bem_morto)",
        f"Gerado em: {generated}",
        f"Administrador: {'Sim' if is_admin() else 'Não'}",
        "",
        "=" * 64,
        "[PC]",
        "=" * 64,
        f"Fabricante : {pc.get('manufacturer')}",
        f"Modelo     : {pc.get('model')}",
        f"Família    : {pc.get('family')}",
        f"Serial     : {pc.get('serial')}",
        f"SKU        : {pc.get('sku')}",
        f"Placa-mãe  : {board.get('manufacturer')} {board.get('product')}",
        f"BIOS       : {bios.get('version')} ({bios.get('release_date')})",
        f"Windows    : {os_info.get('caption')} {os_info.get('version')} (build {os_info.get('build')})",
        f"Fabricante priorizado: {pc.get('brand_label')}",
        "",
        "=" * 64,
        "[RESUMO]",
        "=" * 64,
        f"Drivers inventariados : {len(drivers)}",
        f"Dispositivos com erro : {len(errors)}",
        "Atualizações disponíveis: Não disponível (exige comparação manual na fonte oficial)",
        f"Drivers ligados ao fabricante/modelo: {priority.get('matched_drivers', 0)}",
        "Categorias:",
    ]
    for key in ALLOWED_CATEGORIES:
        lines.append(f"  - {CATEGORY_LABELS.get(key, key)}: {categories.get(key, 0)}")

    lines.extend(["", "=" * 64, "[PROBLEMAS ENCONTRADOS]", "=" * 64])
    if errors:
        lines.append(f"{len(errors)} dispositivo(s) com ConfigManagerErrorCode diferente de zero:")
        for error in errors:
            lines.extend([
                f"- [Código {error.get('code')}] {error.get('device')}",
                f"  Descrição: {error.get('description')}",
                f"  Fabricante: {error.get('manufacturer')} | Status: {error.get('status')} | Classe: {error.get('class')}",
            ])
    else:
        lines.append("Nenhum problema reportado pelo Windows.")

    lines.extend(["", "=" * 64, "[DRIVERS]", "=" * 64])
    lines.append("Ordem: problemas do Windows, drivers do modelo do PC, componentes e demais.")
    for index, driver in enumerate(drivers, start=1):
        lines.extend(_report_driver_lines(index, driver))
        lines.append("")

    lines.extend(["=" * 64, "[FONTES OFICIAIS]", "=" * 64])
    if sources:
        first = sources[0]
        reason = "fabricante detectado" if first.get("pc_match") else "ordem padrão"
        lines.append(f"Prioridade para este PC: {first.get('brand')} ({reason}).")
        for index, source in enumerate(sources, start=1):
            marker = " <- fabricante deste PC" if source.get("pc_match") else ""
            lines.append(f"{index}. {source.get('brand')}{marker}")
            lines.append(f"   URL: {source.get('official_url')}")
            if source.get("pc_match"):
                lines.append(f"   Serial: {source.get('serial')} | Modelo: {source.get('model')}")
                if source.get("search_hint"):
                    lines.append(f"   Dica: {source.get('search_hint')}")
            if source.get("tools"):
                lines.append(f"   Ferramentas: {', '.join(source['tools'])}")
            if source.get("notes"):
                lines.append(f"   Observação: {source.get('notes')}")
    else:
        lines.append("Não disponível.")

    lines.extend([
        "",
        "=" * 64,
        "[OBSERVAÇÕES]",
        "=" * 64,
        "- Nenhum driver foi baixado ou instalado para gerar este relatório.",
        "- 'Desatualizado' nunca é concluído apenas pela idade do driver: exige",
        "  problema reportado pelo Windows ou comparação manual com a página oficial.",
        "- 'Atualizações disponíveis' não é calculado automaticamente.",
        "- Os links acima são oficiais dos fabricantes; a instalação é sempre manual.",
        "",
    ])
    return "\n".join(lines)


def driver_report(payload: dict | None = None) -> dict:
    """Gera um relatório .txt dos drivers em EXPORT_DIR e devolve o caminho.

    GET gera na hora; POST aceita ``{"force": true}`` para ignorar o cache curto
    do inventário. Nada é baixado ou instalado.
    """
    payload = payload or {}
    try:
        inventory = list_drivers(force=payload.get("force") is True)
    except Exception as exc:
        return {"ok": False, "path": None, "message": f"Não foi possível ler os drivers: {exc}"}
    pc = inventory.get("pc") or detect_pc()
    sources = _ordered_source_entries(pc)
    try:
        EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        destination = EXPORT_DIR / f"drivers-{stamp}.txt"
        suffix = 1
        while destination.exists():
            destination = EXPORT_DIR / f"drivers-{stamp}-{suffix}.txt"
            suffix += 1
        destination.write_text(_report_content(inventory, sources), encoding="utf-8")
    except OSError as exc:
        return {"ok": False, "path": None, "message": f"Não foi possível salvar o relatório em {EXPORT_DIR}: {exc}"}
    size = destination.stat().st_size
    return {
        "ok": True,
        "path": str(destination),
        "filename": destination.name,
        "directory": str(EXPORT_DIR),
        "bytes": size,
        "size": size,
        "drivers": (inventory.get("counts") or {}).get("drivers"),
        "errors": (inventory.get("counts") or {}).get("errors"),
        "message": f"Relatório salvo em {destination}.",
    }


# ---------------------------------------------------------------------------
# Visão geral e rotas
# ---------------------------------------------------------------------------


def drivers_overview() -> dict:
    """Tudo o que a página de drivers precisa numa chamada (GET)."""
    inventory = list_drivers()
    backup_info = list_backups()
    source_entries = _ordered_source_entries(inventory.get("pc") or {})
    inventory["sources"] = {entry["key"]: BRAND_SOURCES[entry["key"]] for entry in source_entries}
    inventory["sources_priority"] = [entry["key"] for entry in source_entries]
    inventory["export_directory"] = str(EXPORT_DIR)
    inventory["backups"] = backup_info["backups"]
    inventory["backup_directory"] = backup_info["directory"]
    inventory["admin"] = is_admin()
    return inventory


def routes() -> dict:
    """Contrato do projeto: /api/<nome> -> callable (GET sem args, POST com payload)."""
    return {
        "/api/drivers": lambda: drivers_overview(),
        "/api/drivers/sources": lambda: driver_sources(),
        "/api/drivers/report": driver_report,
        "/api/drivers/backups": lambda: list_backups(),
        "/api/drivers/history": lambda: driver_history(),
        "/api/drivers/bios": lambda: bios_guidance(),
        "/api/drivers/backup": backup_drivers,
        "/api/drivers/restore": restore_drivers,
        "/api/drivers/restore_point": restore_point,
    }
