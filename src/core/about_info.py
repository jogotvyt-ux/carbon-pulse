# -*- coding: utf-8 -*-
"""Sobre e diagnóstico do Carbon Pulse (página Sobre e Atualizações).

Rotas expostas por :func:`routes`:

    /api/about         (GET)  -> :func:`about`
    /api/about_export  (POST) -> :func:`export_report`

Nada é inventado:

- a versão é lida de ``ui/js/app.js`` (``CP.version``), com fallback para
  ``src/server_http.py`` (``Handler.server_version``);
- a data do build do executável vem do carimbo de data do cabeçalho PE do
  ``CarbonPulse.exe`` (se ele existir), com fallback para a data de
  modificação do arquivo;
- o hardware entra no relatório apenas quando ``hardware.detect`` responde;
- os ajustes/histórico vêm do banco SQLite via ``core.db``.

Campo sem fonte real vira ``None`` (a interface mostra "Não disponível").

Integração: para o roteador carregar este módulo, ``"core.about_info"``
precisa estar em ``ROUTE_MODULES`` de ``src/server_http.py``.
"""
from __future__ import annotations

import platform
import re
import struct
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import db, paths

APP_NAME = "Carbon Pulse"
AUTHOR = "@estais_bem_morto"
IDENTITY = "CARBON PULSE • @estais_bem_morto"

_APP_JS_VERSION = re.compile(r"CP\.version\s*=\s*['\"]([^'\"]+)['\"]")
_SERVER_VERSION = re.compile(r"server_version\s*=\s*['\"]CarbonPulse/([^'\"]+)['\"]")


# ---------------------------------------------------------------------------
# Leitura de dados reais
# ---------------------------------------------------------------------------

def _app_version() -> tuple[str | None, str | None]:
    """Versão real do app e de onde ela foi lida (None quando não há fonte)."""
    try:
        texto = (paths.UI_DIR / "js" / "app.js").read_text(encoding="utf-8", errors="ignore")
        achado = _APP_JS_VERSION.search(texto)
        if achado:
            return achado.group(1).strip(), "ui/js/app.js (CP.version)"
    except OSError:
        pass
    try:
        fonte = paths.BASE / "src" / "server_http.py"
        texto = fonte.read_text(encoding="utf-8", errors="ignore")
        achado = _SERVER_VERSION.search(texto)
        if achado:
            return achado.group(1).strip(), "src/server_http.py (server_version)"
    except OSError:
        pass
    return None, None


def _exe_path() -> Path:
    """Executável do app: o próprio .exe quando empacotado, senão o da raiz."""
    if getattr(sys, "frozen", False) and sys.executable:
        return Path(sys.executable)
    return paths.BASE / "CarbonPulse.exe"


def _pe_build_time(exe: Path) -> datetime | None:
    """Data de build gravada no cabeçalho PE (COFF TimeDateStamp), se houver."""
    try:
        with open(exe, "rb") as arquivo:
            if arquivo.read(2) != b"MZ":
                return None
            arquivo.seek(0x3C)
            offset = struct.unpack("<I", arquivo.read(4))[0]
            arquivo.seek(offset)
            if arquivo.read(4) != b"PE\0\0":
                return None
            arquivo.read(4)  # Machine + NumberOfSections
            carimbo = struct.unpack("<I", arquivo.read(4))[0]
    except (OSError, struct.error):
        return None
    if carimbo <= 0:
        return None
    try:
        return datetime.fromtimestamp(carimbo, tz=timezone.utc).astimezone()
    except (OverflowError, OSError, ValueError):
        return None


def _exe_info() -> dict:
    """Informações reais do executável (caminho, build e tamanho)."""
    exe = _exe_path()
    info = {
        "path": str(exe),
        "exists": exe.is_file(),
        "build_date": None,
        "build_date_source": None,
        "size_bytes": None,
    }
    if not info["exists"]:
        return info
    try:
        info["size_bytes"] = exe.stat().st_size
    except OSError:
        pass
    carimbo = _pe_build_time(exe)
    if carimbo is not None:
        info["build_date"] = carimbo.isoformat(timespec="seconds")
        info["build_date_source"] = "carimbo do cabeçalho PE"
    else:
        try:
            modificado = datetime.fromtimestamp(
                exe.stat().st_mtime, tz=timezone.utc
            ).astimezone()
            info["build_date"] = modificado.isoformat(timespec="seconds")
            info["build_date_source"] = "data de modificação do arquivo"
        except OSError:
            pass
    return info


def _windows_info() -> dict:
    """Sistema operacional real, direto do Python/Windows (sem chutar nada)."""
    info = {
        "description": platform.platform() or None,
        "system": platform.system() or None,
        "release": platform.release() or None,
        "version": platform.version() or None,
        "machine": platform.machine() or None,
        "processor": platform.processor() or None,
    }
    try:
        win = sys.getwindowsversion()
    except AttributeError:
        win = None
    if win is not None:
        info["build"] = win.build
        info["service_pack"] = win.service_pack or None
    return {chave: valor for chave, valor in info.items() if valor not in (None, "")}


def _format_bytes(value) -> str | None:
    """Bytes em texto legível (B/KB/MB/GB/TB); None quando o valor não existe."""
    try:
        numero = float(value)
    except (TypeError, ValueError):
        return None
    if numero < 0:
        return None
    for unidade in ("B", "KB", "MB", "GB", "TB"):
        if numero < 1024 or unidade == "TB":
            if unidade == "B":
                return f"{int(numero)} B"
            return f"{numero:.1f} {unidade}"
        numero /= 1024
    return None


def _db_summary(limit: int = 10) -> dict:
    """Resumo do banco (contagens, status do histórico e últimas entradas)."""
    resumo = {
        "path": str(paths.DB_FILE),
        "exists": paths.DB_FILE.is_file(),
        "settings": None,
        "settings_keys": [],
        "history": None,
        "history_by_status": {},
        "ram_cleanups": None,
        "driver_backups": None,
        "recent_history": [],
    }
    if not resumo["exists"]:
        return resumo
    try:
        for tabela in ("settings", "history", "ram_cleanups", "driver_backups"):
            linhas = db.query(f"SELECT COUNT(*) AS total FROM {tabela}")
            resumo[tabela] = int(linhas[0]["total"]) if linhas else 0
        chaves = db.query("SELECT key FROM settings ORDER BY key")
        resumo["settings_keys"] = [linha["key"] for linha in chaves]
        status = db.query(
            "SELECT status, COUNT(*) AS total FROM history "
            "GROUP BY status ORDER BY total DESC"
        )
        resumo["history_by_status"] = {
            str(linha["status"]): int(linha["total"]) for linha in status
        }
        resumo["recent_history"] = db.query(
            "SELECT id, ts, action, detail, status FROM history "
            "ORDER BY id DESC LIMIT ?",
            (int(limit),),
        )
    except Exception as erro:  # banco bloqueado/corrompido não derruba a rota
        resumo["error"] = f"{type(erro).__name__}: {erro}"
    return resumo


def _join(*partes) -> str | None:
    """Junta pedaços preenchidos em uma frase; None quando não sobra nada."""
    texto = " ".join(str(parte).strip() for parte in partes if parte not in (None, ""))
    return texto or None


def _hardware_summary() -> dict:
    """Resumo do hardware via ``hardware.detect``, quando o módulo existe."""
    resumo = {"ok": False, "message": None}
    try:
        from hardware import detect
    except Exception as erro:
        resumo["message"] = f"hardware.detect indisponível: {type(erro).__name__}: {erro}"
        return resumo
    coletor = getattr(detect, "get_inventory", None)
    if not callable(coletor):
        resumo["message"] = "hardware.detect não expõe get_inventory()."
        return resumo
    try:
        inventario = coletor() or {}
    except Exception as erro:
        resumo["message"] = f"Falha ao ler o hardware: {type(erro).__name__}: {erro}"
        return resumo

    resumo["ok"] = bool(inventario.get("ok", True))
    if inventario.get("message"):
        resumo["message"] = inventario["message"]

    computador = inventario.get("computer") or {}
    placa = inventario.get("motherboard") or {}
    memoria = inventario.get("memory") or {}
    os_inv = inventario.get("os") or {}
    bios = inventario.get("bios") or {}

    resumo["computer"] = _join(computador.get("manufacturer"), computador.get("model"))
    resumo["motherboard"] = _join(placa.get("manufacturer"), placa.get("product"))
    resumo["cpus"] = [
        _join(
            cpu.get("name"),
            f"({cpu.get('cores')} núcleos / {cpu.get('threads')} threads)"
            if cpu.get("cores") and cpu.get("threads")
            else None,
        )
        for cpu in inventario.get("cpus") or []
        if cpu.get("name")
    ]
    partes_memoria = []
    if _format_bytes(memoria.get("total_bytes")):
        partes_memoria.append(_format_bytes(memoria.get("total_bytes")) + " no total")
    if _format_bytes(memoria.get("free_bytes")):
        partes_memoria.append(_format_bytes(memoria.get("free_bytes")) + " livre")
    if memoria.get("percent_used") is not None:
        partes_memoria.append(f"{memoria.get('percent_used')}% em uso")
    if memoria.get("modules"):
        partes_memoria.append(f"{len(memoria['modules'])} módulo(s)")
    resumo["memory"] = ", ".join(partes_memoria) or None
    resumo["gpus"] = [
        _join(
            gpu.get("name"),
            f"({_format_bytes(gpu.get('vram_bytes'))} de VRAM)"
            if _format_bytes(gpu.get("vram_bytes"))
            else None,
        )
        for gpu in inventario.get("gpus") or []
        if gpu.get("name")
    ]
    resumo["disks"] = [
        _join(
            disco.get("model"),
            disco.get("media"),
            _format_bytes(disco.get("size_bytes")),
        )
        for disco in inventario.get("disks") or []
        if disco.get("model")
    ]
    resumo["os"] = _join(
        os_inv.get("caption"),
        os_inv.get("version"),
        f"build {os_inv.get('build')}" if os_inv.get("build") else None,
    )
    resumo["bios"] = _join(
        "BIOS",
        bios.get("vendor"),
        bios.get("version"),
        f"({bios.get('release_date')})" if bios.get("release_date") else None,
    )
    resumo["temperatures"] = [
        f"{item.get('sensor') or 'Sensor'}: {item.get('celsius')} °C"
        for item in inventario.get("temperatures") or []
        if item.get("celsius") is not None
    ]
    drivers = inventario.get("drivers") or {}
    resumo["drivers_count"] = drivers.get("count")
    if resumo["drivers_count"] is None and drivers.get("items"):
        resumo["drivers_count"] = len(drivers["items"])
    resumo["problem_devices"] = len(inventario.get("problem_devices") or [])
    return resumo


# ---------------------------------------------------------------------------
# Rotas
# ---------------------------------------------------------------------------

def about(payload=None) -> dict:
    """Dados reais do aplicativo para a página Sobre (GET /api/about)."""
    del payload  # rota GET: nenhum parâmetro é necessário
    versao, origem = _app_version()
    banco = paths.DB_FILE
    return {
        "ok": True,
        "app": APP_NAME,
        "version": versao,
        "version_source": origem,
        "author": AUTHOR,
        "identity": IDENTITY,
        "database": str(banco),
        "database_exists": banco.is_file(),
        "database_size_bytes": banco.stat().st_size if banco.is_file() else None,
        "export_dir": str(paths.EXPORT_DIR),
        "executable": _exe_info(),
        "windows": _windows_info(),
        "python": platform.python_version(),
        "frozen": bool(getattr(sys, "frozen", False)),
    }


def _line(rotulo: str, valor) -> str:
    return f"  {rotulo}: {valor}"


def _report_text() -> str:
    """Monta o relatório de diagnóstico em texto puro."""
    agora = datetime.now().astimezone()
    app = about()
    exe = app["executable"]
    banco = _db_summary()
    hardware = _hardware_summary()

    linhas = [
        "=" * 64,
        IDENTITY,
        "RELATÓRIO DE DIAGNÓSTICO",
        "=" * 64,
        f"Gerado em: {agora.strftime('%d/%m/%Y %H:%M:%S')}",
        "",
        "[APLICATIVO]",
        _line("Nome", app["app"]),
        _line("Versão", app["version"] or "Não disponível"),
        _line("Origem da versão", app["version_source"] or "Não disponível"),
        _line("Autor", app["author"]),
        _line("Identidade", app["identity"]),
        _line(
            "Executável",
            exe["path"] if exe["exists"] else f"{exe['path']} (não encontrado)",
        ),
    ]
    if exe["exists"]:
        linhas.append(
            _line(
                "Data do build do exe",
                f"{exe['build_date']} ({exe['build_date_source']})"
                if exe["build_date"]
                else "Não disponível",
            )
        )
        linhas.append(_line("Tamanho do exe", _format_bytes(exe["size_bytes"]) or "Não disponível"))
    linhas += [
        _line(
            "Banco de dados",
            f"{banco['path']} ({'existe' if banco['exists'] else 'ainda não criado'})",
        ),
        _line("Pasta de exportação", app["export_dir"]),
        _line("Modo", "Executável empacotado" if app["frozen"] else "Código-fonte (desenvolvimento)"),
        "",
        "[WINDOWS E PYTHON]",
    ]
    rotulos_windows = (
        ("description", "Sistema"),
        ("system", "Nome"),
        ("release", "Lançamento"),
        ("version", "Versão"),
        ("build", "Build"),
        ("service_pack", "Service pack"),
        ("machine", "Arquitetura"),
        ("processor", "Processador (informado pelo sistema)"),
    )
    for chave, rotulo in rotulos_windows:
        if chave in app["windows"]:
            linhas.append(_line(rotulo, app["windows"][chave]))
    linhas.append(_line("Python", app["python"]))

    linhas += ["", "[HARDWARE (resumo via hardware.detect)]"]
    if hardware.get("message"):
        linhas.append(_line("Hardware" if hardware["ok"] else "Aviso", hardware["message"]))
    campos = (
        ("computer", "Fabricante/modelo"),
        ("motherboard", "Placa-mãe"),
        ("os", "Windows (CIM)"),
        ("bios", "BIOS"),
        ("memory", "Memória"),
    )
    for chave, rotulo in campos:
        if hardware.get(chave):
            linhas.append(_line(rotulo, hardware[chave]))
    for item in hardware.get("cpus") or []:
        linhas.append(_line("CPU", item))
    for item in hardware.get("gpus") or []:
        linhas.append(_line("GPU", item))
    for item in hardware.get("disks") or []:
        linhas.append(_line("Disco", item))
    for item in hardware.get("temperatures") or []:
        linhas.append(_line("Temperatura", item))

    linhas += ["", "[CONTAGEM DE ITENS]"]
    itens = []
    if hardware.get("drivers_count") is not None:
        itens.append(("Drivers instalados (inventário)", hardware["drivers_count"]))
    if hardware.get("problem_devices") is not None:
        itens.append(("Dispositivos com problema", hardware["problem_devices"]))
    for tabela, rotulo in (
        ("history", "Entradas no histórico"),
        ("settings", "Configurações salvas"),
        ("ram_cleanups", "Limpezas de RAM registradas"),
        ("driver_backups", "Backups de driver registrados"),
    ):
        if banco.get(tabela) is not None:
            itens.append((rotulo, banco[tabela]))
    if itens:
        linhas += [_line(rotulo, valor) for rotulo, valor in itens]
    else:
        linhas.append("  Nenhuma contagem disponível (banco ainda não criado).")

    linhas += ["", "[AJUSTES E HISTÓRICO (core.db)]"]
    if not banco["exists"]:
        linhas.append("  Banco ainda não criado; nenhum ajuste registrado.")
    elif banco.get("error"):
        linhas.append(f"  Não foi possível ler o banco: {banco['error']}")
    else:
        por_status = ", ".join(
            f"{status}: {total}" for status, total in banco["history_by_status"].items()
        )
        linhas.append(_line("Histórico por status", por_status or "nenhum registro"))
        linhas.append(
            _line(
                "Chaves de configuração",
                ", ".join(banco["settings_keys"]) or "nenhuma (os valores são omitidos)",
            )
        )
        if banco["recent_history"]:
            linhas.append("  Últimos registros:")
            for entrada in banco["recent_history"]:
                detalhe = str(entrada.get("detail") or "").replace("\n", " ")
                linhas.append(
                    f"    {entrada.get('ts')} [{entrada.get('status')}] "
                    f"{entrada.get('action')} {detalhe}".rstrip()
                )
        else:
            linhas.append("  Nenhum registro no histórico.")

    linhas += [
        "",
        "[OBSERVAÇÕES]",
        "  - Relatório gerado localmente pelo Carbon Pulse; nada é enviado para a internet.",
        '  - Campos sem fonte real aparecem como "Não disponível".',
        "  - Os valores das configurações não entram no relatório (apenas as chaves).",
    ]
    return "\n".join(linhas) + "\n"


def export_report(payload=None) -> dict:
    """Gera o relatório de diagnóstico em txt na pasta de exportação (POST)."""
    del payload  # rota POST: nenhum parâmetro é necessário
    destino = None
    try:
        paths.ensure_dirs()
        agora = datetime.now().astimezone()
        texto = _report_text()
        destino = paths.EXPORT_DIR / (
            f"diagnostico-carbonpulse-{agora.strftime('%Y%m%d-%H%M%S')}.txt"
        )
        destino.write_text(texto, encoding="utf-8")
        tamanho = destino.stat().st_size
    except OSError as erro:
        return {
            "ok": False,
            "message": f"Não foi possível gravar o relatório: {erro}",
            "path": None,
        }
    return {
        "ok": True,
        "message": "Relatório de diagnóstico gerado.",
        "path": str(destino),
        "size_bytes": tamanho,
        "generated_at": agora.isoformat(timespec="seconds"),
    }


def routes() -> dict:
    """Contrato do roteador: ``{"/api/<nome>": callable}``."""
    return {
        "/api/about": about,
        "/api/about_export": export_report,
    }
