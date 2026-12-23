"""Testes do núcleo do Carbon Pulse.

Cobre caminhos, banco SQLite, configurações, registro do Windows e histórico
com desfazer. A chave de teste fica em ``HKCU\\Software\\CarbonPulseTests_A1``
e é sempre removida no final.

Execute na raiz do projeto:
    uv run --no-project --python 3.13 python Tests\\test_core.py
"""
from __future__ import annotations

import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.core import db, history, paths, regutil, settings_store  # noqa: E402

TEST_ROOT_FULL = r"HKCU\Software\CarbonPulseTests_A1"
TEST_KEY_FULL = TEST_ROOT_FULL + r"\Core"


def _limpar_chave_teste() -> None:
    """Remove a árvore de teste do registro, ignorando se já não existe."""
    try:
        regutil.reg_del(TEST_ROOT_FULL)
    except OSError:
        pass


def _test_paths() -> None:
    paths.ensure_dirs()
    assert paths.BASE.is_dir(), paths.BASE
    assert paths.DB_FILE.name == "carbonpulse.db"
    assert paths.DB_FILE.parent.is_dir()
    assert paths.BACKUP_DIR.is_dir()
    assert paths.EXPORT_DIR.is_dir()
    assert paths.UI_DIR.is_dir()
    print("OK paths")


def _test_db() -> None:
    db.init_db()
    tabelas = {r["name"] for r in db.query(
        "SELECT name FROM sqlite_master WHERE type = 'table'")}
    for nome in ("settings", "history", "ram_cleanups", "driver_backups"):
        assert nome in tabelas, nome
    assert db.query("PRAGMA journal_mode")[0]["journal_mode"].lower() == "wal"

    db.set_setting("teste:core:json", {"numero": 42, "texto": "olá"})
    assert db.get_setting("teste:core:json") == {"numero": 42, "texto": "olá"}
    db.set_setting("teste:core:str", "texto simples")
    assert db.get_setting("teste:core:str") == "texto simples"
    assert db.get_setting("teste:core:ausente", "padrão") == "padrão"

    ram_id = db.add_ram_cleanup(100.0, 80.0, "teste")
    linha = db.query("SELECT freed_mb FROM ram_cleanups WHERE id = ?", (ram_id,))
    assert linha and linha[0]["freed_mb"] == 20.0
    driver_id = db.add_driver_backup(r"C:\teste\driver.bak", "teste")
    linha = db.query("SELECT note FROM driver_backups WHERE id = ?", (driver_id,))
    assert linha and linha[0]["note"] == "teste"

    db.query("DELETE FROM ram_cleanups WHERE id = ?", (ram_id,))
    db.query("DELETE FROM driver_backups WHERE id = ?", (driver_id,))
    db.query("DELETE FROM settings WHERE key LIKE 'teste:core:%'")
    assert db.get_setting("teste:core:json") is None
    print("OK db")


def _test_settings_store() -> None:
    assert settings_store.get("theme") == "blood_carbon"
    assert settings_store.get("language") == "pt-BR"
    assert settings_store.get("animations") is True
    assert settings_store.get("monitor_interval") == 3
    assert settings_store.get("profile") == "equilibrado"

    settings_store.set("theme", "tema_teste")
    assert db.get_setting("theme") == "tema_teste"
    assert settings_store.get("theme") == "tema_teste"
    settings_store.reset("theme")
    assert settings_store.get("theme") == "blood_carbon"
    assert set(settings_store.all_settings()) == set(settings_store.DEFAULTS)
    print("OK settings")


def _test_registro_e_historico() -> None:
    _limpar_chave_teste()
    ids: list[int] = []
    try:
        # 1) Desfazer restaura valores, remove valores novos e recupera subchaves.
        regutil.reg_set(TEST_KEY_FULL, "Valor", "original")
        regutil.reg_set(TEST_KEY_FULL, "Numero", 7, regutil.REG_DWORD)
        regutil.reg_set(TEST_KEY_FULL + r"\Sub", "Interno", "antes")
        snap = regutil.snapshot(TEST_KEY_FULL)
        assert snap["exists"] is True
        assert snap["subkeys"]["Sub"]["values"]
        undo_dados = history.registry_undo(TEST_KEY_FULL)

        regutil.reg_set(TEST_KEY_FULL, "Valor", "alterado")
        regutil.reg_set(TEST_KEY_FULL, "Extra", "novo")
        regutil.reg_del(TEST_KEY_FULL + r"\Sub")
        regutil.reg_set(TEST_KEY_FULL + r"\Sub", "Interno", "depois")

        entrada = history.record(
            "teste:core", "alteração de valores", undo_dados,
        )
        ids.append(entrada)
        resultado = history.undo(entrada)
        assert resultado["ok"], resultado
        assert regutil.reg_get(TEST_KEY_FULL, "Valor") == "original"
        assert regutil.reg_get(TEST_KEY_FULL, "Numero") == 7
        assert regutil.reg_get(TEST_KEY_FULL, "Extra") is None
        assert regutil.reg_get(TEST_KEY_FULL + r"\Sub", "Interno") == "antes"
        assert history.get(entrada)["status"] == "desfeito"
        assert history.undo(entrada)["ok"] is False

        # 2) Chave que não existia volta a não existir.
        _limpar_chave_teste()
        snap_ausente = regutil.snapshot(TEST_KEY_FULL)
        assert snap_ausente["exists"] is False
        regutil.reg_set(TEST_KEY_FULL, "Temporario", "x")
        entrada2 = history.record(
            "teste:core", "criação de chave",
            {"kind": "registry", "snapshots": [snap_ausente]},
        )
        ids.append(entrada2)
        assert history.undo(entrada2)["ok"]
        assert regutil.snapshot(TEST_KEY_FULL)["exists"] is False

        # 3) Backup .reg via reg export.
        regutil.reg_set(TEST_KEY_FULL, "Backup", "sim")
        arquivo = Path(regutil.backup_reg(TEST_KEY_FULL, note="teste_core"))
        assert arquivo.is_file() and arquivo.suffix == ".reg"
        assert arquivo.stat().st_size > 0
        arquivo.unlink()
        print("OK registro/histórico")
    finally:
        for entry_id in ids:
            db.query("DELETE FROM history WHERE id = ?", (entry_id,))
        _limpar_chave_teste()


def main() -> None:
    _test_paths()
    _test_db()
    _test_settings_store()
    _test_registro_e_historico()
    print("PASS: núcleo do Carbon Pulse")


if __name__ == "__main__":
    main()
