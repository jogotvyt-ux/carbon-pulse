"""Ferramentas de rede do Carbon Pulse (Windows).

Lê o estado real da rede e oferece ações seguras de manutenção, sem inventar
números: quando o Windows não informa um dado, o campo volta ``None`` e a
mensagem explica o motivo em PT-BR simples.

Rotas:
- ``/api/network_status`` (GET): ajustes TCP (``netsh int tcp show global``),
  link Wi-Fi (``netsh wlan show interfaces``) e servidores DNS em uso;
- ``/api/network_fix`` (POST): restaura os ajustes TCP padrão do Windows
  (autotuning normal, RSC e timestamps padrão) - exige administrador, guarda o
  estado anterior e registra no histórico;
- ``/api/network_dns_flush`` (POST): limpa o cache de DNS
  (``ipconfig /flushdns``) e registra no histórico;
- ``/api/network_speedtest`` (POST): mede a velocidade de download baixando um
  arquivo real de ``speed.cloudflare.com`` com ``urllib``.

Contrato do projeto: ``routes()`` devolve ``{"/api/<nome>": callable}``.
"""

from __future__ import annotations

import ctypes
import ipaddress
import json
import locale
import os
import re
import shutil
import subprocess
import time
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

__all__ = [
    "get_status",
    "fix_tcp_settings",
    "flush_dns_cache",
    "speedtest",
    "routes",
]

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Medição de velocidade: um arquivo real baixado da Cloudflare.
_SPEEDTEST_URL = "https://speed.cloudflare.com/__down?bytes={bytes}"
_SPEEDTEST_DEFAULT_BYTES = 10 * 1024 * 1024  # 10 MB
_SPEEDTEST_MAX_BYTES = 50 * 1024 * 1024  # 50 MB (limite para não gastar a conexão)
_SPEEDTEST_MIN_BYTES = 1024  # 1 KB

# Campos dos ajustes TCP que a correção mexe e o nome do parâmetro no netsh.
_TCP_FIX_FIELDS = ("autotuning_level", "rsc", "timestamps")
_TCP_PARAM_NAME = {
    "autotuning_level": "autotuninglevel",
    "rsc": "rsc",
    "timestamps": "timestamps",
}

# ---------------------------------------------------------------------------
# Execução de comandos do Windows
# ---------------------------------------------------------------------------


def _system32(name: str) -> str:
    """Caminho de um executável do Windows (PATH primeiro; System32 depois)."""
    exe = shutil.which(name)
    if exe:
        return exe
    root = os.environ.get("SystemRoot", r"C:\Windows")
    return str(Path(root) / "System32" / f"{name}.exe")


def _decode_console(raw: bytes) -> str:
    """Decodifica a saída de programas nativos do console (netsh, ipconfig...)."""
    if not raw:
        return ""
    for encoding in ("utf-8", "cp850", "cp1252", locale.getpreferredencoding(False) or "cp1252"):
        try:
            return raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


def _run(args: list[str], timeout: int = 30) -> tuple[int, str, str]:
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
        return -1, "", f"Não foi possível executar {args[0]}: {exc}"
    return proc.returncode, _decode_console(proc.stdout), _decode_console(proc.stderr)


def _is_admin() -> bool:
    """Diz se o processo atual está elevado (administrador) de verdade."""
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _record_history(
    action: str, detail: str, undo: dict[str, Any] | None = None, status: str = "ok"
) -> bool:
    """Registra a ação no histórico SQLite do projeto (quando disponível)."""
    try:
        try:
            from core import db  # type: ignore
        except Exception:
            from src.core import db  # type: ignore
        db.add_history(action, detail, json.dumps(undo or {}, ensure_ascii=False), status)
        return True
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Utilitários de texto
# ---------------------------------------------------------------------------


def _fold(text: str) -> str:
    """Minúsculas e sem acentos, para comparar rótulos em qualquer idioma."""
    normalized = unicodedata.normalize("NFKD", str(text))
    return "".join(ch for ch in normalized if not unicodedata.combining(ch)).lower().strip()


def _kv_lines(text: str) -> list[tuple[str, str]]:
    """Separa linhas no formato ``Rótulo : valor`` (ignora cabeçalhos e réguas)."""
    pairs: list[tuple[str, str]] = []
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        key = key.strip()
        if not key or not any(ch.isalnum() for ch in key):
            continue
        pairs.append((key, value.strip()))
    return pairs


def _number_or_none(value: str | None) -> float | None:
    """Extrai o primeiro número de um texto (aceita vírgula decimal)."""
    if not value:
        return None
    match = re.search(r"\d+(?:[.,]\d+)?", value)
    if not match:
        return None
    try:
        return float(match.group(0).replace(",", "."))
    except ValueError:
        return None


def _ips_in(text: str) -> list[str]:
    """Lista endereços IP válidos (IPv4 e IPv6) presentes num texto."""
    found: list[str] = []
    for token in re.split(r"[\s,;\[\]()]+", text):
        token = token.strip(".").split("%")[0]  # remove zona IPv6 (fe80::1%12)
        if not token:
            continue
        try:
            address = str(ipaddress.ip_address(token))
        except ValueError:
            continue
        if address not in found:
            found.append(address)
    return found


def _unique(items: list[str]) -> list[str]:
    """Remove repetidos mantendo a ordem."""
    result: list[str] = []
    for item in items:
        if item and item not in result:
            result.append(item)
    return result


# ---------------------------------------------------------------------------
# Ajustes TCP globais (netsh int tcp show global)
# ---------------------------------------------------------------------------

_TCP_EMPTY: dict[str, Any] = {
    "autotuning_level": None,
    "rss": None,
    "rsc": None,
    "timestamps": None,
    "congestion_provider": None,
    "ecn": None,
}


def _tcp_field(key: str) -> str | None:
    """Descobre qual ajuste TCP uma linha do netsh representa (PT ou EN)."""
    folded = _fold(key)
    if "autotun" in folded or ("ajuste" in folded and "janela" in folded):
        return "autotuning_level"
    if "dimensionamento" in folded or "scaling" in folded:
        return "rss"
    if "coalesc" in folded or ("uniao" in folded and "segmento" in folded):
        return "rsc"
    if "carimbo" in folded or "timestamp" in folded:
        return "timestamps"
    if "congest" in folded:
        return "congestion_provider"
    if "ecn" in folded:
        return "ecn"
    return None


def _tcp_global() -> dict[str, Any]:
    """Lê e interpreta ``netsh int tcp show global`` (valores reais do Windows)."""
    result: dict[str, Any] = {
        "ok": False,
        "message": "",
        **_TCP_EMPTY,
        "raw": {},
    }
    code, out, err = _run([_system32("netsh"), "int", "tcp", "show", "global"], timeout=20)
    if code != 0 or not out.strip():
        detail = (err or out).strip()
        result["message"] = "Não foi possível ler os ajustes TCP do Windows" + (
            f": {detail}" if detail else "."
        )
        return result

    raw: dict[str, str] = {}
    for key, value in _kv_lines(out):
        raw[key] = value
    result["raw"] = raw
    for key, value in raw.items():
        field = _tcp_field(key)
        if field is not None and result.get(field) is None:
            result[field] = value or None
    result["ok"] = True
    result["message"] = "Ajustes TCP lidos do Windows."
    return result


def _tcp_token(field: str, value: str | None) -> str | None:
    """Converte o valor exibido (localizado) no token aceito pelo netsh.

    Devolve ``None`` quando não há certeza - nesse caso o desfazer não é
    automático para não aplicar um valor errado.
    """
    if not value:
        return None
    folded = _fold(value)
    disabled = ("desabilit", "desativ", "desligad", "disabled", "off")
    enabled = ("habilit", "ativ", "ligad", "enabled", "on")

    if field == "autotuning_level":
        if "altamente" in folded and "restrit" in folded:
            return "highlyrestricted"
        if "normal" in folded:
            return "normal"
        if "restrit" in folded or "restricted" in folded:
            return "restricted"
        if any(word in folded for word in disabled):
            return "disabled"
        if "experimental" in folded:
            return "experimental"
        return None
    if field == "rsc":
        if any(word in folded for word in disabled):
            return "disabled"
        if any(word in folded for word in enabled):
            return "enabled"
        if "padrao" in folded or "default" in folded:
            return "default"
        return None
    if field == "timestamps":
        if any(word in folded for word in disabled):
            return "disabled"
        if "permit" in folded or "allowed" in folded or any(word in folded for word in enabled):
            return "allowed"
        if "padrao" in folded or "default" in folded:
            return "default"
        return None
    return None


# ---------------------------------------------------------------------------
# Wi-Fi (netsh wlan show interfaces)
# ---------------------------------------------------------------------------


def _parse_wlan(text: str) -> list[dict[str, Any]]:
    """Interpreta a saída do ``netsh wlan show interfaces`` (PT ou EN)."""
    blocks: list[list[tuple[str, str]]] = []
    current: list[tuple[str, str]] = []
    for line in text.splitlines():
        if not line.strip():
            if current:
                blocks.append(current)
                current = []
            continue
        if ":" in line:
            key, _, value = line.partition(":")
            current.append((key.strip(), value.strip()))
    if current:
        blocks.append(current)

    interfaces: list[dict[str, Any]] = []
    for block in blocks:
        item: dict[str, Any] = {
            "name": None,
            "description": None,
            "state": None,
            "ssid": None,
            "band": None,
            "signal": None,
            "receive_mbps": None,
            "transmit_mbps": None,
        }
        has_name = False
        for key, value in block:
            folded = _fold(key)
            if folded in ("nome", "name"):
                item["name"] = value or None
                has_name = True
            elif folded in ("descricao", "description"):
                item["description"] = value or None
            elif folded in ("estado", "state"):
                item["state"] = value or None
            elif folded == "ssid":
                item["ssid"] = value or None
            elif folded in ("banda", "band"):
                item["band"] = value or None
            elif folded in ("sinal", "signal"):
                item["signal"] = value or None
            elif "mbps" in folded and ("recep" in folded or "receive" in folded):
                item["receive_mbps"] = _number_or_none(value)
            elif "mbps" in folded and ("transmiss" in folded or "transmit" in folded):
                item["transmit_mbps"] = _number_or_none(value)
        if has_name and item["name"]:
            interfaces.append(item)
    return interfaces


def _wifi_info() -> dict[str, Any]:
    """Nome/velocidade do link Wi-Fi quando existir adaptador."""
    info: dict[str, Any] = {
        "ok": False,
        "message": "",
        "name": None,
        "ssid": None,
        "state": None,
        "band": None,
        "signal": None,
        "receive_mbps": None,
        "transmit_mbps": None,
        "interfaces": [],
    }
    code, out, err = _run([_system32("netsh"), "wlan", "show", "interfaces"], timeout=20)
    if code != 0 or not out.strip():
        detail = (err or out).strip()
        info["message"] = "Wi-Fi indisponível" + (
            f": {detail}" if detail else " (sem adaptador Wi-Fi ou serviço desligado)."
        )
        return info

    try:
        interfaces = _parse_wlan(out)
    except Exception as exc:  # saída inesperada nunca derruba a API
        info["message"] = f"Não foi possível interpretar a saída do Wi-Fi: {exc}"
        return info
    info["interfaces"] = interfaces
    if not interfaces:
        info["message"] = "Nenhum adaptador Wi-Fi encontrado neste PC."
        return info

    main = next(
        (i for i in interfaces if i.get("state") and "conect" in _fold(i["state"])),
        interfaces[0],
    )
    for field in ("name", "ssid", "state", "band", "signal", "receive_mbps", "transmit_mbps"):
        info[field] = main.get(field)
    info["ok"] = True
    if main.get("ssid"):
        info["message"] = f"Wi-Fi conectado em '{main['ssid']}'."
    else:
        info["message"] = "Adaptador Wi-Fi encontrado, mas sem rede conectada."
    return info


# ---------------------------------------------------------------------------
# Servidores DNS em uso
# ---------------------------------------------------------------------------


def _parse_dns(text: str) -> list[dict[str, Any]]:
    """Interpreta ``netsh interface ip show dns`` por interface."""
    entries: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if "interface" in _fold(line):
            match = re.search(r'"([^"]+)"', line)
            if match:
                current = {"interface": match.group(1), "servers": []}
                entries.append(current)
                continue
        if current is None or not _ips_in(stripped):
            continue
        # Coleta IPs de linhas de DNS e de linhas de continuação (só o endereço).
        is_dns_line = "dns" in _fold(stripped)
        is_continuation = ": " not in stripped and ":\t" not in stripped
        if is_dns_line or is_continuation:
            current["servers"] = _unique(current["servers"] + _ips_in(stripped))
    return [entry for entry in entries if entry["servers"]]


def _dns_via_nslookup() -> list[str]:
    """Alternativa: pega o servidor DNS padrão da saída do ``nslookup``."""
    try:
        proc = subprocess.run(
            [_system32("nslookup")],
            input=b"exit\n",
            capture_output=True,
            timeout=10,
            creationflags=_CREATE_NO_WINDOW if os.name == "nt" else 0,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    servers: list[str] = []
    for line in _decode_console(proc.stdout).splitlines():
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        folded = _fold(key)
        if "servidor" in folded or "server" in folded or "endereco" in folded or "address" in folded:
            servers += _ips_in(value)
    return _unique(servers)[:2]


def _dns_servers() -> dict[str, Any]:
    """Servidores DNS configurados nas interfaces (netsh; nslookup como reserva)."""
    info: dict[str, Any] = {
        "ok": False,
        "message": "",
        "servers": [],
        "source": None,
        "per_interface": [],
    }
    code, out, err = _run([_system32("netsh"), "interface", "ip", "show", "dns"], timeout=20)
    if code != 0 or not out.strip():
        # Versões antigas do Windows usam outro nome para o mesmo comando.
        code, out, err = _run(
            [_system32("netsh"), "interface", "ip", "show", "dnsservers"], timeout=20
        )
    if code == 0 and out.strip():
        try:
            per_interface = _parse_dns(out)
        except Exception:
            per_interface = []
        servers = _unique([ip for entry in per_interface for ip in entry["servers"]])
        if servers:
            info.update(
                ok=True,
                servers=servers,
                source="netsh",
                per_interface=per_interface,
                message="Servidores DNS lidos das interfaces do Windows.",
            )
            return info

    fallback = _dns_via_nslookup()
    if fallback:
        info.update(
            ok=True,
            servers=fallback,
            source="nslookup",
            message="Servidores DNS obtidos pelo nslookup (o netsh não informou endereços).",
        )
        return info

    detail = (err or out).strip()
    info["message"] = "Não foi possível ler os servidores DNS" + (
        f": {detail}" if detail else "."
    )
    return info


# ---------------------------------------------------------------------------
# Rota GET: estado da rede
# ---------------------------------------------------------------------------


def get_status() -> dict[str, Any]:
    """Estado real da rede: ajustes TCP, link Wi-Fi e servidores DNS."""
    tcp = _tcp_global()
    wifi = _wifi_info()
    dns = _dns_servers()

    parts = (tcp, wifi, dns)
    problems = [part["message"] for part in parts if not part.get("ok") and part.get("message")]
    any_ok = any(part.get("ok") for part in parts)
    if any_ok:
        message = "Estado da rede lido do Windows."
        if problems:
            message += " Nem tudo está disponível: " + " ".join(problems)
    else:
        message = "Não foi possível ler o estado da rede. " + " ".join(problems)

    return {
        "ok": any_ok,
        "message": message,
        "admin": _is_admin(),
        "tcp": tcp,
        "wifi": wifi,
        "dns": dns,
    }


# ---------------------------------------------------------------------------
# Rota POST: corrigir ajustes TCP
# ---------------------------------------------------------------------------


def _fix_commands() -> list[tuple[str, list[str]]]:
    """Comandos que restauram os ajustes TCP padrão do Windows."""
    return [
        (
            "autotuning_level",
            [_system32("netsh"), "int", "tcp", "set", "global", "autotuninglevel=normal"],
        ),
        ("rsc", [_system32("netsh"), "int", "tcp", "set", "global", "rsc=default"]),
        (
            "timestamps",
            [_system32("netsh"), "int", "tcp", "set", "global", "timestamps=default"],
        ),
    ]


def fix_tcp_settings(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """Restaura os ajustes TCP padrão do Windows (POST; exige administrador)."""
    del payload  # nenhum parâmetro é necessário
    if os.name != "nt":
        return {
            "ok": False,
            "admin": False,
            "message": "Este recurso está disponível apenas no Windows.",
        }
    if not _is_admin():
        return {
            "ok": False,
            "admin": False,
            "message": (
                "Esta correção precisa de administrador. Feche o Carbon Pulse e abra "
                "de novo clicando com o botão direito em 'Executar como administrador'."
            ),
        }

    before = _tcp_global()
    results: list[dict[str, Any]] = []
    for field, args in _fix_commands():
        code, out, err = _run(args, timeout=30)
        detail = (out or err).strip()
        results.append(
            {
                "field": field,
                "command": " ".join(args),
                "ok": code == 0,
                "output": detail or None,
            }
        )
    after = _tcp_global()

    all_ok = all(item["ok"] for item in results)
    undo_commands: list[str] = []
    for field in _TCP_FIX_FIELDS:
        token = _tcp_token(field, before.get(field))
        if token:
            undo_commands.append(
                f"netsh int tcp set global {_TCP_PARAM_NAME[field]}={token}"
            )
    undo = {
        "action": "network.fix",
        "previous": {field: before.get(field) for field in _TCP_FIX_FIELDS},
        "commands": undo_commands,
    }

    applied = sum(1 for item in results if item["ok"])
    if all_ok:
        message = (
            "Ajustes de rede restaurados para o padrão do Windows. "
            "A conexão pode oscilar por alguns segundos."
        )
    else:
        message = (
            f"Apenas {applied} de {len(results)} ajustes foram aplicados. "
            "Veja o detalhe de cada comando."
        )
    recorded = _record_history(
        "network.fix",
        f"Ajustes TCP restaurados ({applied}/{len(results)} aplicados).",
        undo,
        "ok" if all_ok else "error",
    )

    return {
        "ok": all_ok,
        "admin": True,
        "message": message,
        "commands": results,
        "before": {field: before.get(field) for field in _TCP_FIX_FIELDS},
        "after": {field: after.get(field) for field in _TCP_FIX_FIELDS},
        "undo": undo,
        "history": recorded,
    }


# ---------------------------------------------------------------------------
# Rota POST: limpar cache de DNS
# ---------------------------------------------------------------------------


def flush_dns_cache(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """Limpa o cache de DNS (``ipconfig /flushdns``) e registra no histórico."""
    del payload
    if os.name != "nt":
        return {
            "ok": False,
            "message": "Este recurso está disponível apenas no Windows.",
            "output": None,
        }

    code, out, err = _run([_system32("ipconfig"), "/flushdns"], timeout=30)
    text = (out or err).strip()
    ok = code == 0
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if lines:
        message = lines[-1]
    elif ok:
        message = "Cache de DNS limpo."
    else:
        message = "O Windows não conseguiu limpar o cache de DNS."

    recorded = _record_history(
        "network.dns_flush",
        message,
        {"action": "network.dns_flush", "note": "O cache de DNS se refaz sozinho."},
        "ok" if ok else "error",
    )
    return {
        "ok": ok,
        "message": message,
        "output": text or None,
        "exit_code": code,
        "history": recorded,
    }


# ---------------------------------------------------------------------------
# Rota POST: medição de velocidade
# ---------------------------------------------------------------------------


def _validated_bytes(value: Any) -> tuple[int | None, str | None]:
    """Valida o tamanho pedido para a medição (1 KB até 50 MB)."""
    if value is None:
        return _SPEEDTEST_DEFAULT_BYTES, None
    if isinstance(value, bool):
        return None, "O campo 'bytes' precisa ser um número inteiro."
    if isinstance(value, int):
        number = value
    elif isinstance(value, float) and value.is_integer():
        number = int(value)
    elif isinstance(value, str) and value.strip().isdigit():
        number = int(value.strip())
    else:
        return None, "O campo 'bytes' precisa ser um número inteiro."
    if number < _SPEEDTEST_MIN_BYTES:
        return None, "O mínimo por medição é 1 KB (1024 bytes)."
    if number > _SPEEDTEST_MAX_BYTES:
        return None, "O máximo por medição é 50 MB (limite para não gastar sua conexão)."
    return number, None


def speedtest(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """Mede o download real baixando um arquivo da Cloudflare e devolve Mbps.

    O tamanho vem de ``payload["bytes"]`` (opcional; padrão 10 MB, máximo
    50 MB). Se a medição falhar, ``mbps`` volta ``None`` e a mensagem explica.
    """
    payload = payload or {}
    requested, error = _validated_bytes(payload.get("bytes"))
    empty: dict[str, Any] = {
        "mbps": None,
        "seconds": None,
        "bytes": None,
        "server": "speed.cloudflare.com",
    }
    if error or requested is None:
        return {"ok": False, "message": error or "Tamanho inválido.", **empty}

    url = _SPEEDTEST_URL.format(bytes=requested)
    request = urllib.request.Request(
        url, headers={"User-Agent": "CarbonPulse/0.2 (Windows)"}
    )
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            data = response.read()
    except Exception as exc:  # rede fora, DNS, proxy, timeout... nunca derruba a API
        return {
            "ok": False,
            "message": f"Não foi possível medir a velocidade agora: {exc}",
            **empty,
        }
    elapsed = time.perf_counter() - started
    received = len(data)
    if received <= 0 or elapsed <= 0:
        return {
            "ok": False,
            "message": "A medição voltou vazia. Tente de novo em instantes.",
            **empty,
        }

    mbps = received * 8 / elapsed / 1_000_000
    mbps_text = f"{mbps:.1f}".replace(".", ",")
    return {
        "ok": True,
        "message": f"Velocidade de download medida: {mbps_text} Mbps",
        "mbps": round(mbps, 2),
        "seconds": round(elapsed, 3),
        "bytes": received,
        "server": "speed.cloudflare.com",
    }


# ---------------------------------------------------------------------------
# Rotas (integradas pelo roteador principal em src/server_http.py)
# ---------------------------------------------------------------------------


def routes() -> dict[str, Callable[..., Any]]:
    """Mapeia ``/api/<nome>`` para as funções deste módulo."""
    return {
        "/api/network_status": get_status,
        "/api/network_fix": fix_tcp_settings,
        "/api/network_dns_flush": flush_dns_cache,
        "/api/network_speedtest": speedtest,
    }
