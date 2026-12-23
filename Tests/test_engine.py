# -*- coding: utf-8 -*-
"""
Testes do motor de otimizações e dos perfis (Agente 9).

Roda com:  uv run --no-project --python 3.13 python Tests\\test_engine.py

Cobre:
- importação sem catálogos (defensiva) e rotas;
- aplicação e desfazer de uma ação SEGURA própria (chave HKCU de teste),
  conferindo restauração exata de valor e tipo;
- recusa de risco alto sem confirmação;
- desfazer tudo;
- estrutura e prévia dos 7 perfis.

O banco de histórico é redirecionado para uma pasta temporária, para não
sujar o data/carbonpulse.db real.
"""
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import winreg  # noqa: E402  (o app é Windows)

from optimization import engine, profiles  # noqa: E402

TEST_KEY = r"Software\CarbonPulse\Tests\OptimizerA9"
CHECKS = {"pass": 0, "fail": 0}


def check(condition, label):
    if condition:
        CHECKS["pass"] += 1
        print("  [OK] " + label)
    else:
        CHECKS["fail"] += 1
        print("  [FALHOU] " + label)


# --------------------------------------------------------------------------
# Utilitários da chave de teste (verificação independente do motor)
# --------------------------------------------------------------------------
def _set(name, value, vtype):
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, TEST_KEY, 0,
                           winreg.KEY_ALL_ACCESS) as key:
        winreg.SetValueEx(key, name, 0, vtype, value)


def _get(name):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, TEST_KEY, 0,
                            winreg.KEY_READ) as key:
            return winreg.QueryValueEx(key, name)
    except FileNotFoundError:
        return None


def _cleanup_key():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, TEST_KEY, 0,
                            winreg.KEY_ALL_ACCESS) as key:
            while True:
                try:
                    winreg.DeleteValue(key, winreg.EnumValue(key, 0)[0])
                except OSError:
                    break
    except FileNotFoundError:
        return
    for path in (TEST_KEY, r"Software\CarbonPulse\Tests", r"Software\CarbonPulse"):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
        except OSError:
            pass


# --------------------------------------------------------------------------
# Testes
# --------------------------------------------------------------------------
def test_catalogos_ausentes_nao_quebram():
    print("\n[catalogos defensivos]")
    actions = engine.available_actions()
    check(isinstance(actions, list), "available_actions devolve lista mesmo sem catálogos")
    listed = engine.list_actions()
    check(isinstance(listed, list), "list_actions devolve lista")
    if listed:
        required = {"id", "name", "category", "risk", "state", "state_label",
                    "can_apply", "can_undo", "compatible"}
        check(required.issubset(listed[0]), "itens listados têm os campos do contrato")
    routes = engine.routes()
    check(isinstance(routes, dict), "routes() devolve dict")
    check("/api/optimizer/apply" in routes and "/api/optimizer/preview" in routes,
          "rotas principais registradas")
    check(engine.preview("acao_que_nao_existe")["ok"] is False,
          "prévia de id inexistente falha com mensagem")


def test_aplicar_e_desfazer():
    print("\n[aplicar e desfazer ação segura]")
    _cleanup_key()
    _set("Baseline", "original", winreg.REG_SZ)
    _set("Preservado", 7, winreg.REG_DWORD)

    action = {
        "id": "teste_seguro_a9",
        "name": "Teste seguro A9",
        "category": "teste",
        "risk": "low",
        "pairs": [
            (TEST_KEY, "Baseline", "otimizado"),
            {"hive": "HKCU", "subkey": TEST_KEY, "name": "NovoValor",
             "value": 1, "type": "DWORD"},
            {"hive": "HKCU", "subkey": TEST_KEY, "name": "Tipado",
             "value": "13", "type": "DWORD"},
        ],
    }

    prev = engine.preview(action)
    check(prev["ok"] is True, "prévia ok")
    check(len(prev["changes"]) == 3, "prévia lista as três mudanças")
    check(prev["changes"][0]["current"] == "original", "prévia mostra o valor atual real")
    check(prev["changes"][0]["new"] == "otimizado", "prévia mostra o valor novo")
    check(prev["changes"][1]["exists"] is False, "prévia indica valor que ainda não existe")
    check(prev["warnings"] == [], "ação segura não gera aviso de risco")

    result = engine.apply(action)
    check(result["ok"] is True, "aplica a ação segura")
    check(result["undoable"] is True, "ação aplicada é desfazível")
    check(_get("Baseline") == ("otimizado", winreg.REG_SZ), "valor existente alterado")
    check(_get("NovoValor") == (1, winreg.REG_DWORD), "valor novo criado como DWORD")
    check(_get("Tipado") == (13, winreg.REG_DWORD),
          "tipo declarado no catálogo ('DWORD' com valor '13') é respeitado")
    applied_ids = [item["id"] for item in engine.applied_actions()]
    check("teste_seguro_a9" in applied_ids, "ação aparece na lista de aplicadas")
    duplicate = engine.apply(action)
    check(duplicate["ok"] is False, "recusa aplicar de novo sem desfazer")

    undo = engine.undo("teste_seguro_a9")
    check(undo["ok"] is True, "desfaz a ação")
    check(_get("Baseline") == ("original", winreg.REG_SZ),
          "restauração EXATA: valor e tipo originais")
    check(_get("NovoValor") is None, "remove o valor que não existia antes")
    check(_get("Tipado") is None, "remove o segundo valor que não existia antes")
    check(_get("Preservado") == (7, winreg.REG_DWORD), "não mexe em valores vizinhos")
    check(engine.undo("teste_seguro_a9")["ok"] is False, "não desfaz duas vezes")


def test_risco_alto():
    print("\n[risco alto exige confirmação]")
    _cleanup_key()
    _set("Baseline", "original", winreg.REG_SZ)
    high = {
        "id": "teste_alto_a9",
        "name": "Teste de risco alto A9",
        "risk": "high",
        "pairs": [(TEST_KEY, "Baseline", "mudou")],
    }
    blocked = engine.apply(high)
    check(blocked["ok"] is False and blocked.get("needs_confirm") is True,
          "bloqueia risco alto sem confirmação")
    check(_get("Baseline")[0] == "original", "nada muda quando bloqueado")

    done = engine.apply(high, confirm=True)
    check(done["ok"] is True, "aplica risco alto com confirmação")
    check(_get("Baseline")[0] == "mudou", "valor foi alterado")
    engine.undo("teste_alto_a9")
    check(_get("Baseline")[0] == "original", "desfaz o risco alto")


def test_desfazer_tudo():
    print("\n[desfazer tudo]")
    _cleanup_key()
    _set("A9_A", "base", winreg.REG_SZ)
    _set("A9_B", "base", winreg.REG_SZ)
    first = {"id": "a9_a", "name": "Ação A", "risk": "low",
             "pairs": [(TEST_KEY, "A9_A", "um")]}
    second = {"id": "a9_b", "name": "Ação B", "risk": "low",
              "pairs": [(TEST_KEY, "A9_B", "dois")]}
    check(engine.apply(first)["ok"] is True and engine.apply(second)["ok"] is True,
          "aplica duas ações")
    result = engine.undo_all()
    check(result["ok"] is True and len(result["results"]) == 2, "desfaz tudo")
    check(_get("A9_A")[0] == "base" and _get("A9_B")[0] == "base", "restaura ambas")
    check(engine.applied_actions() == [], "nada mais pendente de desfazer")


def test_perfis():
    print("\n[perfis]")
    profile_list = profiles.list_profiles()
    ids = [profile["id"] for profile in profile_list]
    expected = ["gaming", "ultra_leve", "economia_bateria", "equilibrado",
                "alto_desempenho", "silencioso", "personalizado"]
    for profile_id in expected:
        check(profile_id in ids, f"perfil presente: {profile_id}")
    check(len(ids) == 7, "exatamente sete perfis")

    for profile in profile_list:
        check(isinstance(profile["action_ids"], list),
              f"{profile['id']}: action_ids é lista")
        prev = profiles.preview_profile(profile["id"])
        check(prev["ok"] is True, f"{profile['id']}: prévia ok")
        check("actions" in prev and "missing" in prev and "risk_summary" in prev,
              f"{profile['id']}: prévia traz ações, faltantes e riscos")

    custom = profiles.get_profile("personalizado")
    check(custom is not None and custom["action_ids"] == [] and custom["is_custom"],
          "personalizado sem ids fixos")
    check(profiles.get_profile("nao_existe") is None, "perfil inexistente devolve None")

    fake = {"id": "fake_a9", "name": "Fake", "category": "teste", "risk": "low",
            "pairs": [(TEST_KEY, "X", 1)]}
    prev = profiles.preview_profile("personalizado", ids=["fake_a9", "sumiu"],
                                    actions=[fake])
    check(prev["count"] == 1, "prévia resolve id injetado")
    check(prev["missing"] == ["sumiu"], "prévia reporta id sem correspondência")
    check(profiles.apply_profile("nao_existe")["ok"] is False,
          "aplicar perfil inexistente falha")


def main():
    print("Carbon Pulse - testes do motor de otimizações (A9)")
    temp_dir = tempfile.mkdtemp(prefix="carbonpulse_a9_")
    db_patched = False
    try:
        try:
            from core import paths as core_paths
            original_db = core_paths.DB_FILE
            core_paths.DB_FILE = Path(temp_dir) / "test.db"
            db_patched = True
        except Exception:
            original_db = None

        try:
            test_catalogos_ausentes_nao_quebram()
            test_aplicar_e_desfazer()
            test_risco_alto()
            test_desfazer_tudo()
            test_perfis()
        finally:
            if db_patched:
                core_paths.DB_FILE = original_db
    finally:
        _cleanup_key()
        shutil.rmtree(temp_dir, ignore_errors=True)

    print(f"\n{CHECKS['pass']} verificações passaram, {CHECKS['fail']} falharam.")
    return 1 if CHECKS["fail"] else 0


if __name__ == "__main__":
    sys.exit(main())
