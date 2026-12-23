"""Caminhos padrão do projeto Carbon Pulse.

Centraliza as pastas usadas pelo aplicativo para que os outros módulos não
precisem montar caminhos relativos por conta própria. Nenhuma pasta é criada
na importação: chame :func:`ensure_dirs` quando for gravar algo.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Raiz do projeto (pasta que contém ``src``, ``data`` e ``ui``).
# No executavel compilado (PyInstaller) a raiz e a pasta do .exe, e a ui
# empacotada vive em _MEIPASS (pasta temporaria de extracao).
if getattr(sys, "frozen", False):
    BASE = Path(sys.executable).resolve().parent
    UI_DIR = Path(getattr(sys, "_MEIPASS", BASE)) / "ui"
else:
    BASE = Path(__file__).resolve().parents[2]
    UI_DIR = BASE / "ui"

DATA_DIR = BASE / "data"
DB_FILE = DATA_DIR / "carbonpulse.db"
BACKUP_DIR = DATA_DIR / "backups"
EXPORT_DIR = DATA_DIR / "exports"


def ensure_dirs() -> None:
    """Cria as pastas de dados (``data``, ``backups`` e ``exports``) se faltarem."""
    for pasta in (DATA_DIR, BACKUP_DIR, EXPORT_DIR):
        pasta.mkdir(parents=True, exist_ok=True)
