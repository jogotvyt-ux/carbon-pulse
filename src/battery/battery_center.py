"""Centro de bateria do Carbon Pulse (Windows).

Lê o estado real da bateria pelo WMI/CIM do Windows (nunca inventa valores):

- porcentagem e estado de carga;
- tempo restante somente quando o Windows informa um valor válido;
- capacidade atual, capacidade de carga completa e capacidade de projeto;
- saúde estimada e desgaste (quando a capacidade de projeto é exposta);
- contagem de ciclos, tensão, taxas de carga/descarga e temperatura (se exposta);
- fonte de energia (tomada ou bateria).

Também:
- lista e troca o esquema de energia ativo via ``powercfg`` (somente esquemas
  que já existem no PC; o esquema anterior é devolvido para desfazer);
- gera o relatório HTML nativo (``powercfg /batteryreport``) em ``exports\\``;
- gera um resumo HTML próprio com os dados reais quando o nativo não funciona;
- produz alertas e recomendações a partir dos dados reais.

NUNCA altera firmware, limite de carga do fabricante nem configurações da
bateria: é leitura + troca de esquema de energia já existente no Windows.

Contrato do projeto: ``routes()`` devolve ``{"/api/<nome>": callable}``.
"""

from __future__ import annotations

import html
import json
import locale
import os
import re
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

__all__ = [
    "KNOWN_PROFILES",
    "get_status",
    "list_profiles",
    "set_profile",
    "export_battery_report",
    "export_summary_html",
    "routes",
]

# ---------------------------------------------------------------------------
# Caminhos (usa src/core/paths.py quando existir; senão, calcula a raiz)
# ---------------------------------------------------------------------------
try:  # quando o projeto é importado como pacote (src no sys.path)
    from core.paths import BASE as _BASE, EXPORT_DIR as _EXPORT_DIR  # type: ignore
except Exception:  # pragma: no cover - depende do ambiente de execução
    try:  # quando é importado como src.battery.battery_center
        from src.core.paths import BASE as _BASE, EXPORT_DIR as _EXPORT_DIR  # type: ignore
    except Exception:
        _BASE = Path(__file__).resolve().parents[2]
        _EXPORT_DIR = _BASE / "exports"

BASE: Path = Path(_BASE)
EXPORT_DIR: Path = Path(_EXPORT_DIR)

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_U32_MAX = 0xFFFFFFFF
_CACHE_TTL = 10.0  # segundos (baixo consumo: evita chamar o WMI a cada tela)
_STATUS_CACHE: dict[str, Any] = {"at": 0.0, "data": None}

# Esquemas de energia padrão do Windows (GUIDs fixos e documentados).
KNOWN_PROFILES: tuple[dict[str, str], ...] = (
    {
        "id": "economia",
        "name": "Economia de energia",
        "guid": "a1841308-3541-4fab-bc81-f71556ef3257",
    },
    {
        "id": "equilibrado",
        "name": "Equilibrado",
        "guid": "381b4222-f694-41f0-9685-ff5bb260df2e",
    },
    {
        "id": "alto_desempenho",
        "name": "Alto desempenho",
        "guid": "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c",
    },
)

_GUID_RE = re.compile(
    r"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})"
    r"\s*\(([^()]*)\)"
)

_EMPTY_STATUS: dict[str, Any] = {
    "name": None,
    "manufacturer": None,
    "serial": None,
    "percent": None,
    "state": None,
    "power_source": None,
    "on_ac": None,
    "charging": None,
    "discharging": None,
    "remaining_time_min": None,
    "current_capacity_mwh": None,
    "full_charge_capacity_mwh": None,
    "design_capacity_mwh": None,
    "health_percent": None,
    "wear_percent": None,
    "cycle_count": None,
    "voltage_mv": None,
    "design_voltage_mv": None,
    "charge_rate_mw": None,
    "discharge_rate_mw": None,
    "temperature_c": None,
}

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
    """Registra no histórico do projeto quando src/core/db.py existir."""
    try:
        try:
            from core import db  # type: ignore
        except Exception:
            from src.core import db  # type: ignore
        db.add_history(action, detail, json.dumps(undo, ensure_ascii=False), status)
        return True
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Leitura da bateria
# ---------------------------------------------------------------------------
_BATTERY_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$b  = Get-CimInstance Win32_Battery | Select-Object -First 1
$sd = Get-WmiObject -Namespace root/wmi -Class BatteryStaticData | Select-Object -First 1
if (-not $sd) { $sd = Get-CimInstance -Namespace root/wmi -Class BatteryStaticData }
$fc = Get-CimInstance -Namespace root/wmi -Class BatteryFullChargedCapacity | Select-Object -First 1
$st = Get-CimInstance -Namespace root/wmi -Class BatteryStatus | Select-Object -First 1
$cc = Get-CimInstance -Namespace root/wmi -Class BatteryCycleCount | Select-Object -First 1
$rt = Get-CimInstance -Namespace root/wmi -Class BatteryRuntime | Select-Object -First 1
$bt = Get-WmiObject -Namespace root/wmi -Class BatteryTemperature | Select-Object -First 1
$o = [ordered]@{
  name                 = $b.Name
  device_id            = $b.DeviceID
  percent              = $b.EstimatedChargeRemaining
  battery_status       = $b.BatteryStatus
  estimated_runtime_min = $b.EstimatedRunTime
  design_voltage_mv    = $b.DesignVoltage
  design_mwh           = $sd.DesignedCapacity
  manufacturer         = $sd.ManufactureName
  serial               = $sd.SerialNumber
  full_mwh             = $fc.FullChargedCapacity
  remaining_mwh        = $st.RemainingCapacity
  power_online         = $st.PowerOnline
  charging             = $st.Charging
  discharging          = $st.Discharging
  voltage_mv           = $st.Voltage
  charge_rate_mw       = $st.ChargeRate
  discharge_rate_mw    = $st.DischargeRate
  cycles               = $cc.CycleCount
  runtime_s            = $rt.EstimatedRuntime
  temperature_k10      = $bt.CurrentTemperature
}
$o | ConvertTo-Json -Compress
"""


def _int_or_none(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _clean_u32(value: Any, max_valid: int | None = None) -> int | None:
    """Converte inteiros não assinados do Windows descartando sentinelas."""
    number = _int_or_none(value)
    if number is None or number < 0 or number == _U32_MAX:
        return None
    if max_valid is not None and number > max_valid:
        return None
    return number


def _clean_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _state_label(
    percent: int | None, on_ac: bool | None, charging: bool | None, discharging: bool | None
) -> str:
    if charging:
        return "Carregando"
    if discharging:
        return "Descarregando"
    if on_ac:
        if percent is not None and percent >= 100:
            return "Carga completa (na tomada)"
        return "Conectado à tomada"
    if percent is not None:
        return "Em uso da bateria"
    return "Não disponível"


def _build_alerts(data: dict[str, Any]) -> list[dict[str, str]]:
    alerts: list[dict[str, str]] = []
    percent = data.get("percent")
    if percent is not None:
        if percent <= 10:
            alerts.append(
                {
                    "level": "critical",
                    "message": f"Bateria crítica ({percent}%). Conecte o carregador agora.",
                }
            )
        elif percent <= 20:
            alerts.append(
                {
                    "level": "warning",
                    "message": f"Bateria baixa ({percent}%). Conecte o carregador.",
                }
            )
    remaining = data.get("remaining_time_min")
    if remaining is not None and data.get("discharging") and remaining <= 30:
        alerts.append(
            {
                "level": "warning",
                "message": f"Tempo restante estimado baixo: {remaining} min.",
            }
        )
    wear = data.get("wear_percent")
    if wear is not None and wear >= 30:
        alerts.append(
            {
                "level": "warning",
                "message": (
                    f"Desgaste estimado da bateria em {_pt_number(wear, 1)}%. "
                    "A autonomia pode estar reduzida."
                ),
            }
        )
    cycles = data.get("cycle_count")
    if cycles is not None and cycles >= 800:
        alerts.append(
            {
                "level": "info",
                "message": f"Bateria com {cycles} ciclos de carga registrados.",
            }
        )
    if data.get("on_ac") and percent is not None and percent >= 95:
        alerts.append(
            {
                "level": "info",
                "message": "Na tomada com carga alta. O Carbon Pulse não altera limite de carga.",
            }
        )
    return alerts


def _build_recommendations(data: dict[str, Any]) -> list[str]:
    recs: list[str] = []
    percent = data.get("percent")
    if data.get("on_ac") and percent is not None and percent >= 95:
        recs.append(
            "Evite longos períodos a 100% na tomada sem necessidade. Se o fabricante "
            "oferecer limite de carga oficial, configure-o no aplicativo oficial dele "
            "(o Carbon Pulse não altera esse limite)."
        )
    wear = data.get("wear_percent")
    if wear is not None and wear >= 20:
        recs.append(
            "Desgaste acima de 20%: se a autonomia incomodar, verifique a bateria "
            "com a assistência autorizada do fabricante."
        )
    cycles = data.get("cycle_count")
    if cycles is not None and cycles >= 500:
        recs.append("Muitos ciclos de carga: considere avaliar a substituição da bateria.")
    if data.get("discharging"):
        recs.append(
            "Na bateria: reduza brilho, feche aplicativos pesados e use o perfil de "
            "economia de energia para aumentar a autonomia."
        )
    if data.get("design_capacity_mwh") is None:
        recs.append(
            "Este PC não expõe a capacidade de projeto, então saúde e desgaste ficam "
            "como 'Não disponível' (nada é estimado por chute)."
        )
    if data.get("temperature_c") is None:
        recs.append("A temperatura da bateria não é exposta por este PC.")
    return recs


def _build_status(raw: dict[str, Any]) -> dict[str, Any]:
    name = _clean_text(raw.get("name"))
    percent = _int_or_none(raw.get("percent"))
    if percent is not None:
        percent = max(0, min(100, percent))
    remaining_mwh = _clean_u32(raw.get("remaining_mwh"))
    full_mwh = _clean_u32(raw.get("full_mwh"))
    design_mwh = _clean_u32(raw.get("design_mwh"))

    present = bool(name or percent is not None or remaining_mwh is not None)
    if not present:
        return {
            "ok": True,
            "present": False,
            "message": "Este PC não tem bateria / não expõe dados.",
            **_EMPTY_STATUS,
            "alerts": [],
            "recommendations": [],
        }

    power_online = raw.get("power_online")
    on_ac: bool | None = bool(power_online) if isinstance(power_online, bool) else None
    battery_status = _int_or_none(raw.get("battery_status"))
    if on_ac is None and battery_status is not None:
        on_ac = battery_status in (2, 3)  # AC / carga completa
    charging = bool(raw["charging"]) if isinstance(raw.get("charging"), bool) else None
    discharging = bool(raw["discharging"]) if isinstance(raw.get("discharging"), bool) else None

    # Tempo restante: só faz sentido descarregando e com valor plausível.
    remaining_time_min: int | None = None
    if discharging:
        runtime_s = _clean_u32(raw.get("runtime_s"), max_valid=7 * 24 * 3600)
        runtime_min = _clean_u32(raw.get("estimated_runtime_min"), max_valid=7 * 24 * 60)
        if runtime_s:
            remaining_time_min = round(runtime_s / 60)
        elif runtime_min:
            remaining_time_min = runtime_min

    health: float | None = None
    wear: float | None = None
    if full_mwh and design_mwh and design_mwh > 0:
        health = round(min(100.0, full_mwh * 100.0 / design_mwh), 1)
        wear = round(max(0.0, 100.0 - health), 1)

    temperature: float | None = None
    k10 = _clean_u32(raw.get("temperature_k10"))
    if k10 and 1500 <= k10 <= 4500:  # 150 K .. 450 K: faixa plausível
        temperature = round(k10 / 10.0 - 273.15, 1)

    status: dict[str, Any] = {
        "ok": True,
        "present": True,
        "message": "Bateria detectada.",
        **_EMPTY_STATUS,
        "name": name,
        "manufacturer": _clean_text(raw.get("manufacturer")),
        "serial": _clean_text(raw.get("serial")),
        "percent": percent,
        "on_ac": on_ac,
        "charging": charging,
        "discharging": discharging,
        "power_source": (
            "Tomada (AC)" if on_ac else ("Bateria" if on_ac is False else "Não disponível")
        ),
        "remaining_time_min": remaining_time_min,
        "current_capacity_mwh": remaining_mwh,
        "full_charge_capacity_mwh": full_mwh,
        "design_capacity_mwh": design_mwh,
        "health_percent": health,
        "wear_percent": wear,
        "cycle_count": _clean_u32(raw.get("cycles")),
        "voltage_mv": _clean_u32(raw.get("voltage_mv")),
        "design_voltage_mv": _clean_u32(raw.get("design_voltage_mv")),
        "charge_rate_mw": _clean_u32(raw.get("charge_rate_mw")),
        "discharge_rate_mw": _clean_u32(raw.get("discharge_rate_mw")),
        "temperature_c": temperature,
    }
    status["state"] = _state_label(percent, on_ac, charging, discharging)
    status["alerts"] = _build_alerts(status)
    status["recommendations"] = _build_recommendations(status)
    return status


def get_status(force: bool = False) -> dict[str, Any]:
    """Estado real da bateria (cache curto de 10 s; ``force=True`` ignora)."""
    now = time.monotonic()
    cached = _STATUS_CACHE.get("data")
    if not force and cached is not None and now - _STATUS_CACHE["at"] < _CACHE_TTL:
        return cached

    raw, error = _run_powershell_json(_BATTERY_PS)
    if raw is None:
        result: dict[str, Any] = {
            "ok": False,
            "present": False,
            "message": "Não foi possível ler os dados da bateria"
            + (f": {error}" if error else "."),
            **_EMPTY_STATUS,
            "alerts": [],
            "recommendations": [],
        }
    else:
        result = _build_status(raw)

    _STATUS_CACHE["at"] = now
    _STATUS_CACHE["data"] = result
    return result


# ---------------------------------------------------------------------------
# Perfis de energia (powercfg)
# ---------------------------------------------------------------------------


def _query_schemes() -> tuple[list[dict[str, Any]], dict[str, Any] | None, str | None]:
    code, out, err = _run_console([_powercfg_exe(), "/list"], timeout=20)
    if code != 0 and not out:
        return [], None, err or "powercfg /list falhou."
    schemes: list[dict[str, Any]] = []
    for match in _GUID_RE.finditer(out):
        guid = match.group(1).lower()
        name = match.group(2).strip()
        if any(item["guid"] == guid for item in schemes):
            continue
        schemes.append({"guid": guid, "name": name or "Sem nome"})
    active: dict[str, Any] | None = None
    code, out_active, _ = _run_console([_powercfg_exe(), "/getactivescheme"], timeout=20)
    match = _GUID_RE.search(out_active or "")
    if code == 0 and match:
        active = {"guid": match.group(1).lower(), "name": match.group(2).strip()}
    elif schemes:
        active = schemes[0]
    return schemes, active, None


def list_profiles() -> dict[str, Any]:
    """Lista os esquemas de energia existentes e os perfis conhecidos."""
    schemes, active, error = _query_schemes()
    if error:
        return {"ok": False, "message": error, "schemes": [], "profiles": [], "active": None}

    active_guid = active["guid"] if active else None
    profiles: list[dict[str, Any]] = []
    for known in KNOWN_PROFILES:
        scheme = next((s for s in schemes if s["guid"] == known["guid"]), None)
        profiles.append(
            {
                "id": known["id"],
                "name": scheme["name"] if scheme else known["name"],
                "guid": known["guid"],
                "available": scheme is not None,
                "active": active_guid == known["guid"],
            }
        )

    custom_active = bool(
        active_guid and all(active_guid != known["guid"] for known in KNOWN_PROFILES)
    )
    profiles.append(
        {
            "id": "personalizado",
            "name": active["name"] if custom_active and active else "Personalizado",
            "guid": active_guid if custom_active else None,
            "available": custom_active,
            "active": custom_active,
            "hint": None
            if custom_active
            else "Nenhum esquema personalizado ativo. Esquemas do Windows podem ser ativados por GUID.",
        }
    )

    return {
        "ok": True,
        "message": "Esquemas de energia lidos do Windows.",
        "active": active,
        "schemes": [{**s, "active": s["guid"] == active_guid} for s in schemes],
        "profiles": profiles,
        "note": "O Carbon Pulse só ativa esquemas que já existem no PC; nada é criado ou apagado.",
    }


def set_profile(
    payload: dict[str, Any] | None = None,
    profile_id: str | None = None,
    guid: str | None = None,
) -> dict[str, Any]:
    """Ativa um esquema de energia já existente (ou desfaz com ``guid`` anterior)."""
    payload = payload or {}
    profile_id = profile_id or payload.get("id")
    guid = guid or payload.get("guid")

    schemes, active, error = _query_schemes()
    if error:
        return {"ok": False, "message": error}
    if not schemes:
        return {"ok": False, "message": "Nenhum esquema de energia foi encontrado neste PC."}

    target: dict[str, Any] | None = None
    if guid:
        target = next((s for s in schemes if s["guid"] == str(guid).lower()), None)
        label = f"GUID {guid}"
    elif profile_id:
        known = next((p for p in KNOWN_PROFILES if p["id"] == profile_id), None)
        if known is None:
            return {"ok": False, "message": f"Perfil desconhecido: {profile_id}."}
        target = next((s for s in schemes if s["guid"] == known["guid"]), None)
        label = known["name"]
    else:
        return {"ok": False, "message": "Informe o perfil (id) ou o GUID do esquema."}

    if target is None:
        return {
            "ok": False,
            "message": f"O esquema '{label}' não existe neste PC. Nada foi alterado.",
            "previous": active,
        }

    previous = active
    if previous and previous["guid"] == target["guid"]:
        return {
            "ok": True,
            "message": f"O esquema '{target['name']}' já está ativo.",
            "active": target,
            "previous": previous,
            "changed": False,
        }

    code, out, err = _run_console(
        [_powercfg_exe(), "/setactive", target["guid"]], timeout=20
    )
    if code != 0:
        return {
            "ok": False,
            "message": "O Windows recusou a troca de esquema"
            + (f": {(err or out).strip()}" if (err or out).strip() else "."),
            "previous": previous,
        }

    _, active_now, _ = _query_schemes()
    if not active_now or active_now["guid"] != target["guid"]:
        return {
            "ok": False,
            "message": "O Windows não confirmou a troca de esquema de energia.",
            "previous": previous,
            "active": active_now,
        }

    undo = {"action": "set_profile", "guid": previous["guid"] if previous else None}
    _record_history(
        "battery.profile",
        f"Esquema de energia ativado: {target['name']} ({target['guid']})",
        undo,
        "ok",
    )
    return {
        "ok": True,
        "message": f"Esquema de energia alterado para '{target['name']}'.",
        "active": active_now,
        "previous": previous,
        "changed": True,
        "undo": undo,
    }


# ---------------------------------------------------------------------------
# Relatórios HTML
# ---------------------------------------------------------------------------


def _export_dir() -> Path:
    return Path(EXPORT_DIR)


def _stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def export_battery_report(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """Gera o relatório HTML nativo ``powercfg /batteryreport`` em exports\\."""
    del payload  # rota POST: nenhum parâmetro é necessário
    out_dir = _export_dir()
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return {"ok": False, "message": f"Não foi possível criar exports\\: {exc}", "path": None}

    target = out_dir / f"battery-report-{_stamp()}.html"
    code, out, err = _run_console(
        [_powercfg_exe(), "/batteryreport", "/output", str(target)], timeout=90
    )

    if target.exists() and target.stat().st_size > 0:
        return {
            "ok": True,
            "message": "Relatório HTML nativo da bateria gerado.",
            "path": str(target),
            "size": target.stat().st_size,
            "exit_code": code,
        }

    if target.exists():
        try:
            target.unlink()
        except OSError:
            pass
    detail = (err or out or "").strip()
    return {
        "ok": False,
        "message": "O Windows não gerou o relatório de bateria"
        + (f": {detail}" if detail else "."),
        "path": None,
        "exit_code": code,
    }


def _pt_number(value: Any, digits: int | None = None) -> str:
    if value is None:
        return "Não disponível"
    if isinstance(value, bool):
        return "Sim" if value else "Não"
    if isinstance(value, int):
        return f"{value:,}".replace(",", ".")
    if isinstance(value, float):
        if digits is not None:
            text = f"{value:.{digits}f}"
        else:
            text = f"{value}"
        return text.replace(".", ",")
    return str(value)


def _fmt(value: Any, unit: str = "", digits: int | None = None) -> str:
    if value is None:
        return "Não disponível"
    if isinstance(value, bool):
        return "Sim" if value else "Não"
    text = _pt_number(value, digits)
    return f"{text} {unit}".strip()


def export_summary_html(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """Resumo HTML próprio (dados reais) quando o relatório nativo não funciona."""
    del payload
    status = get_status(force=True)
    profiles = list_profiles()
    out_dir = _export_dir()
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return {"ok": False, "message": f"Não foi possível criar exports\\: {exc}", "path": None}

    def esc(value: Any) -> str:
        return html.escape(_fmt(value))

    rows: list[tuple[str, str]] = [
        ("Bateria", esc(status.get("name"))),
        ("Fabricante", esc(status.get("manufacturer"))),
        ("Número de série", esc(status.get("serial"))),
        ("Porcentagem", esc(status.get("percent")) + ("%" if status.get("percent") is not None else "")),
        ("Estado", esc(status.get("state"))),
        ("Fonte de energia", esc(status.get("power_source"))),
        (
            "Tempo restante",
            esc(status.get("remaining_time_min")) + (" min" if status.get("remaining_time_min") is not None else ""),
        ),
        ("Capacidade atual", esc(status.get("current_capacity_mwh")) + (" mWh" if status.get("current_capacity_mwh") is not None else "")),
        ("Capacidade de carga completa", esc(status.get("full_charge_capacity_mwh")) + (" mWh" if status.get("full_charge_capacity_mwh") is not None else "")),
        ("Capacidade de projeto", esc(status.get("design_capacity_mwh")) + (" mWh" if status.get("design_capacity_mwh") is not None else "")),
        ("Saúde estimada", esc(status.get("health_percent")) + ("%" if status.get("health_percent") is not None else "")),
        ("Desgaste estimado", esc(status.get("wear_percent")) + ("%" if status.get("wear_percent") is not None else "")),
        ("Ciclos de carga", esc(status.get("cycle_count"))),
        ("Tensão atual", esc(status.get("voltage_mv")) + (" mV" if status.get("voltage_mv") is not None else "")),
        ("Temperatura da bateria", esc(status.get("temperature_c")) + (" °C" if status.get("temperature_c") is not None else "")),
        ("Esquema de energia ativo", esc((profiles.get("active") or {}).get("name"))),
    ]

    alerts = status.get("alerts") or []
    recs = status.get("recommendations") or []
    alerts_html = "".join(f"<li>{html.escape(a['message'])}</li>" for a in alerts) or "<li>Nenhum alerta.</li>"
    recs_html = "".join(f"<li>{html.escape(r)}</li>" for r in recs) or "<li>Nenhuma recomendação.</li>"
    rows_html = "".join(
        f"<tr><th>{html.escape(label)}</th><td>{value}</td></tr>" for label, value in rows
    )
    generated = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    target = out_dir / f"battery-summary-{_stamp()}.html"
    document = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<title>Carbon Pulse - Resumo da bateria</title>
<style>
  :root {{ color-scheme: dark; }}
  body {{ margin: 0; padding: 32px; background: #080607; color: #f2f2f2;
         font-family: "Segoe UI", Arial, sans-serif; }}
  h1 {{ color: #ff2d3f; font-size: 24px; margin: 0 0 4px; }}
  h2 {{ color: #ff2d3f; font-size: 16px; margin: 28px 0 8px; }}
  .meta {{ color: #8a8f98; font-size: 12px; margin-bottom: 24px; }}
  table {{ width: 100%; max-width: 760px; border-collapse: collapse; }}
  th, td {{ text-align: left; padding: 8px 12px; border-bottom: 1px solid #2a2426; }}
  th {{ color: #8a8f98; font-weight: 600; width: 40%; }}
  ul {{ max-width: 760px; padding-left: 20px; }}
  li {{ margin: 4px 0; }}
  footer {{ margin-top: 40px; color: #8a8f98; font-size: 12px; }}
</style>
</head>
<body>
  <h1>Carbon Pulse - Resumo da bateria</h1>
  <div class="meta">Gerado em {generated} • dados reais do Windows (WMI/CIM)</div>
  <table>{rows_html}</table>
  <h2>Alertas</h2>
  <ul>{alerts_html}</ul>
  <h2>Recomendações</h2>
  <ul>{recs_html}</ul>
  <footer>CARBON PULSE v0.2 • @estais_bem_morto</footer>
</body>
</html>
"""
    try:
        target.write_text(document, encoding="utf-8")
    except OSError as exc:
        return {"ok": False, "message": f"Não foi possível gravar o resumo: {exc}", "path": None}
    return {
        "ok": True,
        "message": "Resumo HTML da bateria gerado.",
        "path": str(target),
        "size": target.stat().st_size,
    }


# ---------------------------------------------------------------------------
# Rotas (integradas pelo roteador principal em src/server_http.py)
# ---------------------------------------------------------------------------


def routes() -> dict[str, Callable[..., Any]]:
    """Mapeia ``/api/<nome>`` para as funções deste módulo."""
    return {
        "/api/battery": get_status,
        "/api/battery/report": export_battery_report,
        "/api/battery/summary": export_summary_html,
        "/api/battery/profiles": list_profiles,
        "/api/battery/profile": set_profile,
    }
