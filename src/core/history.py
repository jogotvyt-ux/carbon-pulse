"""Histórico de alterações do Carbon Pulse com suporte a "Desfazer".

Uma entrada do histórico guarda, em ``undo_json``, o que for necessário para
voltar ao estado anterior. Para alterações no registro do Windows o formato é::

    {"kind": "registry", "snapshots": [<snapshot>, ...]}

Os snapshots vêm de :func:`src.core.regutil.snapshot` e são restaurados por
:func:`src.core.regutil.restore_snapshot`.
"""
from __future__ import annotations

import json

from . import db, regutil

STATUS_OK = "ok"
STATUS_UNDONE = "desfeito"
STATUS_ERROR = "erro"


def registry_undo(*registry_paths: str) -> dict:
    """Monta o ``undo`` com o snapshot das chaves indicadas (antes da mudança)."""
    return {
        "kind": "registry",
        "snapshots": [regutil.snapshot(caminho) for caminho in registry_paths],
    }


def record(action: str, detail: str = "", undo: dict | None = None,
           status: str = STATUS_OK) -> int:
    """Grava uma ação no histórico e devolve o id da entrada."""
    undo_json = json.dumps(undo, ensure_ascii=False) if undo is not None else None
    return db.add_history(action, detail, undo_json, status)


def get(entry_id: int) -> dict | None:
    """Busca uma entrada completa do histórico pelo id."""
    linhas = db.query("SELECT * FROM history WHERE id = ?", (entry_id,))
    return linhas[0] if linhas else None


def list_entries(limit: int = 50) -> list[dict]:
    """Lista as entradas mais recentes (sem o ``undo_json``)."""
    return db.query(
        "SELECT id, ts, action, detail, status FROM history "
        "ORDER BY id DESC LIMIT ?",
        (int(limit),),
    )


def undo(entry_id: int) -> dict:
    """Desfaz uma entrada do histórico, se ela tiver dados de desfazer.

    Devolve ``{"ok": bool, "message": str}``. Em caso de falha no registro o
    status da entrada passa a ser ``"erro"``; em caso de sucesso, ``"desfeito"``.
    """
    entrada = get(entry_id)
    if entrada is None:
        return {"ok": False, "message": "Entrada do histórico não encontrada."}
    if entrada["status"] == STATUS_UNDONE:
        return {"ok": False, "message": "Esta ação já foi desfeita."}
    if not entrada.get("undo_json"):
        return {"ok": False, "message": "Esta ação não tem desfazer disponível."}
    try:
        dados = json.loads(entrada["undo_json"])
    except json.JSONDecodeError:
        return {"ok": False, "message": "Dados de desfazer inválidos."}

    tipo = dados.get("kind")
    if tipo != "registry":
        return {"ok": False, "message": f"Tipo de desfazer desconhecido: {tipo!r}"}

    snapshots = dados.get("snapshots") or []
    if not snapshots:
        return {"ok": False, "message": "Nenhum snapshot para restaurar."}
    try:
        for snap in snapshots:
            regutil.restore_snapshot(snap)
    except OSError as erro:
        db.query(
            "UPDATE history SET status = ? WHERE id = ?",
            (STATUS_ERROR, entry_id),
        )
        return {"ok": False, "message": f"Falha ao desfazer: {erro}"}

    db.query(
        "UPDATE history SET status = ? WHERE id = ?",
        (STATUS_UNDONE, entry_id),
    )
    return {"ok": True, "message": "Ação desfeita com sucesso."}
