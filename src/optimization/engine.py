# -*- coding: utf-8 -*-
"""
Carbon Pulse - motor de otimizações (Agente 9).

Une os catálogos (`catalog_a.ACTIONS` e `catalog_b.ACTIONS`), mostra o estado
REAL de cada item (via `status_check`, comparação dos pares de registro ou
aviso de que só existe script), gera uma prévia do que vai mudar, aplica UMA
ação por vez com snapshot + histórico no banco e permite desfazer por item ou
desfazer tudo.

Formato aceito de ação (campos alternativos entre parênteses)::

    {
      "id": "...", "name": "...", "category": "...",
      "description": "...", "benefit": "...",
      "risk": "low" | "medium" | "high",          # (risk_level)
      "admin": True | False,                     # (requires_admin)
      "status_check": callable,                  # (check / status_fn / is_applied)
      "pairs": [("HKCU\\Software\\Chave", "Valor", 1)],  # (registry / reg)
      "script": "powercfg /setactive ...",        # (command / cmd) ou callable
      "undo_script": "...",                      # (rollback) ou callable
    }

`pairs` também aceita dict `{caminho: {nome: valor}}`, dict único com
`path`/`name`/`value` e tuplas de 2 a 4 itens (ver `_parse_pairs`). Caminhos sem
raiz explícita são tratados como HKCU (escopo do usuário, sem exigir admin).

Nada é simulado: sem catálogo a lista volta vazia; sem admin a ação que exige
elevação falha com mensagem clara; toda escrita no registro é precedida de
snapshot (valores + snapshot das chaves via `core.regutil`) e registrada em
`core.db.add_history`.
"""
from __future__ import annotations

import importlib
import json
import subprocess
import threading
import unicodedata
from datetime import datetime

try:
    import winreg
except ImportError:  # pragma: no cover - o app é Windows
    winreg = None

_LOCK = threading.RLock()
_UNDO: dict[str, dict] = {}
_UNDO_ORDER: list[str] = []
_SCRIPT_TIMEOUT = 180

_ROOTS = {}
if winreg is not None:
    _ROOTS = {
        "HKCR": winreg.HKEY_CLASSES_ROOT,
        "HKEY_CLASSES_ROOT": winreg.HKEY_CLASSES_ROOT,
        "HKCU": winreg.HKEY_CURRENT_USER,
        "HKEY_CURRENT_USER": winreg.HKEY_CURRENT_USER,
        "HKLM": winreg.HKEY_LOCAL_MACHINE,
        "HKEY_LOCAL_MACHINE": winreg.HKEY_LOCAL_MACHINE,
        "HKU": winreg.HKEY_USERS,
        "HKEY_USERS": winreg.HKEY_USERS,
        "HKCC": winreg.HKEY_CURRENT_CONFIG,
        "HKEY_CURRENT_CONFIG": winreg.HKEY_CURRENT_CONFIG,
    }

_STATE_LABELS = {
    "applied": "Aplicado",
    "not_applied": "Não aplicado",
    "partial": "Parcial",
    "unknown": "Indisponível",
}

_RISK_LABELS = {"low": "Baixo", "medium": "Médio", "high": "Alto"}

_RISK_ALIASES = {
    "low": "low", "baixo": "low", "safe": "low", "seguro": "low", "leve": "low",
    "medium": "medium", "medio": "medium", "med": "medium", "médio": "medium",
    "moderado": "medium", "media": "medium", "média": "medium",
    "high": "high", "alto": "high", "alta": "high", "risky": "high",
    "perigoso": "high", "critico": "high", "crítico": "high",
}


# --------------------------------------------------------------------------
# Integração defensiva com src/core (A1) e com os catálogos (A7/A8)
# --------------------------------------------------------------------------
def _core(name: str):
    """Importa `core.<name>` (ou `src.core.<name>` fora do servidor)."""
    for pkg in ("core", "src.core"):
        try:
            return importlib.import_module(f"{pkg}.{name}")
        except Exception:
            continue
    return None


def _sibling(name: str):
    """Importa um módulo irmão de `src/optimization` em qualquer contexto."""
    for modname in (f"optimization.{name}", f"src.optimization.{name}", name):
        try:
            return importlib.import_module(modname)
        except Exception:
            continue
    return None


def is_admin() -> bool:
    """True quando o processo está elevado (necessário para ações HKLM etc.)."""
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


# --------------------------------------------------------------------------
# Primitivas de registro (o core.regutil não expõe tipo/visão, então aqui
# usamos winreg direto; snapshots e histórico usam o core)
# --------------------------------------------------------------------------
def _split_path(path: str):
    text = str(path or "").strip().replace("/", "\\").strip("\\")
    if not text:
        raise ValueError("Caminho de registro vazio.")
    parts = text.split("\\", 1)
    head = parts[0].rstrip(":").upper()
    root = _ROOTS.get(head)
    if root is None:
        # Sem raiz explícita: assume HKCU (escopo do usuário, sem admin).
        return winreg.HKEY_CURRENT_USER, text
    return root, parts[1] if len(parts) > 1 else ""


def _view_flag(view) -> int:
    if winreg is None or view in (None, "", 0, "0"):
        return 0
    try:
        numero = int(view)
    except (TypeError, ValueError):
        return 0
    if numero == 64:
        return winreg.KEY_WOW64_64KEY
    if numero == 32:
        return winreg.KEY_WOW64_32KEY
    return 0


def _reg_read(path: str, name: str, view=0) -> dict:
    """Lê um valor: {'exists', 'value', 'type', 'error'}."""
    if winreg is None:
        return {"exists": False, "value": None, "type": None,
                "error": "Registro do Windows indisponível nesta plataforma."}
    try:
        root, sub = _split_path(path)
        with winreg.OpenKey(root, sub, 0, winreg.KEY_READ | _view_flag(view)) as key:
            try:
                value, vtype = winreg.QueryValueEx(key, name or "")
            except FileNotFoundError:
                return {"exists": False, "value": None, "type": None, "error": None}
            return {"exists": True, "value": value, "type": vtype, "error": None}
    except FileNotFoundError:
        return {"exists": False, "value": None, "type": None, "error": None}
    except OSError as exc:
        return {"exists": False, "value": None, "type": None,
                "error": f"{type(exc).__name__}: {exc}"}


def _infer_type(value):
    """Deduz (tipo do registro, valor gravável) a partir do valor Python."""
    if winreg is None:
        return None, value
    if isinstance(value, bool):
        return winreg.REG_DWORD, int(value)
    if isinstance(value, int):
        if value > 0xFFFFFFFF or value < 0:
            return winreg.REG_QWORD, value
        return winreg.REG_DWORD, value
    if isinstance(value, (list, tuple)):
        return winreg.REG_MULTI_SZ, [str(item) for item in value]
    if isinstance(value, (bytes, bytearray)):
        return winreg.REG_BINARY, bytes(value)
    if value is None:
        return winreg.REG_SZ, ""
    return winreg.REG_SZ, str(value)


def _coerce(value, vtype):
    """Adapta o valor ao tipo do registro (tolerante a strings dos catálogos)."""
    if winreg is None or vtype is None:
        return value
    try:
        if vtype in (winreg.REG_DWORD, winreg.REG_DWORD_BIG_ENDIAN, winreg.REG_QWORD):
            return int(value)
        if vtype == winreg.REG_MULTI_SZ:
            if isinstance(value, (list, tuple)):
                return [str(item) for item in value]
            return [str(value)]
        if vtype == winreg.REG_BINARY:
            if isinstance(value, str):
                return value.encode("utf-8")
            return bytes(value)
        if vtype in (winreg.REG_SZ, winreg.REG_EXPAND_SZ):
            return "" if value is None else str(value)
    except (TypeError, ValueError):
        return value
    return value


def _reg_write(path: str, name: str, value, vtype=None, view=0) -> None:
    if winreg is None:
        raise OSError("Registro do Windows indisponível nesta plataforma.")
    root, sub = _split_path(path)
    if vtype is None:
        vtype, value = _infer_type(value)
    else:
        value = _coerce(value, vtype)
    with winreg.CreateKeyEx(root, sub, 0, winreg.KEY_SET_VALUE | _view_flag(view)) as key:
        winreg.SetValueEx(key, name or "", 0, vtype, value)


def _reg_delete(path: str, name: str, view=0) -> None:
    if winreg is None:
        return
    try:
        root, sub = _split_path(path)
        with winreg.OpenKey(root, sub, 0, winreg.KEY_SET_VALUE | _view_flag(view)) as key:
            winreg.DeleteValue(key, name or "")
    except FileNotFoundError:
        return


def _type_name(vtype):
    if winreg is None or vtype is None:
        return None
    names = {
        winreg.REG_SZ: "REG_SZ",
        winreg.REG_EXPAND_SZ: "REG_EXPAND_SZ",
        winreg.REG_BINARY: "REG_BINARY",
        winreg.REG_DWORD: "REG_DWORD",
        winreg.REG_DWORD_BIG_ENDIAN: "REG_DWORD_BIG_ENDIAN",
        winreg.REG_MULTI_SZ: "REG_MULTI_SZ",
        winreg.REG_QWORD: "REG_QWORD",
    }
    return names.get(vtype, f"TIPO_{vtype}")


def _canon(value):
    if isinstance(value, str):
        return value.rstrip("\x00")
    if isinstance(value, (list, tuple)):
        return [str(item).rstrip("\x00") for item in value]
    if isinstance(value, bytearray):
        return bytes(value)
    return value


def _values_equal(expected, actual) -> bool:
    """Compara o valor esperado (catálogo) com o real (registro)."""
    if isinstance(expected, bool) or isinstance(actual, bool):
        try:
            return int(expected) == int(actual)
        except (TypeError, ValueError):
            return False
    a, b = _canon(expected), _canon(actual)
    if a == b:
        return True
    if type(a) is not type(b):
        return str(a) == str(b)
    return False


def _display_value(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (bytes, bytearray)):
        return bytes(value).hex()
    if isinstance(value, (list, tuple)):
        return " | ".join(str(item) for item in value)
    return str(value)


# --------------------------------------------------------------------------
# Normalização de ações
# --------------------------------------------------------------------------
def _field(raw, *names, default=None):
    for name in names:
        if isinstance(raw, dict):
            if name in raw and raw[name] is not None:
                return raw[name]
        else:
            value = getattr(raw, name, None)
            if value is not None:
                return value
    return default


def _slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    out = []
    for ch in text.lower():
        if ch.isalnum():
            out.append(ch)
        elif out and out[-1] != "_":
            out.append("_")
    return "".join(out).strip("_") or "acao"


def _norm_risk(value) -> str:
    return _RISK_ALIASES.get(str(value or "").strip().lower(), "medium")


def _vtype_from(value):
    """Converte tipos textuais dos catálogos ('DWORD', 'SZ'...) em constantes."""
    if winreg is None or value is None:
        return None
    if isinstance(value, int):
        return value
    names = {
        "DWORD": winreg.REG_DWORD,
        "SZ": winreg.REG_SZ,
        "STRING": winreg.REG_SZ,
        "EXPAND_SZ": winreg.REG_EXPAND_SZ,
        "MULTI_SZ": winreg.REG_MULTI_SZ,
        "QWORD": winreg.REG_QWORD,
        "BINARY": winreg.REG_BINARY,
    }
    key = str(value).strip().upper().replace("REG_", "")
    return names.get(key)


def _parse_pairs(spec) -> list[dict]:
    """Aceita tuplas, dicts e listas em vários formatos e devolve pares."""
    pairs: list[dict] = []
    if not spec:
        return pairs

    def add(path, name, value, view=0, vtype=None):
        if path is None:
            return
        pairs.append({
            "path": str(path),
            "name": "" if name is None else str(name),
            "value": value,
            "view": view,
            "type": _vtype_from(vtype),
        })

    if isinstance(spec, dict):
        if any(k in spec for k in ("path", "key", "subkey")):
            spec = [spec]
        else:
            for path, item in spec.items():
                if isinstance(item, dict):
                    for name, value in item.items():
                        add(path, name, value)
                elif isinstance(item, (list, tuple)) and item and isinstance(item[0], (list, tuple)):
                    for entry in item:
                        if isinstance(entry, dict):
                            pairs.extend(_parse_pairs([dict(entry, path=entry.get("path") or path)]))
                        elif len(entry) >= 2:
                            add(path, entry[0], entry[1])
                else:
                    add(path, "", item)
            return pairs

    if not isinstance(spec, (list, tuple)):
        return pairs
    for entry in spec:
        if isinstance(entry, dict):
            path = entry.get("path") or entry.get("key") or entry.get("subkey")
            hive = entry.get("hive") or entry.get("root")
            if hive and path and not str(path).upper().startswith(tuple(_ROOTS)):
                path = f"{hive}\\{path}"
            view = entry.get("view", 0)
            values = entry.get("values")
            if isinstance(values, dict):
                for name, value in values.items():
                    add(path, name, value, view)
                continue
            add(path, entry.get("name", entry.get("value_name", "")),
                entry.get("value", entry.get("data")), view, entry.get("type"))
        elif isinstance(entry, (list, tuple)):
            if len(entry) == 4:
                add(f"{entry[0]}\\{entry[1]}", entry[2], entry[3])
            elif len(entry) == 3:
                add(entry[0], entry[1], entry[2])
            elif len(entry) == 2:
                add(entry[0], "", entry[1])
    return pairs


def normalize_action(raw, source: str = "externo") -> dict | None:
    """Normaliza uma ação de catálogo (dict/objeto) para o formato interno."""
    if raw is None:
        return None
    if isinstance(raw, str):
        raw = {"id": raw, "name": raw}
    if isinstance(raw, (tuple, list)) and len(raw) == 2 and isinstance(raw[1], dict):
        merged = dict(raw[1])
        merged.setdefault("id", raw[0])
        raw = merged
    if not isinstance(raw, dict) and not hasattr(raw, "get"):
        raw = {"id": getattr(raw, "id", None), "name": getattr(raw, "name", None)}

    action_id = _field(raw, "id", "key", "slug")
    name = _field(raw, "name", "title")
    if not action_id and not name:
        return None
    action_id = str(action_id) if action_id else _slugify(name)
    name = str(name) if name else action_id

    category = str(_field(raw, "category", "cat", "group", "section", default="geral")).strip()
    description = _field(raw, "description", "desc", "detail", default="") or ""
    benefit = _field(raw, "benefit", "benefits", "gain", "impact", default="") or ""
    if isinstance(benefit, (list, tuple)):
        benefit = "; ".join(str(item) for item in benefit)
    if not description:
        description = str(benefit)

    status_check = _field(raw, "status_check", "check", "status_fn", "is_applied")
    pairs = _parse_pairs(_field(raw, "pairs", "registry", "reg", "registry_pairs",
                                "values", "keys", "changes"))
    script = _field(raw, "script", "command", "cmd", "apply_script")
    if script is None:
        maybe_apply = _field(raw, "apply")
        if callable(maybe_apply) or isinstance(maybe_apply, (str, list, tuple)):
            script = maybe_apply
    undo_script = _field(raw, "undo_script", "rollback")
    if undo_script is None:
        maybe_undo = _field(raw, "undo")
        if callable(maybe_undo) or isinstance(maybe_undo, (str, list, tuple)):
            undo_script = maybe_undo

    tags = _field(raw, "tags", default=[]) or []
    if isinstance(tags, str):
        tags = [tags]

    compat = _field(raw, "compat", "compatible", "supported", default=None)
    compatible = compat if isinstance(compat, bool) else None
    compat_note = _field(raw, "compat_note", "compatibility", "note", default="") or ""
    if isinstance(compat, str) and not compat_note:
        compat_note = compat

    return {
        "id": action_id,
        "name": name,
        "category": category or "geral",
        "description": str(description),
        "benefit": str(benefit),
        "risk": _norm_risk(_field(raw, "risk", "risk_level", "danger", default="medium")),
        "admin": bool(_field(raw, "admin", "requires_admin", "needs_admin", default=False)),
        "kind": str(_field(raw, "kind", default="reg") or "reg").lower(),
        "status_check": status_check,
        "pairs": pairs,
        "script": script,
        "undo_script": undo_script,
        "compatible": compatible,
        "compat_note": str(compat_note),
        "tags": [str(tag) for tag in tags],
        "source": source,
    }


def _iter_catalog(data):
    """Percorre ACTIONS em lista, dict id->ação ou dict grupo->lista."""
    if data is None:
        return
    if isinstance(data, dict):
        if data and all(isinstance(value, (list, tuple)) for value in data.values()):
            for group, items in data.items():
                for item in items:
                    yield item, group
            return
        for key, item in data.items():
            if isinstance(item, dict):
                merged = dict(item)
                merged.setdefault("id", key)
                yield merged, None
            elif isinstance(item, (str, list, tuple)):
                yield item, None
    elif isinstance(data, (list, tuple)):
        for item in data:
            yield item, None


def available_actions() -> list[dict]:
    """Ações normalizadas dos catálogos A-F (vazio se ainda não existirem)."""
    found: list[dict] = []
    for catalog_name in ("catalog_a", "catalog_b", "catalog_c", "catalog_d", "catalog_e", "catalog_f"):
        module = _sibling(catalog_name)
        if module is None:
            continue
        for item, group in _iter_catalog(getattr(module, "ACTIONS", None)):
            action = normalize_action(item, source=catalog_name)
            if action is None:
                continue
            if group and action["category"] == "geral":
                action["category"] = str(group).strip().lower() or "geral"
            found.append(action)
    unique: dict[str, dict] = {}
    for action in found:
        unique.setdefault(action["id"], action)
    return list(unique.values())


def _catalog_index() -> dict[str, dict]:
    return {action["id"]: action for action in available_actions()}


def _find_action(action_or_id) -> dict | None:
    if isinstance(action_or_id, str):
        return _catalog_index().get(action_or_id)
    if isinstance(action_or_id, dict):
        if len(action_or_id) == 1 and "id" in action_or_id:
            return _catalog_index().get(str(action_or_id["id"]))
        return normalize_action(action_or_id, source="externo")
    return normalize_action(action_or_id, source="externo")


# --------------------------------------------------------------------------
# Estado real
# --------------------------------------------------------------------------
def _check_result(result):
    """Normaliza o retorno de status_check -> (estado, detalhe)."""
    if isinstance(result, bool):
        return ("applied" if result else "not_applied"), ""
    if isinstance(result, dict):
        detail = str(result.get("detail") or result.get("message") or "")
        state = result.get("state")
        if state in _STATE_LABELS:
            return state, detail
        applied = result.get("applied", result.get("ok"))
        if isinstance(applied, bool):
            return ("applied" if applied else "not_applied"), detail
        return "unknown", detail or "Verificação sem resultado."
    if isinstance(result, str):
        text = result.strip().lower()
        if text in ("applied", "aplicado", "active", "ativo", "on", "enabled", "true", "1"):
            return "applied", result
        if text in ("not_applied", "nao_aplicado", "não aplicado", "off", "disabled", "inactive", "false", "0"):
            return "not_applied", result
        if text in ("partial", "parcial"):
            return "partial", result
        return "unknown", result
    if result is None:
        return "unknown", ""
    return "unknown", str(result)


def _pairs_state(pairs: list[dict]):
    matched = 0
    total = 0
    errors = []
    for pair in pairs:
        current = _reg_read(pair["path"], pair["name"], pair.get("view", 0))
        if current.get("error"):
            errors.append(f"{pair['path']}: {current['error']}")
            continue
        total += 1
        if current["exists"] and _values_equal(pair["value"], current["value"]):
            matched += 1
    detail = ""
    if errors:
        detail = "; ".join(errors[:3])
    if total == 0:
        return "unknown", detail or "Sem pares de registro legíveis."
    if matched == total:
        return "applied", f"{matched}/{total} valores já estão como o esperado."
    if matched == 0:
        return "not_applied", (f"0/{total} valores aplicados." + (f" {detail}" if detail else ""))
    return "partial", f"{matched}/{total} valores aplicados." + (f" {detail}" if detail else "")


def _spec_check(spec: dict):
    """Avalia status_check declarativo {'hive','subkey','name','expect'}."""
    if "expect" not in spec:
        return None
    path = spec.get("path")
    if not path:
        hive = spec.get("hive") or "HKCU"
        sub = spec.get("subkey") or spec.get("key") or ""
        path = f"{hive}\\{sub}" if sub else hive
    name = spec.get("name", "")
    current = _reg_read(path, name, spec.get("view", 0))
    if current.get("error"):
        return "unknown", f"Erro ao verificar {path}: {current['error']}"
    expect = spec["expect"]
    if current["exists"] and _values_equal(expect, current["value"]):
        return "applied", f"{path}\\{name or '(padrão)'} = {_display_value(expect)}"
    actual = _display_value(current["value"]) if current["exists"] else "não existe"
    return "not_applied", f"Atual: {actual}; esperado: {_display_value(expect)}"


def status_for(action: dict) -> dict:
    """Estado real de uma ação normalizada: {'state','label','detail'}."""
    state = None
    detail = ""
    check = action.get("status_check")
    if check is not None:
        if isinstance(check, dict):
            spec_result = _spec_check(check)
            state, detail = spec_result if spec_result else _check_result(check)
        else:
            try:
                result = check() if callable(check) else check
                state, detail = _check_result(result)
            except Exception as exc:
                state, detail = "unknown", f"Erro na verificação: {type(exc).__name__}: {exc}"
    if action.get("pairs"):
        pair_state, pair_detail = _pairs_state(action["pairs"])
        if state is None or state == "unknown":
            if detail and pair_detail:
                detail = f"{detail} | {pair_detail}"
            state, detail = pair_state, (pair_detail or detail)
        elif pair_state != "unknown" and pair_state != state:
            # status_check e pares discordam: o estado honesto é "parcial".
            original = state
            state = "partial"
            detail = f"Verificação: {original}; registro: {pair_detail}" + (
                f" | {detail}" if detail else "")
    if state is None:
        state = "unknown"
        detail = detail or "Sem verificação automática para esta ação."
    return {"state": state, "label": _STATE_LABELS.get(state, "Indisponível"), "detail": detail}


def _compatibility(action: dict):
    compatible = action.get("compatible")
    if callable(compatible):
        try:
            compatible = compatible()
        except Exception:
            compatible = None
    note = action.get("compat_note") or ""
    if compatible is None:
        compatible = True
    return bool(compatible), note, is_admin()


def _undoable(action: dict) -> bool:
    return bool(action.get("pairs")) or action.get("undo_script") is not None


def public_action(action: dict) -> dict:
    """Versão JSON da ação com estado, compatibilidade e botões possíveis."""
    status = status_for(action)
    compatible, compat_note, admin_ok = _compatibility(action)
    action_id = action["id"]
    has_pairs = bool(action.get("pairs"))
    has_script = action.get("script") is not None
    can_apply = (
        compatible
        and (not action["admin"] or admin_ok)
        and status["state"] != "applied"
        and action_id not in _UNDO
        and (has_pairs or has_script)
    )
    return {
        "id": action_id,
        "name": action["name"],
        "category": action["category"],
        "description": action["description"],
        "benefit": action["benefit"],
        "risk": action["risk"],
        "risk_label": _RISK_LABELS.get(action["risk"], action["risk"]),
        "admin": action["admin"],
        "admin_ok": admin_ok,
        "compatible": compatible,
        "compat_note": compat_note,
        "state": status["state"],
        "state_label": status["label"],
        "state_detail": status["detail"],
        "has_pairs": has_pairs,
        "has_script": has_script,
        "kind": action.get("kind", "reg"),
        "undoable": _undoable(action),
        "can_apply": can_apply,
        "can_undo": action_id in _UNDO,
        "tags": list(action.get("tags", [])),
        "source": action.get("source", ""),
    }


def list_actions(query: str | None = None, category: str | None = None) -> list[dict]:
    """Lista as ações com estado real, filtrando por busca e categoria."""
    text = (query or "").strip().lower()
    cat = (category or "").strip().lower()
    out = []
    for action in available_actions():
        if cat and cat not in ("all", "todas", "*") and action["category"].lower() != cat:
            continue
        if text:
            haystack = " ".join([
                action["id"], action["name"], action["category"],
                action["description"], action["benefit"], " ".join(action["tags"]),
            ]).lower()
            if text not in haystack:
                continue
        out.append(public_action(action))
    out.sort(key=lambda item: (item["category"], item["name"].lower()))
    return out


def categories() -> list[str]:
    """Categorias presentes nos catálogos (ordem alfabética)."""
    return sorted({action["category"] for action in available_actions()})


# --------------------------------------------------------------------------
# Prévia, aplicação e desfazer
# --------------------------------------------------------------------------
def _script_text(script) -> str:
    if callable(script):
        doc = (script.__doc__ or "").strip().splitlines()
        text = f"Função interna: {getattr(script, '__name__', 'script')}"
        return f"{text} - {doc[0]}" if doc else text
    if isinstance(script, (list, tuple)):
        return " ".join(str(item) for item in script)
    return str(script)


def _run_script(script) -> dict:
    if script is None:
        return {"ok": True, "output": "", "command": ""}
    command = _script_text(script)
    if callable(script):
        try:
            result = script()
            return {"ok": True, "command": command,
                    "output": "" if result is None else str(result)}
        except Exception as exc:
            return {"ok": False, "command": command,
                    "output": f"{type(exc).__name__}: {exc}"}
    if isinstance(script, (list, tuple)):
        cmd, shell = [str(item) for item in script], False
    else:
        text = str(script).strip()
        if text.lower().startswith(("powershell", "pwsh", "cmd ")):
            cmd, shell = text, True
        else:
            # Os catálogos declaram scripts em PowerShell.
            cmd = ["powershell", "-NoProfile", "-NonInteractive",
                   "-ExecutionPolicy", "Bypass", "-Command", text]
            shell = False
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            cmd, shell=shell, capture_output=True, text=True,
            timeout=_SCRIPT_TIMEOUT, creationflags=flags,
        )
        output = (proc.stdout or "")
        if proc.stderr:
            output = f"{output}\n{proc.stderr}" if output else proc.stderr
        return {"ok": proc.returncode == 0, "command": command,
                "output": output.strip()[:4000], "code": proc.returncode}
    except Exception as exc:
        return {"ok": False, "command": command,
                "output": f"{type(exc).__name__}: {exc}"}


def preview(action_or_id) -> dict:
    """Mostra o que mudaria (valores atuais -> novos), avisos e desfazer."""
    action = _find_action(action_or_id)
    if action is None:
        return {"ok": False, "message": "Otimização não encontrada."}
    status = status_for(action)
    changes = []
    for pair in action["pairs"]:
        current = _reg_read(pair["path"], pair["name"], pair.get("view", 0))
        new_type = pair.get("type") or _infer_type(pair["value"])[0]
        changes.append({
            "kind": "registry",
            "path": pair["path"],
            "name": pair["name"] or "(padrão)",
            "exists": current["exists"],
            "current": _display_value(current["value"]) if current["exists"] else None,
            "current_type": _type_name(current["type"]) if current["exists"] else None,
            "new": _display_value(pair["value"]),
            "new_type": _type_name(new_type),
            "same": bool(current["exists"]) and _values_equal(pair["value"], current["value"]),
            "error": current.get("error"),
        })
    if action["script"] is not None:
        changes.append({
            "kind": "script",
            "command": _script_text(action["script"]),
            "detail": "Executa um comando do sistema (não é possível pré-visualizar o efeito exato).",
        })
    warnings = []
    if action["admin"] and not is_admin():
        warnings.append("Requer privilégios de administrador.")
    if action["risk"] == "high":
        warnings.append("Risco ALTO: pode alterar o funcionamento do sistema. Confirmação obrigatória.")
    if action.get("compatible") is False:
        warnings.append(action.get("compat_note") or "Ação marcada como incompatível com este sistema.")
    if not action["pairs"] and action["script"] is None:
        warnings.append("Esta ação não declara nenhuma mudança executável.")
    return {
        "ok": True,
        "id": action["id"],
        "name": action["name"],
        "category": action["category"],
        "risk": action["risk"],
        "risk_label": _RISK_LABELS.get(action["risk"], action["risk"]),
        "admin": action["admin"],
        "state": status["state"],
        "state_label": status["label"],
        "changes": changes,
        "warnings": warnings,
        "undoable": _undoable(action),
    }


def _core_snapshots(pairs: list[dict]) -> dict:
    """Snapshot das chaves via core.regutil (guardado no histórico)."""
    regutil = _core("regutil")
    if not regutil or not hasattr(regutil, "snapshot"):
        return {}
    snapshots = {}
    for path in {pair["path"] for pair in pairs}:
        try:
            snapshots[path] = regutil.snapshot(path, recursive=False)
        except Exception:
            continue
    return snapshots


def _record_history(action: str, detail: str, undo_payload, status: str) -> None:
    """Grava no histórico do banco (core.db) sem derrubar a operação."""
    db = _core("db")
    if not db or not hasattr(db, "add_history"):
        return
    try:
        payload = None
        if undo_payload is not None:
            payload = json.dumps(undo_payload, ensure_ascii=False, default=str)
        db.add_history(action, detail, payload, status)
    except Exception:
        return


def _restore_entries(entries: list[dict]) -> dict:
    errors = []
    for entry in entries:
        try:
            if entry["existed"]:
                _reg_write(entry["path"], entry["name"], entry["value"],
                           entry["type"], entry.get("view", 0))
            else:
                _reg_delete(entry["path"], entry["name"], entry.get("view", 0))
        except Exception as exc:
            errors.append(f"{entry['path']}\\{entry['name'] or '(padrão)'}: {exc}")
    return {"ok": not errors, "errors": errors}


def apply(action_or_id, confirm: bool = False) -> dict:
    """Aplica UMA ação com snapshot, rollback em caso de falha e histórico."""
    action = _find_action(action_or_id)
    if action is None:
        return {"ok": False, "message": "Otimização não encontrada."}
    action_id = action["id"]
    if action["risk"] == "high" and not confirm:
        return {"ok": False, "needs_confirm": True,
                "message": "Risco alto: confirme antes de aplicar."}
    if action["admin"] and not is_admin():
        return {"ok": False, "needs_admin": True,
                "message": "Esta ação exige executar o Carbon Pulse como administrador."}
    if action.get("compatible") is False:
        return {"ok": False,
                "message": action.get("compat_note") or "Ação incompatível com este sistema."}
    if not action["pairs"] and action["script"] is None:
        return {"ok": False, "message": "Ação sem mudanças executáveis."}

    with _LOCK:
        if action_id in _UNDO:
            return {"ok": False, "message":
                    "Esta ação já foi aplicada nesta sessão. Desfaça antes de aplicar de novo."}
        status = status_for(action)
        if status["state"] == "applied":
            return {"ok": False, "message": "Esta ação já está aplicada neste sistema."}

        entries = []
        for pair in action["pairs"]:
            current = _reg_read(pair["path"], pair["name"], pair.get("view", 0))
            if current.get("error"):
                return {"ok": False, "message":
                        f"Não foi possível ler o estado atual de {pair['path']}: {current['error']}"}
            entries.append({
                "path": pair["path"],
                "name": pair["name"],
                "view": pair.get("view", 0),
                "existed": current["exists"],
                "value": current["value"],
                "type": current["type"],
            })

        core_snapshots = _core_snapshots(action["pairs"])
        written = []
        script_result = None
        try:
            for pair in action["pairs"]:
                _reg_write(pair["path"], pair["name"], pair["value"],
                           pair.get("type"), pair.get("view", 0))
                written.append(pair)
            if action["script"] is not None:
                script_result = _run_script(action["script"])
                if not script_result["ok"]:
                    raise RuntimeError(
                        f"script falhou: {script_result['output'] or 'sem saída'}")
        except Exception as exc:
            rollback = _restore_entries(list(reversed(entries[:len(written)])))
            _record_history(
                action["name"], f"Falha ao aplicar: {exc}", None, "erro")
            return {
                "ok": False,
                "message": f"Falha ao aplicar: {exc}",
                "rolled_back": rollback["ok"],
                "rollback_errors": rollback["errors"],
            }

        record = {
            "action_id": action_id,
            "name": action["name"],
            "entries": entries,
            "undo_script": action["undo_script"],
            "applied_at": datetime.now().isoformat(timespec="seconds"),
        }
        _UNDO[action_id] = record
        _UNDO_ORDER.append(action_id)

        changed = len(entries)
        _record_history(
            action["name"],
            f"{changed} valor(es) de registro" + (" + script" if script_result else ""),
            {"action_id": action_id, "entries": entries, "snapshots": core_snapshots},
            "ok",
        )
        return {
            "ok": True,
            "message": f"Aplicação concluída: {action['name']}",
            "id": action_id,
            "undoable": _undoable(action),
            "script": script_result,
        }


def undo(action_id: str) -> dict:
    """Desfaz uma ação aplicada nesta sessão restaurando o snapshot exato."""
    with _LOCK:
        record = _UNDO.get(str(action_id))
        if record is None:
            return {"ok": False, "message": "Nada para desfazer para esta ação."}
        result = _restore_entries(list(reversed(record["entries"])))
        if result["ok"] and record.get("undo_script") is not None:
            script_result = _run_script(record["undo_script"])
            if not script_result["ok"]:
                result = {"ok": False, "errors": [
                    f"script de desfazer: {script_result['output'] or 'sem saída'}"]}
        if not result["ok"]:
            return {
                "ok": False,
                "message": "Não foi possível restaurar tudo: " + "; ".join(result["errors"]),
                "errors": result["errors"],
            }
        _UNDO.pop(str(action_id), None)
        if action_id in _UNDO_ORDER:
            _UNDO_ORDER.remove(action_id)
        _record_history(f"Desfazer: {record['name']}", "Snapshot restaurado", None, "desfeito")
        return {"ok": True, "message": f"Desfeito: {record['name']}", "id": action_id}


def undo_all() -> dict:
    """Desfaz todas as ações aplicadas nesta sessão (ordem inversa)."""
    with _LOCK:
        results = []
        for action_id in list(reversed(_UNDO_ORDER)):
            item = undo(action_id)
            results.append({"id": action_id, **item})
        ok = all(item["ok"] for item in results)
        done = sum(1 for item in results if item["ok"])
        message = ("Nada para desfazer." if not results else
                   f"{done}/{len(results)} ações desfeitas.")
        return {"ok": ok, "message": message, "results": results}


def applied_actions() -> list[dict]:
    """Ações aplicadas nesta sessão que ainda podem ser desfeitas."""
    with _LOCK:
        return [
            {
                "id": action_id,
                "name": _UNDO[action_id]["name"],
                "applied_at": _UNDO[action_id]["applied_at"],
            }
            for action_id in reversed(_UNDO_ORDER)
            if action_id in _UNDO
        ]


# --------------------------------------------------------------------------
# Reaplicar ajustes que o sistema reverteu
# --------------------------------------------------------------------------
_HISTORY_LIMIT = 1000
_UNDO_PREFIX = "Desfazer: "


def _history_rows(limit: int = _HISTORY_LIMIT) -> list[dict]:
    """Lê as entradas do histórico do banco, das mais novas para as mais antigas."""
    db = _core("db")
    if db is None or not hasattr(db, "query"):
        return []
    try:
        rows = db.query(
            "SELECT id, ts, action, detail, undo_json, status FROM history "
            "ORDER BY id DESC LIMIT ?",
            (int(limit),),
        )
    except Exception:
        return []
    return rows if isinstance(rows, list) else []


def _applied_records(limit: int = _HISTORY_LIMIT) -> list[dict]:
    """Ajustes aplicados pelo motor segundo o histórico (o mais recente por id).

    Só entram registros do fluxo normal de aplicar (undo_json com ``action_id``
    e ``entries``). Um "Desfazer" posterior é respeitado: o que o usuário
    desfez não conta como revertido pelo sistema.
    """
    undo_ids: dict[str, int] = {}
    latest: dict[str, dict] = {}
    for row in _history_rows(limit):
        try:
            row_id = int(row.get("id"))
        except (TypeError, ValueError):
            continue
        action_text = str(row.get("action") or "")
        if action_text.startswith(_UNDO_PREFIX):
            name = action_text[len(_UNDO_PREFIX):].strip()
            undo_ids.setdefault(name, row_id)
            continue
        if str(row.get("status") or "") != "ok" or not row.get("undo_json"):
            continue
        try:
            data = json.loads(row["undo_json"])
        except (TypeError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        action_id = data.get("action_id")
        entries = data.get("entries")
        if not action_id or not isinstance(entries, list) or action_id in latest:
            continue
        undo_id = undo_ids.get(action_text.strip())
        if undo_id is not None and undo_id > row_id:
            continue
        latest[str(action_id)] = {
            "id": str(action_id),
            "name": action_text or str(action_id),
            "ts": row.get("ts") or "",
            "entries": entries,
        }
    return list(latest.values())


def listar_revertidos() -> dict:
    """Lista ajustes aplicados que o sistema reverteu.

    Lê o histórico do banco, confere o estado ATUAL de cada ajuste com as
    verificações do próprio motor (`status_for`) e devolve os que não estão
    mais aplicados, com o estado esperado e o atual. Ajustes sem verificação
    automática vão para ``unverified`` com o motivo (nada é adivinhado).
    """
    if _core("db") is None:
        return {"ok": False, "message": "Histórico indisponível: banco não encontrado.",
                "reverted": [], "count": 0, "unverified": []}

    reverted: list[dict] = []
    unverified: list[dict] = []
    for record in _applied_records():
        action = _find_action(record["id"])
        if action is None:
            unverified.append({
                "id": record["id"],
                "name": record["name"],
                "reason": "Esta otimização não existe mais no catálogo.",
            })
            continue
        status = status_for(action)
        if status["state"] == "applied":
            continue
        item = {
            "id": record["id"],
            "name": action["name"],
            "expected_state": "applied",
            "expected_label": _STATE_LABELS["applied"],
            "current_state": status["state"],
            "current_label": status["label"],
            "detail": status["detail"],
            "last_applied": record["ts"],
        }
        if action.get("admin"):
            item["admin"] = True
        if status["state"] == "unknown":
            item["reason"] = status["detail"] or "Sem verificação automática."
            unverified.append(item)
        else:
            reverted.append(item)

    if not reverted and not unverified:
        message = "Nenhum ajuste revertido: os ajustes aplicados continuam ativos."
    else:
        message = f"{len(reverted)} ajuste(s) revertido(s) pelo sistema."
        if unverified:
            message += f" {len(unverified)} sem verificação automática."
    return {
        "ok": True,
        "message": message,
        "reverted": reverted,
        "count": len(reverted),
        "unverified": unverified,
    }


def reaplicar(payload: dict) -> dict:
    """Reaplica ajustes revertidos, com snapshot e histórico como no fluxo normal.

    ``payload`` aceita ``{"ids": [...]}`` para reaplicar só esses itens; vazio
    (ou sem ids) reaplica todos os revertidos de `listar_revertidos`.
    ``confirm`` libera ações de risco alto, igual a `apply`.
    """
    payload = payload if isinstance(payload, dict) else {}
    raw_ids = payload.get("ids")
    if isinstance(raw_ids, str):
        raw_ids = [raw_ids]
    ids: list[str] = []
    if isinstance(raw_ids, (list, tuple)):
        for item in raw_ids:
            text = str(item).strip()[:200]
            if text and text not in ids:
                ids.append(text)
    confirm = bool(payload.get("confirm"))

    if not ids:
        check = listar_revertidos()
        if not check.get("ok"):
            return {"ok": False,
                    "message": check.get("message") or "Não foi possível ler o histórico.",
                    "reaplicados": [], "falhas": []}
        ids = [item["id"] for item in check["reverted"]]
        if not ids:
            return {"ok": True,
                    "message": "Nada para reaplicar: nenhum ajuste foi revertido.",
                    "reaplicados": [], "falhas": []}

    reaplicados: list[dict] = []
    falhas: list[dict] = []
    for action_id in ids:
        action = _find_action(action_id)
        if action is None:
            falhas.append({"id": action_id, "name": action_id,
                           "message": "Otimização não encontrada no catálogo."})
            continue
        status = status_for(action)
        if action_id in _UNDO and status["state"] != "applied":
            # O registro de desfazer da sessão ficou vencido: o sistema já reverteu.
            with _LOCK:
                _UNDO.pop(action_id, None)
                if action_id in _UNDO_ORDER:
                    _UNDO_ORDER.remove(action_id)
        result = apply(action_id, confirm=confirm)
        if result.get("ok"):
            reaplicados.append({"id": action_id, "name": action["name"],
                                "message": result.get("message", "")})
            continue
        failure = {"id": action_id, "name": action["name"],
                   "message": result.get("message") or "Falha ao reaplicar."}
        if result.get("needs_admin"):
            failure["admin"] = True
        if result.get("needs_confirm"):
            failure["needs_confirm"] = True
        falhas.append(failure)

    ok = not falhas
    message = (f"{len(reaplicados)} ajuste(s) reaplicado(s) com sucesso." if ok else
               f"{len(reaplicados)} reaplicado(s), {len(falhas)} falha(s).")
    out = {"ok": ok, "message": message,
           "reaplicados": reaplicados, "falhas": falhas}
    if any(item.get("admin") for item in falhas):
        out["admin"] = True
    return out


# --------------------------------------------------------------------------
# Rotas HTTP (/api/optimizer/...)
# --------------------------------------------------------------------------
def _id_from(payload) -> str | None:
    if not isinstance(payload, dict):
        return None
    value = payload.get("id")
    if not isinstance(value, str) or not value.strip():
        return None
    return value.strip()[:200]


def _api_list(payload=None):
    filters = payload if isinstance(payload, dict) else {}
    items = list_actions(query=filters.get("query"), category=filters.get("category"))
    return {"ok": True, "actions": items, "categories": categories(),
            "count": len(items), "is_admin": is_admin()}


def _api_status(payload=None):
    action_id = _id_from(payload)
    action = _find_action(action_id) if action_id else None
    if action is None:
        return {"ok": False, "message": "Otimização não encontrada."}
    return {"ok": True, "id": action_id, **status_for(action)}


def _api_preview(payload=None):
    return preview(_id_from(payload))


def _api_apply(payload=None):
    payload = payload or {}
    return apply(_id_from(payload), confirm=bool(payload.get("confirm")))


def _api_undo(payload=None):
    action_id = _id_from(payload)
    if not action_id:
        return {"ok": False, "message": "Informe o id da ação."}
    return undo(action_id)


def _api_undo_all(payload=None):
    return undo_all()


def _api_applied(payload=None):
    actions = applied_actions()
    return {"ok": True, "actions": actions, "count": len(actions)}


def _api_reapply_check(payload=None):
    return listar_revertidos()


def _api_reapply(payload=None):
    return reaplicar(payload if isinstance(payload, dict) else {})


def _api_profiles(payload=None):
    profiles = _sibling("profiles")
    if profiles is None or not hasattr(profiles, "list_profiles"):
        return {"ok": False, "message": "Módulo de perfis indisponível."}
    return {"ok": True, "profiles": profiles.list_profiles()}


def _api_profile_preview(payload=None):
    payload = payload or {}
    profiles = _sibling("profiles")
    if profiles is None:
        return {"ok": False, "message": "Módulo de perfis indisponível."}
    ids = payload.get("ids")
    return profiles.preview_profile(payload.get("id"), ids=ids if isinstance(ids, list) else None)


def _api_profile_apply(payload=None):
    payload = payload or {}
    profiles = _sibling("profiles")
    if profiles is None:
        return {"ok": False, "message": "Módulo de perfis indisponível."}
    ids = payload.get("ids")
    return profiles.apply_profile(
        payload.get("id"),
        confirm=bool(payload.get("confirm")),
        ids=ids if isinstance(ids, list) else None,
    )


def routes() -> dict:
    """Rotas do módulo para o roteador central (src/server_http.py)."""
    return {
        "/api/optimizer/list": _api_list,
        "/api/optimizer/status": _api_status,
        "/api/optimizer/preview": _api_preview,
        "/api/optimizer/apply": _api_apply,
        "/api/optimizer/undo": _api_undo,
        "/api/optimizer/undo-all": _api_undo_all,
        "/api/optimizer/applied": _api_applied,
        "/api/reapply_check": _api_reapply_check,
        "/api/reapply": _api_reapply,
        "/api/optimizer/profiles": _api_profiles,
        "/api/optimizer/profile-preview": _api_profile_preview,
        "/api/optimizer/profile-apply": _api_profile_apply,
    }
