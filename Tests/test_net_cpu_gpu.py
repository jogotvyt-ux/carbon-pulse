"""Testes reais dos módulos de rede, CPU e GPU do Carbon Pulse.

Importa ``networking.net_tools``, ``cpu.cpu_center`` e ``gpu.gpu_center``
quando existirem, confere que ``routes()`` devolve um dict de rotas e chama
SOMENTE as rotas GET seguras (somente leitura):

    network_status, cpu_info, cpu_turbo, gpu_info, gpu_status

Rotas POST que alteram o sistema (``network_fix``, ``dns_flush``,
``turbo_set``, ``speedtest``) NUNCA são chamadas por este teste.

Módulo que ainda não existe (outro agente pode estar criando na hora)
aparece como SKIP, nunca FAIL. Todo número devolvido pelas rotas é
conferido: sem negativos inventados, sem NaN/infinito e percentuais
entre 0 e 100.

Cada checagem imprime PASS/FAIL/SKIP. Código de saída: 0 sem FAIL, 1 com FAIL.

Execução (na raiz do projeto):
    uv run --no-project --python 3.13 python Tests\\test_net_cpu_gpu.py
"""

from __future__ import annotations

import importlib
import math
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
SRC = BASE / "src"
sys.path.insert(0, str(SRC))

# Rota GET = somente leitura, segura para chamar.
# Rota POST = altera o sistema, apenas conferida (nunca chamada).
MODULES = [
    {
        "name": "networking.net_tools",
        "file": SRC / "networking" / "net_tools.py",
        "gets": ["network_status"],
        "posts": ["network_fix", "dns_flush", "speedtest"],
    },
    {
        "name": "cpu.cpu_center",
        "file": SRC / "cpu" / "cpu_center.py",
        "gets": ["cpu_info", "cpu_turbo"],
        "posts": ["turbo_set"],
    },
    {
        "name": "gpu.gpu_center",
        "file": SRC / "gpu" / "gpu_center.py",
        "gets": ["gpu_info", "gpu_status"],
        "posts": [],
    },
]

# Chaves que podem legitimamente ser negativas (variação entre amostras).
DELTA_MARKERS = ("delta", "diff", "variacao", "variação", "change")


class Unavailable(Exception):
    """Dado indisponível (ok=False) - conta como SKIP, não como FAIL."""


class Checks:
    """Contador de checagens com saída PASS/FAIL/SKIP."""

    def __init__(self) -> None:
        self.passed = 0
        self.failed = 0
        self.skipped = 0

    def ok(self, label: str, detail: str = "") -> None:
        self.passed += 1
        suffix = f" - {detail}" if detail else ""
        print(f"  PASS {label}{suffix}")

    def fail(self, label: str, reason: object) -> None:
        self.failed += 1
        if isinstance(reason, BaseException):
            reason = f"{type(reason).__name__}: {reason}"
        print(f"  FAIL {label} - {reason}")

    def skip(self, label: str, reason: str) -> None:
        self.skipped += 1
        print(f"  SKIP {label} - {reason}")

    def run(self, label: str, func) -> None:
        try:
            detail = func()
        except Unavailable as exc:
            self.skip(label, str(exc))
        except AssertionError as exc:
            self.fail(label, str(exc) or "verificação falhou")
        except Exception as exc:  # noqa: BLE001 - qualquer falha vira FAIL
            self.fail(label, exc)
        else:
            self.ok(label, detail or "")


def section(title: str) -> None:
    """Imprime um cabeçalho de seção."""
    print()
    print("=" * 68)
    print(title)
    print("=" * 68)


def _short(text: object, limit: int = 100) -> str:
    """Encurta textos longos mantendo uma linha só."""
    value = " ".join(str(text).split())
    return value if len(value) <= limit else value[: limit - 1] + "…"


def find_route(routes: dict, name: str):
    """Procura a rota pelo nome, tolerando prefixos como ``/api/`` e barras.

    Ex.: ``network_status`` encontra ``/api/network_status``,
    ``/api/network/status`` ou ``network_status``.
    """
    wanted = name.lower()
    wanted_flat = wanted.replace("_", "").replace("-", "")
    for key, func in routes.items():
        if not isinstance(key, str):
            continue
        norm = key.strip().lower().rstrip("/")
        if norm in (wanted, f"/api/{wanted}") or norm.endswith("/" + wanted):
            return key, func
    for key, func in routes.items():
        if not isinstance(key, str):
            continue
        flat = (
            key.strip().lower().rstrip("/").replace("/", "").replace("_", "").replace("-", "")
        )
        if flat.endswith(wanted_flat):
            return key, func
    return None, None


def _iter_numbers(value: object, path: str = ""):
    """Percorre dicts/listas e devolve (caminho, número) de cada valor numérico."""
    if isinstance(value, dict):
        for key, item in value.items():
            child = f"{path}.{key}" if path else str(key)
            yield from _iter_numbers(item, child)
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            yield from _iter_numbers(item, f"{path}[{index}]")
    elif isinstance(value, bool):
        return
    elif isinstance(value, (int, float)):
        yield path, value


def validate_numbers(payload: dict) -> list[str]:
    """Confere os números do payload; devolve a lista de problemas.

    Regras: nada de NaN/infinito; nada de negativo inventado (só variações
    ``delta``/``diff`` podem ser negativas); percentual entre 0 e 100;
    temperatura em °C numa faixa plausível.
    """
    problems: list[str] = []
    for path, number in _iter_numbers(payload):
        if isinstance(number, float) and (math.isnan(number) or math.isinf(number)):
            problems.append(f"{path} = {number!r} (valor inválido)")
            continue
        token = path.split(".")[-1].split("[")[0].lower()
        if number < 0 and not any(marker in token for marker in DELTA_MARKERS):
            problems.append(f"{path} = {number} (negativo inventado)")
            continue
        is_percent = (
            "percent" in token
            or "pct" in token
            or token in ("usage", "load", "uso", "utilization")
        )
        if is_percent and not 0 <= number <= 100:
            problems.append(f"{path} = {number} (fora de 0-100%)")
            continue
        if "temp" in token and token.endswith("_c") and not -40 <= number <= 150:
            problems.append(f"{path} = {number} (temperatura fora da faixa)")
    return problems


def call_get(routes: dict, name: str) -> str:
    """Chama uma rota GET segura e valida a resposta (sem nunca chamar POST)."""
    key, func = find_route(routes, name)
    assert func is not None, f"rota '{name}' não encontrada em routes()"
    assert callable(func), f"rota '{key}' não é chamável"
    result = func()
    assert isinstance(result, dict), (
        f"retornou {type(result).__name__}, esperado dict"
    )
    if "ok" in result:
        assert isinstance(result["ok"], bool), f"'ok' não é booleano: {result['ok']!r}"
    problems = validate_numbers(result)
    assert not problems, "números suspeitos -> " + "; ".join(problems)
    if result.get("ok") is False:
        keys = {str(k).lower() for k in result}
        if keys & {"error", "traceback", "exception"}:
            raise AssertionError(f"ok=False com erro: {result.get('message')}")
        raise Unavailable(f"ok=False (indisponível): {_short(result.get('message', 'sem mensagem'))}")
    detail = f"ok={result.get('ok')}"
    message = result.get("message")
    if isinstance(message, str) and message:
        detail += f", mensagem={_short(message)!r}"
    return detail


def main() -> int:
    """Executa as checagens e devolve 0 (sem FAIL) ou 1 (com FAIL)."""
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

    print("Carbon Pulse - testes de rede, CPU e GPU")
    print(f"src: {SRC}")
    print("Rotas POST que alteram o sistema NUNCA são chamadas por este teste.")

    checks = Checks()
    for spec in MODULES:
        section(spec["name"])
        if not spec["file"].is_file():
            checks.skip(
                "importação",
                f"arquivo ainda não existe: {spec['file']} "
                "(pode estar sendo criado por outro agente)",
            )
            continue
        try:
            module = importlib.import_module(spec["name"])
        except Exception as exc:  # noqa: BLE001 - módulo existe mas não importa
            checks.fail("importação", exc)
            continue
        checks.ok("importação")

        routes = None
        try:
            value = module.routes()
            assert isinstance(value, dict), (
                f"routes() retornou {type(value).__name__}, esperado dict"
            )
            for key, func in value.items():
                assert isinstance(key, str), f"chave não textual: {key!r}"
                assert callable(func), f"rota '{key}' não é chamável"
            routes = value
        except Exception as exc:  # noqa: BLE001
            checks.fail("routes() retorna dict de funções", exc)
        else:
            checks.ok("routes() retorna dict de funções", f"{len(routes)} rota(s)")

        if routes is None:
            for name in spec["gets"]:
                checks.skip(f"GET {name}", "routes() indisponível")
            continue

        for name in spec["gets"]:
            checks.run(f"GET {name}", lambda name=name: call_get(routes, name))

        for name in spec["posts"]:
            key, func = find_route(routes, name)
            if func is None:
                checks.skip(f"POST {name}", "rota não exposta (não exigida; nada foi chamado)")
            else:
                checks.ok(f"POST {name} encontrada e NÃO chamada (segurança)")

    section("RESUMO")
    print(f"  PASS: {checks.passed} | FAIL: {checks.failed} | SKIP: {checks.skipped}")
    if checks.failed:
        print("  Resultado: FAIL")
        return 1
    if checks.skipped:
        print("  Resultado: PASS (com SKIPs - módulos podem ainda estar em criação)")
    else:
        print("  Resultado: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
