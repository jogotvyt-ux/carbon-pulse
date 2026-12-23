"""Testes do módulo src/core/first_run.py (Agente 14).

Cobre:
- primeira execução com "banco" SQLite temporário (contrato get_setting/set_setting);
- gravação das 3 respostas e confirmação de que o assistente não pergunta de novo;
- rejeição de respostas ausentes/inválidas;
- "refazer configuração" (reset) mantendo as respostas antigas como padrão;
- fallback JSON quando src/core/db.py não existe ou falha;
- ativação automática do modo SUPER LOW-END em hardware fraco simulado
  (≤ 4 GB de RAM ou ≤ 2 threads) e ativação manual.

Executar na raiz do projeto:
    uv run --no-project --python 3.13 python Tests\\test_first_run.py
"""

import json
import sqlite3
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.core import first_run  # noqa: E402

CHECKS = []


def check(name, condition, detail=""):
    passed = bool(condition)
    CHECKS.append((name, passed, detail))
    mark = "PASS" if passed else "FAIL"
    suffix = f" -- {detail}" if detail and not passed else ""
    print(f"[{mark}] {name}{suffix}")
    return passed


class FakeDB:
    """Simula o contrato de src/core/db.py usando um SQLite temporário real."""

    def __init__(self, path):
        self.path = Path(path)
        con = self._connect()
        try:
            con.execute(
                "CREATE TABLE IF NOT EXISTS settings ("
                " key TEXT PRIMARY KEY, value TEXT NOT NULL)"
            )
            con.commit()
        finally:
            con.close()

    def _connect(self):
        return sqlite3.connect(self.path)

    def get_setting(self, key, default=None):
        con = self._connect()
        try:
            row = con.execute(
                "SELECT value FROM settings WHERE key = ?", (key,)
            ).fetchone()
        finally:
            con.close()
        return default if row is None else json.loads(row[0])

    def set_setting(self, key, value):
        con = self._connect()
        try:
            con.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?)"
                " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, json.dumps(value)),
            )
            con.commit()
        finally:
            con.close()


class BrokenDB:
    """Banco que sempre falha, para provar o fallback JSON do try/except."""

    def get_setting(self, key, default=None):
        raise RuntimeError("banco indisponível")

    def set_setting(self, key, value):
        raise RuntimeError("banco indisponível")


@contextmanager
def isolated(db):
    """Isola o módulo: banco injetado + diretório data/ temporário.

    ``db`` pode ser um objeto pronto, uma fábrica que recebe o diretório
    temporário ou ``None`` (simula a ausência de src/core/db.py).
    """
    temp = tempfile.TemporaryDirectory()
    base = Path(temp.name)
    data_dir = base / "data"
    instance = db(base) if callable(db) else db
    old_db, old_data = first_run._db, first_run.DATA_DIR
    first_run._db = lambda: instance
    first_run.DATA_DIR = data_dir
    try:
        yield SimpleNamespace(db=instance, data_dir=data_dir, base=base)
    finally:
        first_run._db = old_db
        first_run.DATA_DIR = old_data
        temp.cleanup()


def test_first_run_with_sqlite():
    print("\n== Primeira execução com SQLite temporário ==")
    with isolated(lambda base: FakeDB(base / "carbonpulse.db")) as env:
        check("assistente aparece na primeira execução", first_run.is_first_run())

        welcome = first_run.status()
        check("boas-vindas tem o título exigido", welcome["title"] == "BEM-VINDO AO CARBON PULSE", welcome.get("title"))
        check("boas-vindas tem o subtítulo exigido", welcome["subtitle"] == "Seu Windows merece mais desempenho.")
        questions = welcome.get("questions", [])
        check("faz exatamente 3 perguntas", len(questions) == 3, str(len(questions)))
        check(
            "ordem das perguntas",
            [q["id"] for q in questions] == ["main_use", "profile", "animations"],
            str([q["id"] for q in questions]),
        )
        if len(questions) == 3:
            check(
                "opções de utilização principal",
                [o["id"] for o in questions[0]["options"]]
                == ["jogos", "estudos", "trabalho", "uso_geral", "maximo_desempenho"],
            )
            check(
                "opções de perfil",
                [o["id"] for o in questions[1]["options"]]
                == ["equilibrado", "alto_desempenho", "economia", "personalizado"],
            )
            check(
                "opções de animações",
                [o["id"] for o in questions[2]["options"]]
                == ["completas", "equilibradas", "leves", "desativadas"],
            )

        partial = first_run.complete({"main_use": "jogos"})
        check("respostas incompletas são recusadas", partial["ok"] is False)
        check("campos ausentes são apontados", set(partial.get("missing", [])) == {"profile", "animations"})
        check("nada é salvo como concluído após recusa", first_run.is_first_run())

        invalid = first_run.complete(
            {"main_use": "voar", "profile": "economia", "animations": "leves"}
        )
        check("opção inválida é recusada", invalid["ok"] is False)
        check("pergunta inválida é apontada", "main_use" in invalid.get("invalid", {}))
        check("continua na primeira execução", first_run.is_first_run())

        done = first_run.complete(
            {"main_use": "Jogos", "profile": "Alto desempenho", "animations": "Leves"}
        )
        check("3 respostas válidas são aceitas (rótulos também)", done["ok"] is True, done.get("message", ""))
        check(
            "rótulos são normalizados para ids",
            done.get("answers")
            == {"main_use": "jogos", "profile": "alto_desempenho", "animations": "leves"},
            str(done.get("answers")),
        )
        check("resposta salva no SQLite (main_use)", env.db.get_setting("first_run_main_use") == "jogos")
        check("resposta salva no SQLite (profile)", env.db.get_setting("first_run_profile") == "alto_desempenho")
        check("resposta salva no SQLite (animations)", env.db.get_setting("first_run_animations") == "leves")
        check("marcador de concluído salvo", env.db.get_setting("first_run_done") is True)
        check("data de conclusão registrada", bool(env.db.get_setting("first_run_completed_at")))
        check("NÃO pergunta de novo", not first_run.is_first_run())
        check("status confirma concluído", first_run.status()["first_run"] is False)
        check("status concluído não traz perguntas", "questions" not in first_run.status())
        check(
            "fallback JSON não é criado quando o SQLite funciona",
            not (env.data_dir / "first_run.json").exists(),
        )

        again = first_run.complete({"main_use": "jogos", "profile": "economia", "animations": "leves"})
        check("concluir de novo é recusado sem sobrescrever", again["ok"] is False)
        check("respostas antigas permanecem", env.db.get_setting("first_run_profile") == "alto_desempenho")

        reopened = first_run.reset()
        check("refazer configuração reabre o assistente", reopened["ok"] is True and first_run.is_first_run())
        check("respostas antigas viram padrão", reopened["defaults"].get("main_use") == "jogos")
        check("perguntas voltam ao reabrir", len(reopened["questions"]) == 3)

        final = first_run.complete(
            {"main_use": "estudos", "profile": "economia", "animations": "desativadas"}
        )
        check("reconfiguração completa é aceita", final["ok"] is True)
        check("nova resposta substitui a antiga", env.db.get_setting("first_run_main_use") == "estudos")


def test_json_fallback():
    print("\n== Fallback JSON (src/core/db.py ausente) ==")
    with isolated(None) as env:
        check("primeira execução sem banco", first_run.is_first_run())
        result = first_run.complete(
            {"main_use": "trabalho", "profile": "equilibrado", "animations": "equilibradas"}
        )
        check("respostas aceitas sem banco", result["ok"] is True)
        path = env.data_dir / "first_run.json"
        check("arquivo JSON criado em data/", path.exists())
        if path.exists():
            saved = json.loads(path.read_text(encoding="utf-8"))
            check("JSON guarda as 3 respostas", saved.get("first_run_main_use") == "trabalho")
            check("JSON guarda o marcador de concluído", saved.get("first_run_done") is True)
        check("não pergunta de novo lendo o JSON", not first_run.is_first_run())
        first_run.reset()
        saved = json.loads(path.read_text(encoding="utf-8"))
        check("reset persiste no JSON", saved.get("first_run_done") is False)


def test_broken_db_falls_back():
    print("\n== Banco quebrado cai no fallback JSON ==")
    with isolated(BrokenDB()) as env:
        result = first_run.complete(
            {"main_use": "uso_geral", "profile": "personalizado", "animations": "completas"}
        )
        check("falha do banco não derruba o assistente", result["ok"] is True)
        check("fallback JSON assume quando o banco falha", (env.data_dir / "first_run.json").exists())


def test_super_low_end():
    print("\n== Modo SUPER LOW-END ==")
    with isolated(lambda base: FakeDB(base / "carbonpulse.db")) as env:
        weak_ram = first_run.evaluate_super_low_end(hardware={"ram_gb": 4, "threads": 8})
        check("liga com 4 GB de RAM (limite inclusivo)", weak_ram["enabled"] is True)
        check("origem automática", weak_ram["source"] == "auto")
        check("recomendação automática registrada", weak_ram["auto_recommended"] is True)
        check("motivo da RAM reportado", any("RAM" in r for r in weak_ram["hardware"]["reasons"]), str(weak_ram["hardware"]["reasons"]))

        weak_cpu = first_run.evaluate_super_low_end(hardware={"ram_gb": 16, "threads": 2})
        check("liga com 2 threads", weak_cpu["enabled"] is True)

        strong = first_run.evaluate_super_low_end(hardware={"ram_gb": 16, "threads": 8})
        check("desliga em hardware adequado", strong["enabled"] is False)
        check("modo salvo no banco", env.db.get_setting("super_low_end") is False)

        unknown = first_run.assess_hardware(None, None)
        check("sem dados não inventa hardware fraco", unknown["low_end"] is False and unknown["reasons"] == [])
        detected = first_run.detect_hardware()
        check(
            "detecção real devolve campos honestos",
            detected.get("ram_display") == "Não disponível" or str(detected.get("ram_display")).endswith(" GB"),
            str(detected.get("ram_display")),
        )

        manual_on = first_run.set_super_low_end(True)
        check("ativação manual funciona", manual_on["enabled"] is True)
        check("origem manual registrada", manual_on["source"] == "manual")
        stays = first_run.evaluate_super_low_end(hardware={"ram_gb": 16, "threads": 8})
        check("escolha manual prevalece sobre o automático", stays["enabled"] is True)

        manual_off = first_run.set_super_low_end(False)
        check("desativação manual funciona", manual_off["enabled"] is False)
        respects = first_run.evaluate_super_low_end(hardware={"ram_gb": 2, "threads": 2})
        check("manual desligado é respeitado mesmo em hardware fraco", respects["enabled"] is False)

        auto = first_run.super_low_end({})
        check("rota automática reavalia e responde ok", auto["ok"] is True and auto["source"] == "auto")


def test_routes_and_export():
    print("\n== Rotas e exportação/importação ==")
    with isolated(lambda base: FakeDB(base / "carbonpulse.db")) as env:
        routes = first_run.routes()
        expected = {
            "/api/first_run/status",
            "/api/first_run/complete",
            "/api/first_run/reset",
            "/api/first_run/super_low_end",
            "/api/first_run/export",
            "/api/first_run/import",
        }
        check("todas as rotas esperadas existem", expected <= set(routes), str(sorted(routes)))
        check("todas as rotas são chamáveis", all(callable(fn) for fn in routes.values()))
        check("rota de status aceita chamada GET (sem payload)", routes["/api/first_run/status"]()["ok"] is True)

        first_run.complete(
            {"main_use": "maximo_desempenho", "profile": "alto_desempenho", "animations": "leves"}
        )
        exported = first_run.export_settings()
        check("exportação contém as respostas", exported["settings"]["answers"]["main_use"] == "maximo_desempenho")
        check("exportação marca concluído", exported["settings"]["first_run_done"] is True)

        first_run.reset()
        imported = first_run.import_settings(exported)
        check("importação restaura as respostas", imported["ok"] is True and imported["applied"]["profile"] == "alto_desempenho")
        check("importação conclui o assistente de novo", not first_run.is_first_run())
        check("importação persistiu no banco", env.db.get_setting("first_run_animations") == "leves")


def main():
    print("Testes de src/core/first_run.py -- Carbon Pulse (Agente 14)")
    test_first_run_with_sqlite()
    test_json_fallback()
    test_broken_db_falls_back()
    test_super_low_end()
    test_routes_and_export()

    failed = [item for item in CHECKS if not item[1]]
    print(f"\nResumo: {len(CHECKS) - len(failed)}/{len(CHECKS)} verificações passaram.")
    if failed:
        print("Falhas:")
        for name, _, detail in failed:
            print(f" - {name}" + (f": {detail}" if detail else ""))
        return 1
    print("Tudo certo.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
