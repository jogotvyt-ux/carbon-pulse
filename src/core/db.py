"""Banco de dados SQLite do Carbon Pulse.

Guarda configurações (``settings``), o histórico de ações (``history``) e os
registros de limpeza de RAM (``ram_cleanups``) e de backup de drivers
(``driver_backups``). O arquivo fica em ``data/carbonpulse.db`` e usa WAL.

As conexões são curtas (abre, usa, fecha): isso evita estado compartilhado
entre as linhas de execução do servidor HTTP local.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime

from . import paths

_SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS history (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    ts        TEXT NOT NULL,
    action    TEXT NOT NULL,
    detail    TEXT,
    undo_json TEXT,
    status    TEXT NOT NULL DEFAULT 'ok'
);
CREATE TABLE IF NOT EXISTS ram_cleanups (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    ts        TEXT NOT NULL,
    before_mb REAL,
    after_mb  REAL,
    freed_mb  REAL,
    mode      TEXT
);
CREATE TABLE IF NOT EXISTS driver_backups (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    ts   TEXT NOT NULL,
    path TEXT NOT NULL,
    note TEXT
);
"""

_pronto = False


def _now() -> str:
    """Data e hora locais em formato ISO (precisão de segundos)."""
    return datetime.now().isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    """Abre uma conexão nova com o banco em modo WAL e garante as pastas."""
    paths.ensure_dirs()
    conn = sqlite3.connect(paths.DB_FILE, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def init_db() -> None:
    """Cria as tabelas do banco, se ainda não existirem."""
    global _pronto
    with closing(connect()) as conn:
        conn.executescript(_SCHEMA)
        conn.commit()
    _pronto = True


def _ensure_ready() -> None:
    """Inicializa o esquema uma única vez por processo, sob demanda."""
    if not _pronto:
        init_db()


def query(sql: str, params: tuple | list = ()) -> list[dict] | int:
    """Executa SQL genérico.

    Em comandos de leitura (``SELECT``/``PRAGMA``) devolve uma lista de
    dicionários; nos demais, grava a transação e devolve o número de linhas
    afetadas.
    """
    _ensure_ready()
    with closing(connect()) as conn:
        cur = conn.execute(sql, tuple(params))
        if cur.description is not None:
            return [dict(linha) for linha in cur.fetchall()]
        conn.commit()
        return cur.rowcount


def get_setting(key: str, default=None):
    """Lê uma configuração gravada (valores são guardados em JSON)."""
    linhas = query("SELECT value FROM settings WHERE key = ?", (key,))
    if not linhas:
        return default
    valor = linhas[0]["value"]
    if valor is None:
        return default
    try:
        return json.loads(valor)
    except json.JSONDecodeError:
        return valor


def set_setting(key: str, value) -> None:
    """Grava (ou substitui) uma configuração; o valor é serializado em JSON."""
    query(
        "INSERT INTO settings (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, json.dumps(value, ensure_ascii=False)),
    )


def delete_setting(key: str) -> None:
    """Remove uma configuração do banco."""
    query("DELETE FROM settings WHERE key = ?", (key,))


def add_history(action: str, detail: str = "", undo_json: str | None = None,
                status: str = "ok") -> int:
    """Registra uma ação no histórico e devolve o id da linha criada."""
    _ensure_ready()
    with closing(connect()) as conn:
        cur = conn.execute(
            "INSERT INTO history (ts, action, detail, undo_json, status) "
            "VALUES (?, ?, ?, ?, ?)",
            (_now(), action, detail, undo_json, status),
        )
        conn.commit()
        return int(cur.lastrowid)


def add_ram_cleanup(before_mb: float, after_mb: float, mode: str = "") -> int:
    """Registra uma limpeza de RAM e devolve o id da linha criada."""
    _ensure_ready()
    liberado = round(float(before_mb) - float(after_mb), 2)
    with closing(connect()) as conn:
        cur = conn.execute(
            "INSERT INTO ram_cleanups (ts, before_mb, after_mb, freed_mb, mode) "
            "VALUES (?, ?, ?, ?, ?)",
            (_now(), before_mb, after_mb, liberado, mode),
        )
        conn.commit()
        return int(cur.lastrowid)


def add_driver_backup(path: str, note: str = "") -> int:
    """Registra um backup de driver e devolve o id da linha criada."""
    _ensure_ready()
    with closing(connect()) as conn:
        cur = conn.execute(
            "INSERT INTO driver_backups (ts, path, note) VALUES (?, ?, ?)",
            (_now(), path, note),
        )
        conn.commit()
        return int(cur.lastrowid)
