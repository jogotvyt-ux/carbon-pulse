"""Testes do Agente 6: inicialização e processos (Carbon Pulse).

Cobre:
- criar um valor HKCU Run temporário, desativar, conferir o backup JSON,
  reativar e remover tudo no finally;
- listar processos reais com ordenação/filtro;
- garantir que winlogon/csrss são protegidos contra encerramento e
  alteração de prioridade;
- confirmação obrigatória antes de encerrar e allowlist de prioridade
  (num processo filho descartável).

Rodar na raiz do projeto:
    uv run --no-project --python 3.13 python Tests\\test_startup_processes.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
import winreg
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.processes import process_manager as pm  # noqa: E402
from src.startup import startup_manager as sm  # noqa: E402

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
TEST_NAME = "CarbonPulseA6SelfTest"
TEST_COMMAND = r'"C:\Windows\System32\notepad.exe"'


def _test_registry_value() -> str | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return winreg.QueryValueEx(key, TEST_NAME)[0]
    except FileNotFoundError:
        return None


def _cleanup_test_artifacts() -> None:
    """Remove o valor de teste e backups que ele tenha deixado."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, TEST_NAME)
    except FileNotFoundError:
        pass
    for path in sm.backup_root().glob("startup_*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if data.get("item_name") == TEST_NAME:
            try:
                path.unlink()
            except OSError:
                pass


@unittest.skipUnless(sys.platform == "win32", "Exclusivo do Windows")
class StartupManagerTest(unittest.TestCase):
    def test_disable_backup_enable(self) -> None:
        _cleanup_test_artifacts()
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, TEST_NAME, 0, winreg.REG_SZ, TEST_COMMAND)
        backup_id = None
        try:
            listing = sm.list_startup_items()
            self.assertTrue(listing["ok"], listing)
            matches = [
                item
                for item in listing["items"]
                if item.get("name") == TEST_NAME and item.get("kind") == "registry"
            ]
            self.assertEqual(1, len(matches), "valor de teste não apareceu exatamente uma vez")
            item = matches[0]
            self.assertTrue(item["enabled"])

            result = sm.disable_startup_item(item["id"])
            self.assertTrue(result["ok"], result)
            self.assertFalse(result.get("admin"))
            backup_id = result["backup"]["id"]
            self.assertIsNone(_test_registry_value(), "valor continuou no registro após desativar")

            backup_path = Path(result["backup"]["path"])
            self.assertTrue(backup_path.is_file(), "arquivo de backup JSON não foi criado")
            saved = json.loads(backup_path.read_text(encoding="utf-8"))
            self.assertEqual(TEST_NAME, saved["registry"]["value_name"])
            self.assertEqual(TEST_COMMAND, saved["registry"]["value_data"])
            self.assertEqual("disabled", saved["status"])

            disabled = [
                entry
                for entry in sm.list_startup_items()["items"]
                if entry.get("backup_id") == backup_id
            ]
            self.assertEqual(1, len(disabled), "item desativado não apareceu na listagem")
            self.assertFalse(disabled[0]["enabled"])

            restored = sm.enable_startup_item(backup_id)
            self.assertTrue(restored["ok"], restored)
            self.assertEqual(TEST_COMMAND, _test_registry_value())
            saved = json.loads(backup_path.read_text(encoding="utf-8"))
            self.assertEqual("restored", saved["status"])
            self.assertTrue(saved["restored_at"])

            again = sm.enable_startup_item(backup_id)
            self.assertFalse(again["ok"], "reativar duas vezes deveria falhar")
        finally:
            _cleanup_test_artifacts()


@unittest.skipUnless(sys.platform == "win32", "Exclusivo do Windows")
class ProcessManagerTest(unittest.TestCase):
    def test_list_sort_and_filter(self) -> None:
        data = pm.list_processes(sort="ram", order="desc")
        self.assertTrue(data["ok"], data)
        self.assertGreaterEqual(len(data["items"]), 5)
        rams = [item["ram_mb"] for item in data["items"] if item["ram_mb"] is not None]
        self.assertEqual(rams, sorted(rams, reverse=True))
        for item in data["items"][:5]:
            for field in ("pid", "name", "ram_mb", "path", "publisher", "state", "priority"):
                self.assertIn(field, item)

        filtered = pm.list_processes(sort="pid", order="asc", filter_text="python")
        self.assertTrue(filtered["ok"], filtered)
        self.assertGreaterEqual(len(filtered["items"]), 1)
        pids = [item["pid"] for item in filtered["items"]]
        self.assertEqual(pids, sorted(pids))
        for item in filtered["items"]:
            haystack = " ".join(
                str(item.get(field) or "") for field in ("name", "path", "publisher", "pid")
            ).casefold()
            self.assertIn("python", haystack)

        invalid = pm.list_processes(sort="hack")
        self.assertFalse(invalid["ok"])

    def test_critical_processes_are_protected(self) -> None:
        for name in ("winlogon", "csrss"):
            pids = pm.find_pids_by_name(name)
            self.assertTrue(pids, f"{name} não encontrado em execução")
            for pid in pids:
                result = pm.kill_process(pid, confirm=True)
                self.assertFalse(result["ok"], f"{name} deveria ser protegido")
                self.assertTrue(result.get("protected"), result)
                self.assertIn("protegido", result["message"].casefold())
                priority = pm.set_priority(pid, "high")
                self.assertFalse(priority["ok"], f"prioridade de {name} deveria ser protegida")
                self.assertTrue(priority.get("protected"), priority)
                self.assertIn(pid, pm.find_pids_by_name(name), f"{name} não deveria ter sido encerrado")

    def test_confirmation_and_priority_allowlist(self) -> None:
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        try:
            changed = pm.set_priority(child.pid, "below_normal")
            self.assertTrue(changed["ok"], changed)
            self.assertEqual("below_normal", changed["current_key"])
            self.assertIn(
                changed["previous_key"],
                {None, "idle", "below_normal", "normal", "above_normal", "high"},
            )

            restored = pm.set_priority(child.pid, changed["previous_key"] or "normal")
            self.assertTrue(restored["ok"], restored)

            not_allowed = pm.set_priority(child.pid, "realtime")
            self.assertFalse(not_allowed["ok"])
            self.assertIn("below_normal", not_allowed["allowlist"])

            not_confirmed = pm.kill_process(child.pid, confirm=False)
            self.assertFalse(not_confirmed["ok"])
            self.assertTrue(not_confirmed.get("needs_confirmation"), not_confirmed)
            self.assertIsNone(child.poll(), "processo não podia ter sido encerrado sem confirmação")

            confirmed = pm.kill_process(child.pid, confirm=True)
            self.assertTrue(confirmed["ok"], confirmed)
            child.wait(timeout=10)
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=10)

    def test_self_is_protected_against_kill(self) -> None:
        result = pm.kill_process(os.getpid(), confirm=True)
        self.assertFalse(result["ok"])
        self.assertTrue(result.get("protected"), result)


if __name__ == "__main__":
    unittest.main(verbosity=2)
