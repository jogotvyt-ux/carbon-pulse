"""Valida o schema do catálogo de otimizações B (catalog_b.ACTIONS).

Rode na raiz do projeto:
    uv run --no-project --python 3.13 python Tests\\test_catalog_b.py
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "optimization"))

import catalog_b  # noqa: E402

CATEGORIES = {
    "Energia e bateria",
    "GPU e jogos",
    "Privacidade e manutenção",
    "Drivers e dispositivos",
    "Diagnóstico e recuperação",
    "Ajustes avançados e manutenção",
}
HIVES = {"HKCU", "HKLM", "HKCR", "HKU", "HKCC"}
REG_TYPES = {"DWORD", "SZ", "EXPAND_SZ", "QWORD", "BINARY"}
RISKS = {"low", "med", "high"}
KINDS = {"reg", "ps", "info"}
TEXT_FIELDS = ("id", "cat", "title", "desc", "tech", "benefit", "compat", "undoHow")
ALLOWED_KEYS = {
    "id", "cat", "title", "desc", "tech", "benefit", "risk", "admin", "compat",
    "undoable", "undoHow", "kind", "pairs", "script", "undo_script", "status_check",
}
ID_RE = re.compile(r"^(reg|ps|info)_[a-z0-9_]+$")

# O contrato proíbe desativar Defender/Firewall/Windows Update e atualizar
# BIOS/drivers automaticamente.
FORBIDDEN_SCRIPT_MARKERS = (
    "set-mppreference",
    "mpcmdrun",
    "netsh advfirewall",
    "wuauclt",
    "disablewindowsupdate",
    "bcdedit",
    "winflash",
)
FORBIDDEN_REG_MARKERS = (
    "windows defender",
    "windowsfirewall",
    "mpssvc",
    "microsoft\\windows\\windowsupdate",
)
# Nenhum script pode apagar pastas pessoais.
PERSONAL_DIRS_RE = re.compile(
    r"remove-item[^\n;]*(documents|desktop|downloads|pictures|videos|music)",
    re.IGNORECASE,
)

errors = []


def fail(item_id, message):
    errors.append(f"{item_id}: {message}")


def check_pair(item_id, pair, label):
    if not isinstance(pair, dict):
        fail(item_id, f"{label} não é um dicionário")
        return
    for key in ("hive", "subkey", "name", "value", "type"):
        if key not in pair:
            fail(item_id, f"{label} sem o campo {key}")
            return
    if pair["hive"] not in HIVES:
        fail(item_id, f"{label} com hive inválida: {pair['hive']!r}")
    if not isinstance(pair["subkey"], str) or not pair["subkey"].strip():
        fail(item_id, f"{label} com subkey vazia")
    if not isinstance(pair["name"], str) or not pair["name"]:
        fail(item_id, f"{label} com name inválido")
    if pair["type"] not in REG_TYPES:
        fail(item_id, f"{label} com tipo inválido: {pair['type']!r}")
    if pair["type"] == "DWORD" and not isinstance(pair["value"], int):
        fail(item_id, f"{label} DWORD exige valor inteiro")
    if pair["type"] in ("SZ", "EXPAND_SZ") and not isinstance(pair["value"], str):
        fail(item_id, f"{label} texto exige valor string")


def check_status_check(item_id, status):
    if not isinstance(status, dict):
        fail(item_id, "status_check não é um dicionário")
        return
    for key in ("hive", "subkey", "name", "expect"):
        if key not in status:
            fail(item_id, f"status_check sem o campo {key}")
            return
    if status["hive"] not in HIVES:
        fail(item_id, f"status_check com hive inválida: {status['hive']!r}")


def validate_item(item, seen_ids):
    if not isinstance(item, dict):
        errors.append("ACTIONS contém um item que não é dicionário")
        return None
    item_id = item.get("id") if isinstance(item.get("id"), str) else "<sem id>"

    for key in item.keys():
        if key not in ALLOWED_KEYS:
            fail(item_id, f"campo desconhecido: {key}")

    for field in TEXT_FIELDS:
        value = item.get(field)
        if not isinstance(value, str) or not value.strip():
            fail(item_id, f"campo obrigatório ausente/vazio: {field}")

    if not ID_RE.match(item_id):
        fail(item_id, "id fora do padrão (reg_|ps_|info_ + minúsculas)")
    if item_id in seen_ids:
        fail(item_id, "id duplicado")
    seen_ids.add(item_id)

    if item.get("cat") not in CATEGORIES:
        fail(item_id, f"categoria inválida: {item.get('cat')!r}")
    if item.get("risk") not in RISKS:
        fail(item_id, f"risk inválido: {item.get('risk')!r}")
    if item.get("kind") not in KINDS:
        fail(item_id, f"kind inválido: {item.get('kind')!r}")
        return None
    if not isinstance(item.get("admin"), bool):
        fail(item_id, "admin deve ser booleano")
    if not isinstance(item.get("undoable"), bool):
        fail(item_id, "undoable deve ser booleano")

    kind = item.get("kind")
    if kind == "reg":
        pairs = item.get("pairs")
        if not isinstance(pairs, list) or not pairs:
            fail(item_id, "kind reg exige pairs não vazio")
        else:
            for index, pair in enumerate(pairs):
                check_pair(item_id, pair, f"pairs[{index}]")
                if isinstance(pair, dict) and isinstance(pair.get("subkey"), str):
                    lowered = pair["subkey"].lower()
                    for marker in FORBIDDEN_REG_MARKERS:
                        if marker in lowered:
                            fail(item_id, f"pairs[{index}] aponta para área proibida: {marker}")
        if "script" in item:
            fail(item_id, "kind reg não deve ter script")
        if "status_check" in item:
            check_status_check(item_id, item["status_check"])

    elif kind == "ps":
        script = item.get("script")
        if not isinstance(script, str) or not script.strip():
            fail(item_id, "kind ps exige script não vazio")
        else:
            lowered = script.lower()
            for marker in FORBIDDEN_SCRIPT_MARKERS:
                if marker in lowered:
                    fail(item_id, f"script contém chamada proibida: {marker}")
            if PERSONAL_DIRS_RE.search(script):
                fail(item_id, "script parece apagar pasta pessoal")
        if item.get("undoable") and not item.get("undo_script"):
            fail(item_id, "undoable=true exige undo_script")
        if "undo_script" in item:
            undo = item["undo_script"]
            if not isinstance(undo, str) or not undo.strip():
                fail(item_id, "undo_script vazio")
            elif PERSONAL_DIRS_RE.search(undo):
                fail(item_id, "undo_script parece apagar pasta pessoal")
        if "pairs" in item:
            fail(item_id, "kind ps não deve ter pairs")

    else:  # info
        if item.get("undoable") is not False:
            fail(item_id, "kind info deve ter undoable=false")
        if "pairs" in item or "script" in item:
            fail(item_id, "kind info não deve ter pairs/script")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    if not catalog_b.__doc__ or not catalog_b.__doc__.strip():
        errors.append("catalog_b: módulo sem docstring PT-BR")

    actions = getattr(catalog_b, "ACTIONS", None)
    if not isinstance(actions, list):
        print("FALHA: catalog_b.ACTIONS não é uma lista")
        sys.exit(1)

    counts = {category: 0 for category in CATEGORIES}
    seen_ids = set()
    for item in actions:
        validate_item(item, seen_ids)
        if isinstance(item, dict) and item.get("cat") in counts:
            counts[item["cat"]] += 1

    if len(actions) < 60:
        errors.append(f"ACTIONS tem {len(actions)} itens; o mínimo é 60")
    for category, count in counts.items():
        if count < 9:
            errors.append(f"categoria com poucos itens: {category} ({count})")

    print("Ações por categoria:")
    for category in sorted(counts):
        print(f"  {category}: {counts[category]}")
    print(f"Total: {len(actions)}")

    if errors:
        print("\nFALHAS:")
        for error in errors:
            print(f"  - {error}")
        sys.exit(1)
    print("OK: catálogo B válido.")


if __name__ == "__main__":
    main()
