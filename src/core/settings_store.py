"""Configurações do aplicativo Carbon Pulse.

Define os valores padrão (tema, idioma, animações, intervalo de monitoramento
e perfil) e um acesso simples por cima do banco. O tema padrão é o
"Blood Carbon"; o idioma padrão é PT-BR.
"""
from __future__ import annotations

from . import db

DEFAULTS = {
    "theme": "blood_carbon",
    "language": "pt-BR",
    "animations": True,
    "monitor_interval": 3,  # segundos entre leituras do monitor
    "profile": "equilibrado",
}


def get(key: str, default=None):
    """Lê uma configuração, caindo no padrão do app quando não gravada."""
    valor = db.get_setting(key, DEFAULTS.get(key, default))
    if key == "monitor_interval":
        try:
            valor = max(1, int(valor))
        except (TypeError, ValueError):
            valor = DEFAULTS["monitor_interval"]
    return valor


def set(key: str, value) -> None:  # noqa: A001 - nome curto pedido pelo contrato
    """Grava uma configuração (substitui a anterior)."""
    db.set_setting(key, value)


def all_settings() -> dict:
    """Devolve todas as configurações conhecidas, já com os padrões aplicados."""
    return {chave: get(chave) for chave in DEFAULTS}


def reset(key: str | None = None) -> None:
    """Volta uma configuração (ou todas, com ``key=None``) ao padrão."""
    if key is None:
        for chave in DEFAULTS:
            db.delete_setting(chave)
    else:
        db.delete_setting(key)
