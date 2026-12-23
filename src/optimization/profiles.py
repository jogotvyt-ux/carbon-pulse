# -*- coding: utf-8 -*-
"""
Carbon Pulse - perfis de otimização (Agente 9).

Cada perfil é uma lista de ids de ações dos catálogos + uma prévia que mostra
o que será aplicado, o estado atual de cada item, riscos e o que exige admin.

Como os catálogos são escritos em paralelo por outros módulos, um item da
lista pode ser um id exato (`"game_mode"`) ou um padrão glob de id
(`"gaming_*"`). A resolução prefere ids exatos e ignora duplicados; a prévia
informa exatamente o que casou e o que ficou de fora (`missing`).

"Personalizado" não tem ids fixos: a interface envia a seleção do usuário em
`ids` para `preview_profile`/`apply_profile`.
"""
from __future__ import annotations

from fnmatch import fnmatch

try:
    from . import engine
except Exception:  # pragma: no cover - importação direta
    try:
        from optimization import engine
    except Exception:
        try:
            import engine  # type: ignore
        except Exception:
            engine = None

PROFILES = [
    {
        "id": "gaming",
        "name": "Gaming",
        "description": "Resposta mais rápida e FPS estável: modo de jogo, Game DVR "
                       "desligado, HAGS, mouse sem aceleração e energia dedicada.",
        "action_ids": [
            "reg_game_mode_on", "reg_game_dvr_off", "reg_game_dvr_policy_off",
            "reg_hags_on", "reg_mouse_acceleration_off",
            "reg_fullscreen_optimizations_off", "cpu_games_profile",
            "cpu_game_mode", "cpu_high_performance_plan",
            "*game*",
        ],
    },
    {
        "id": "ultra_leve",
        "name": "Ultra Leve",
        "description": "Corta animações, efeitos visuais e tarefas de fundo para "
                       "deixar o Windows o mais leve possível.",
        "action_ids": [
            "app_startup_delay", "app_background_apps", "app_consumer_features",
            "app_widgets", "app_copilot", "app_start_tracking",
            "reg_visual_effects_performance", "reg_transparency_off",
            "win_visual_effects", "cpu_priority_separation",
            "cpu_system_responsiveness", "*visual*",
        ],
    },
    {
        "id": "economia_bateria",
        "name": "Economia de Bateria",
        "description": "Reduz consumo: plano econômico, apps em segundo plano "
                       "pausados e menos tráfego em idle.",
        "action_ids": [
            "ps_power_plan_saver", "app_background_apps", "app_consumer_features",
            "net_delivery_optimization", "reg_advertising_id_off",
            "win_activity_history", "reg_feedback_notifications_off",
            "*battery*",
        ],
    },
    {
        "id": "equilibrado",
        "name": "Equilibrado",
        "description": "Ajustes leves e reversíveis que mantêm o PC responsivo "
                       "sem abrir mão de estabilidade.",
        "action_ids": [
            "app_startup_delay", "cpu_priority_separation",
            "cpu_system_responsiveness", "reg_menu_show_delay",
            "disk_storage_sense", "net_throttling_index",
        ],
    },
    {
        "id": "alto_desempenho",
        "name": "Alto Desempenho",
        "description": "Plano de energia de alto desempenho, boost de CPU e "
                       "agendamento de GPU priorizado.",
        "action_ids": [
            "ps_power_plan_high", "cpu_high_performance_plan", "cpu_games_profile",
            "cpu_boost_mode", "cpu_min_state", "reg_power_throttling_off",
            "reg_hags_on", "cpu_priority_separation",
            "cpu_system_responsiveness", "*performance*",
        ],
    },
    {
        "id": "silencioso",
        "name": "Silencioso",
        "description": "Menos ruído de ventoinha e interrupções: energia contida, "
                       "telemetria e tarefas de fundo reduzidas.",
        "action_ids": [
            "ps_power_plan_saver", "app_background_apps", "disk_defrag_task",
            "win_telemetry_policy", "win_diagtrack_svc",
            "reg_feedback_notifications_off", "reg_content_suggestions_off",
            "app_widgets", "app_edge_startup_boost", "app_edge_background",
        ],
    },
    {
        "id": "personalizado",
        "name": "Personalizado",
        "description": "Você escolhe: marque as otimizações e veja a prévia antes de aplicar.",
        "action_ids": [],
    },
]

_PROFILE_INDEX = {profile["id"]: profile for profile in PROFILES}


# --------------------------------------------------------------------------
# Utilidades
# --------------------------------------------------------------------------
def _public(profile: dict) -> dict:
    return {
        "id": profile["id"],
        "name": profile["name"],
        "description": profile["description"],
        "action_ids": list(profile["action_ids"]),
        "is_custom": profile["id"] == "personalizado" and not profile["action_ids"],
    }


def _normalize_list(raw, limit: int = 200) -> list[str]:
    if not isinstance(raw, (list, tuple)):
        return []
    out, seen = [], set()
    for item in raw:
        if not isinstance(item, str):
            continue
        text = item.strip()[:200]
        if text and text not in seen:
            seen.add(text)
            out.append(text)
        if len(out) >= limit:
            break
    return out


def _normalize_action(raw):
    if engine is not None:
        return engine.normalize_action(raw, source="teste")
    if isinstance(raw, dict) and raw.get("id"):
        return raw
    return None


def _action_index(actions=None) -> dict[str, dict]:
    if actions is None:
        actions = engine.available_actions() if engine is not None else []
    index = {}
    for raw in actions or []:
        action = _normalize_action(raw)
        if action and action.get("id"):
            index.setdefault(action["id"], action)
    return index


def _status(action: dict) -> dict:
    if engine is not None:
        return engine.status_for(action)
    return {"state": "unknown", "label": "Indisponível", "detail": "Motor indisponível."}


def _resolve(selectors: list[str], index: dict[str, dict]):
    """Resolve ids exatos e padrões glob: (ids resolvidos, seletores sem match)."""
    resolved: list[str] = []
    seen = set()
    missing: list[str] = []
    available = sorted(index)
    for selector in selectors:
        matches = [selector] if selector in index else []
        if not matches and any(ch in selector for ch in "*?["):
            matches = [action_id for action_id in available if fnmatch(action_id, selector)]
        if not matches:
            missing.append(selector)
            continue
        for action_id in matches:
            if action_id not in seen:
                seen.add(action_id)
                resolved.append(action_id)
    return resolved, missing


# --------------------------------------------------------------------------
# API pública
# --------------------------------------------------------------------------
def list_profiles() -> list[dict]:
    """Todos os perfis (id, nome, descrição e lista de ids)."""
    return [_public(profile) for profile in PROFILES]


def get_profile(profile_id: str) -> dict | None:
    """Um perfil pelo id (ou None)."""
    profile = _PROFILE_INDEX.get(str(profile_id))
    return _public(profile) if profile else None


def profile_action_ids(profile_id: str, actions=None) -> list[str]:
    """Ids resolvidos de um perfil (glob expandido; personalizado fica vazio)."""
    profile = _PROFILE_INDEX.get(str(profile_id))
    if not profile:
        return []
    resolved, _missing = _resolve(profile["action_ids"], _action_index(actions))
    return resolved


def preview_profile(profile_id: str, ids=None, actions=None) -> dict:
    """Prévia de um perfil: ações resolvidas, estado real, riscos e faltantes.

    `ids` substitui a lista do perfil (usado pelo Personalizado).
    `actions` permite injetar ações em testes sem tocar no catálogo.
    """
    profile = _PROFILE_INDEX.get(str(profile_id))
    if profile is None:
        return {"ok": False, "message": "Perfil não encontrado."}
    selectors = _normalize_list(ids) if ids is not None else list(profile["action_ids"])
    index = _action_index(actions)
    resolved, missing = _resolve(selectors, index)

    items = []
    risks = {"low": 0, "medium": 0, "high": 0}
    admin_required = False
    for action_id in resolved:
        action = index[action_id]
        status = _status(action)
        risk = action.get("risk", "medium")
        risks[risk] = risks.get(risk, 0) + 1
        if action.get("admin"):
            admin_required = True
        items.append({
            "id": action_id,
            "name": action.get("name", action_id),
            "category": action.get("category", "geral"),
            "description": action.get("description", ""),
            "benefit": action.get("benefit", ""),
            "risk": risk,
            "admin": bool(action.get("admin")),
            "state": status["state"],
            "state_label": status["label"],
            "state_detail": status.get("detail", ""),
            "undoable": bool(action.get("pairs")) or action.get("undo_script") is not None,
        })

    return {
        "ok": True,
        "id": profile["id"],
        "name": profile["name"],
        "description": profile["description"],
        "selectors": selectors,
        "resolved_ids": resolved,
        "actions": items,
        "missing": missing,
        "count": len(items),
        "risk_summary": risks,
        "admin_required": admin_required,
        "can_apply": bool(items),
    }


def apply_profile(profile_id: str, confirm: bool = False, ids=None) -> dict:
    """Aplica todas as ações resolvidas de um perfil, uma a uma, com histórico."""
    if engine is None:
        return {"ok": False, "message": "Motor de otimizações indisponível."}
    preview = preview_profile(profile_id, ids=ids)
    if not preview.get("ok"):
        return preview
    if not preview["actions"]:
        return {"ok": False, "message": "Nenhuma ação disponível para este perfil."}

    results = []
    for item in preview["actions"]:
        result = engine.apply(item["id"], confirm=confirm)
        results.append({
            "id": item["id"],
            "name": item["name"],
            "ok": bool(result.get("ok")),
            "message": result.get("message", ""),
            "needs_confirm": bool(result.get("needs_confirm")),
            "needs_admin": bool(result.get("needs_admin")),
        })
    applied = sum(1 for item in results if item["ok"])
    failed = [item for item in results if not item["ok"]]
    needs_confirm = any(item["needs_confirm"] for item in failed)
    needs_admin = any(item["needs_admin"] for item in failed)
    return {
        "ok": not failed,
        "message": f"{applied}/{len(results)} ações aplicadas"
                   + (f" ({len(failed)} falharam)" if failed else "."),
        "profile": profile_id,
        "applied": applied,
        "failed": len(failed),
        "needs_confirm": needs_confirm,
        "needs_admin": needs_admin,
        "results": results,
    }
