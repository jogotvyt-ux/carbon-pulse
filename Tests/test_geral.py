#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Teste geral da suíte do Carbon Pulse.

Descobre todos os arquivos ``Tests/test_*.py`` (exceto este), executa um por
um, em sequência, com timeout, e gera ``Tests/RELATORIO-GERAL.md`` com o
resultado PASS/FAIL de cada teste.

Um teste individual que falhe NÃO interrompe a suíte nem faz este script
retornar erro: a falha é registrada no relatório.

Uso (na raiz do projeto):
    uv run --no-project --python 3.13 python Tests\\test_geral.py
    uv run --no-project --python 3.13 python Tests\\test_geral.py --timeout 300
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import platform
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = TESTS_DIR.parent
SELF_PATH = Path(__file__).resolve()
DEFAULT_REPORT = TESTS_DIR / "RELATORIO-GERAL.md"
DEFAULT_TIMEOUT = 180
OUTPUT_LIMIT = 4000  # caracteres por teste no relatório


@dataclass
class TestResult:
    """Resultado da execução de um arquivo de teste."""

    path: Path
    status: str  # "PASS" ou "FAIL"
    duration: float
    detail: str
    output: str = ""


def _same_file(a: Path, b: Path) -> bool:
    """Compara caminhos respeitando maiúsculas/minúsculas do Windows."""
    return os.path.normcase(str(a)) == os.path.normcase(str(b))


def _decode(data: bytes | str | None) -> str:
    """Decodifica a saída de um subprocesso tentando os encodings comuns."""
    if data is None:
        return ""
    if isinstance(data, str):
        return data
    encodings = ["utf-8", "cp1252"]
    preferred = None
    try:
        preferred = sys.stdout.encoding
    except Exception:
        preferred = None
    if preferred and preferred.lower() not in ("utf-8", "utf8"):
        encodings.append(preferred)
    for encoding in encodings:
        try:
            return data.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("utf-8", errors="replace")


def _build_env() -> dict[str, str]:
    """Ambiente dos testes: UTF-8 e a raiz do projeto importável."""
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    root = str(PROJECT_ROOT)
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = root if not existing else root + os.pathsep + existing
    return env


def _kill_tree(proc: subprocess.Popen) -> None:
    """Encerra o processo do teste e seus filhos (Windows usa taskkill /T)."""
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        else:
            proc.kill()
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
    try:
        proc.wait(timeout=10)
    except Exception:
        pass


def discover_tests(pattern: str = "test_*.py") -> list[Path]:
    """Lista os testes em Tests/ (ordem alfabética), ignorando este arquivo."""
    found: list[Path] = []
    for path in sorted(TESTS_DIR.glob(pattern)):
        if not path.is_file():
            continue
        resolved = path.resolve()
        if _same_file(resolved, SELF_PATH):
            continue
        found.append(resolved)
    return found


def run_test(path: Path, timeout: int) -> TestResult:
    """Executa um arquivo de teste com timeout e devolve o resultado."""
    started = time.monotonic()
    popen_kwargs: dict = {}
    if os.name == "nt" and hasattr(subprocess, "CREATE_NEW_PROCESS_GROUP"):
        popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP

    try:
        proc = subprocess.Popen(
            [sys.executable, str(path)],
            cwd=str(PROJECT_ROOT),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=_build_env(),
            **popen_kwargs,
        )
    except OSError as exc:
        return TestResult(path, "FAIL", 0.0, f"não foi possível executar: {exc}")

    try:
        out, err = proc.communicate(timeout=timeout)
        duration = time.monotonic() - started
        output = _decode(out) + _decode(err)
        if proc.returncode == 0:
            return TestResult(path, "PASS", duration, "código de saída 0", output)
        return TestResult(
            path, "FAIL", duration, f"código de saída {proc.returncode}", output
        )
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        try:
            out, err = proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            out, err = b"", b""
        duration = time.monotonic() - started
        output = _decode(out) + _decode(err)
        return TestResult(path, "FAIL", duration, f"TIMEOUT após {timeout} s", output)


def _truncate(text: str, limit: int = OUTPUT_LIMIT) -> str:
    """Limita o tamanho da saída registrada, mantendo o final (onde fica o erro)."""
    text = text.strip()
    if len(text) <= limit:
        return text
    return "… (saída truncada; últimos %d caracteres) …\n%s" % (
        limit,
        text[-limit:],
    )


def _cell(text: str) -> str:
    """Escapa texto para uso em célula de tabela Markdown."""
    return text.replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def overall_status(results: list[TestResult]) -> str:
    """PASS se todos passaram, FAIL se algum falhou, SEM TESTES se vazio."""
    if not results:
        return "SEM TESTES"
    if all(result.status == "PASS" for result in results):
        return "PASS"
    return "FAIL"


def build_report(
    results: list[TestResult],
    timeout: int,
    pattern: str,
    report_path: Path,
    interrupted: bool = False,
) -> str:
    """Monta o conteúdo Markdown do relatório geral."""
    total = len(results)
    passed = sum(1 for result in results if result.status == "PASS")
    failed = total - passed
    overall = overall_status(results)
    generated = dt.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z")

    lines: list[str] = []
    lines.append("# Relatório Geral de Testes — Carbon Pulse")
    lines.append("")
    lines.append("**CARBON PULSE v0.2 • @estais_bem_morto**")
    lines.append("")
    lines.append(f"- **Gerado em:** {generated}")
    lines.append(f"- **Projeto:** `{PROJECT_ROOT}`")
    lines.append(f"- **Python:** {platform.python_version()} (`{sys.executable}`)")
    lines.append(f"- **Plataforma:** {platform.platform()}")
    lines.append(f"- **Padrão descoberto:** `Tests/{pattern}` (exceto `test_geral.py`)")
    lines.append(f"- **Timeout por teste:** {timeout} s")
    lines.append(f"- **Testes executados:** {total}")
    if interrupted:
        lines.append("- **Observação:** execução interrompida pelo usuário.")
    lines.append("")
    lines.append("## Resumo")
    lines.append("")
    lines.append("| Status | Quantidade |")
    lines.append("|---|---|")
    lines.append(f"| PASS | {passed} |")
    lines.append(f"| FAIL | {failed} |")
    lines.append(f"| **Total** | **{total}** |")
    lines.append("")
    lines.append(f"**Resultado geral:** **{overall}**")
    lines.append("")

    if total == 0:
        lines.append("> Nenhum arquivo `Tests/test_*.py` foi encontrado no momento da execução.")
        lines.append("")
    else:
        lines.append("## Resultados")
        lines.append("")
        lines.append("| # | Teste | Status | Duração | Detalhe |")
        lines.append("|---|---|---|---|---|")
        for index, result in enumerate(results, 1):
            name = result.path.relative_to(PROJECT_ROOT).as_posix()
            lines.append(
                "| %d | `%s` | %s | %.2f s | %s |"
                % (index, _cell(name), result.status, result.duration, _cell(result.detail))
            )
        lines.append("")

        failures = [result for result in results if result.status != "PASS"]
        if failures:
            lines.append("## Detalhes das falhas")
            lines.append("")
            for result in failures:
                name = result.path.relative_to(PROJECT_ROOT).as_posix()
                lines.append(f"### FAIL — `{name}`")
                lines.append("")
                lines.append(f"- **Detalhe:** {result.detail}")
                lines.append(f"- **Duração:** {result.duration:.2f} s")
                lines.append(f"- **Comando:** `\"{sys.executable}\" \"{result.path}\"` (cwd: raiz do projeto)")
                lines.append("")
                output = _truncate(result.output)
                if output:
                    lines.append("```text")
                    lines.append(output.replace("```", "` ` `"))
                    lines.append("```")
                    lines.append("")
                else:
                    lines.append("_Sem saída capturada._")
                    lines.append("")

    lines.append("## Observações")
    lines.append("")
    lines.append("- Cada teste roda em um subprocesso isolado, em sequência, com timeout.")
    lines.append("- Uma falha individual **não** interrompe a suíte: este relatório registra o resultado.")
    lines.append("- O código de saída do próprio `test_geral.py` é 0 mesmo com testes FAIL (o relatório é a fonte da verdade).")
    lines.append("")

    content = "\n".join(lines)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(content, encoding="utf-8")
    return content


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Lê os argumentos de linha de comando."""
    parser = argparse.ArgumentParser(
        description="Executa todos os Tests/test_*.py e gera Tests/RELATORIO-GERAL.md."
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT,
        help=f"Timeout por teste em segundos (padrão: {DEFAULT_TIMEOUT}).",
    )
    parser.add_argument(
        "--pattern",
        default="test_*.py",
        help="Padrão dos testes descobertos em Tests/ (padrão: test_*.py).",
    )
    parser.add_argument(
        "--report",
        default=str(DEFAULT_REPORT),
        help=f"Caminho do relatório Markdown (padrão: {DEFAULT_REPORT}).",
    )
    args = parser.parse_args(argv)
    if args.timeout <= 0:
        parser.error("--timeout deve ser maior que zero.")
    return args


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada: descobre, executa e relata os testes."""
    args = parse_args(argv)
    report_path = Path(args.report)
    if not report_path.is_absolute():
        report_path = (PROJECT_ROOT / report_path).resolve()

    tests = discover_tests(args.pattern)
    total = len(tests)
    print(f"Carbon Pulse - teste geral: {total} teste(s), timeout de {args.timeout}s")
    print("-" * 70)

    results: list[TestResult] = []
    interrupted = False
    try:
        for index, test_path in enumerate(tests, 1):
            print(f"[{index}/{total}] {test_path.name} ... ", end="", flush=True)
            result = run_test(test_path, args.timeout)
            results.append(result)
            print(f"{result.status} ({result.duration:.2f}s) - {result.detail}")
    except KeyboardInterrupt:
        interrupted = True
        print()
        print("Execução interrompida pelo usuário.")

    print("-" * 70)
    overall = overall_status(results)
    passed = sum(1 for result in results if result.status == "PASS")
    failed = len(results) - passed
    print(f"Resultado: {overall}  (PASS {passed} / FAIL {failed} / total {len(results)})")

    try:
        build_report(results, args.timeout, args.pattern, report_path, interrupted)
        print(f"Relatório: {report_path}")
    except OSError as exc:
        print(f"AVISO: não foi possível gravar o relatório: {exc}")

    if interrupted:
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
