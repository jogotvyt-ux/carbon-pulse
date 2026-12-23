"""Testes do módulo de RAM (A4).

Mede a memória antes/depois de um modo "inteligente" real e valida limites,
a barreira de processos críticos e as regras de decisão/configuração.

Rodar na raiz do projeto:
    uv run --no-project --python 3.13 python Tests\\test_ram.py
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.memory import ram_cleaner  # noqa: E402

FAILURES = []
CHECKS = []


def check(name, condition, detail=""):
    ok = bool(condition)
    CHECKS.append({"check": name, "ok": ok, "detail": detail})
    if not ok:
        FAILURES.append(f"{name}: {detail}" if detail else name)


def main():
    # --- leitura real da memória -------------------------------------------
    info = ram_cleaner.mem_info()
    check("mem_info responde", info.get("ok") is True, str(info))
    total = info.get("total_mb") or 0
    available = info.get("available_mb") or 0
    used = info.get("used_mb") or 0
    check("RAM total > 0", total > 0, f"total={total}")
    check("0 <= disponível <= total", 0 <= available <= total, f"disp={available} total={total}")
    check("usada = total - disponível", abs(used - (total - available)) <= 0.2, f"usada={used}")
    check("carga entre 0 e 100%", 0 <= (info.get("load_percent") or 0) <= 100, str(info.get("load_percent")))
    check(
        "commit usado <= limite",
        info.get("commit_limit_mb") is None
        or (info.get("commit_used_mb") or 0) <= info["commit_limit_mb"] + 1,
        f"{info.get('commit_used_mb')} / {info.get('commit_limit_mb')}",
    )
    check("cache >= 0 ou indisponível", info.get("cache_mb") is None or info["cache_mb"] >= 0)
    check("standby >= 0 ou indisponível", info.get("standby_mb") is None or info["standby_mb"] >= 0)
    check("modified >= 0 ou indisponível", info.get("modified_mb") is None or info["modified_mb"] >= 0)
    check("tamanho de página > 0", (info.get("page_size") or 0) > 0)

    # --- barreira de segurança: processos críticos e o próprio app --------
    critical = [
        "csrss.exe", "winlogon.exe", "wininit.exe", "services.exe", "lsass.exe",
        "smss.exe", "fontdrvhost.exe", "dwm.exe", "audiodg.exe",
    ]
    for name in critical:
        check(f"protegido: {name}", ram_cleaner.is_protected_process(name))
    check("próprio processo protegido", ram_cleaner.is_protected_process(None, os.getpid()))
    check("PID 0/4 protegidos", ram_cleaner.is_protected_process("x.exe", 0) and ram_cleaner.is_protected_process("x.exe", 4))
    check("processo comum não protegido", not ram_cleaner.is_protected_process("notepad.exe", 999999))
    check("nome desconhecido é protegido por segurança", ram_cleaner.is_protected_process(None, 999999))

    targets = ram_cleaner.list_trim_targets()
    target_names = {t["name"].lower() for t in targets if t.get("name")}
    check(
        "nenhum crítico na lista de alvos",
        not (target_names & ram_cleaner.CRITICAL_PROCESS_NAMES),
        str(sorted(target_names & ram_cleaner.CRITICAL_PROCESS_NAMES)),
    )
    check("próprio PID fora dos alvos", all(t["pid"] != os.getpid() for t in targets))

    # --- decisão pura ------------------------------------------------------
    check("não limpa com carga baixa", ram_cleaner.should_clean(40, 80) is False)
    check("limpa com carga alta", ram_cleaner.should_clean(90, 80) is True)
    check("limite inválido não limpa", ram_cleaner.should_clean("x", 80) is False)

    # --- modo avançado exige confirmação -----------------------------------
    advanced = ram_cleaner.clean("avancado")
    check("avançado sem confirmação é recusado", advanced.get("ok") is False, str(advanced.get("message")))
    check("aviso de API não documentada presente", "NÃO é documentada" in (advanced.get("warning") or ""))
    check("nada foi limpo sem confirmação", not advanced.get("cleaned"))

    # --- configuração ------------------------------------------------------
    config = ram_cleaner._normalize_config(
        {"enabled": True, "threshold_percent": 500, "interval_min": 0, "window_start": "99:99"}
    )
    check("limite de RAM limitado a 99", config["threshold_percent"] == 99, str(config["threshold_percent"]))
    check("intervalo mínimo >= 1", config["interval_min"] == 1, str(config["interval_min"]))
    check("horário inválido volta ao padrão", config["window_start"] == "00:00", config["window_start"])

    from datetime import datetime

    decision_off = ram_cleaner.auto_decision({"enabled": False})
    check("automação desligada não age", decision_off["should_clean"] is False)
    decision_window = ram_cleaner.auto_decision(
        {"enabled": True, "window_start": "01:00", "window_end": "02:00"},
        now=datetime(2026, 1, 1, 12, 0),
    )
    check("fora do horário não age", decision_window["should_clean"] is False)
    decision_low = ram_cleaner.auto_decision(
        {"enabled": True, "threshold_percent": 99, "interval_min": 1},
        now=datetime(2030, 1, 1, 12, 0),
    )
    check("carga abaixo do limite não age", decision_low["should_clean"] is False)
    decision_high = ram_cleaner.auto_decision(
        {"enabled": True, "threshold_percent": 1, "interval_min": 1},
        now=datetime(2030, 1, 1, 12, 0),
    )
    check("carga acima do limite decide limpar", decision_high["should_clean"] is True)

    # --- medição real antes/depois do modo inteligente ---------------------
    before = ram_cleaner.mem_info()
    result = ram_cleaner.clean("inteligente")
    after = ram_cleaner.mem_info()

    check("limpeza inteligente respondeu", result.get("ok") is True, str(result.get("message")))
    check("modo informado corretamente", result.get("mode") == "inteligente")
    check("antes/depois medidos", (result.get("before") or {}).get("ok") and (result.get("after") or {}).get("ok"))
    check("mesma RAM total antes/depois", result["before"]["total_mb"] == result["after"]["total_mb"])
    check("diferença real coerente", abs(result["freed_mb"] - round(result["after"]["available_mb"] - result["before"]["available_mb"], 1)) <= 0.05)
    check("contagem de processos >= 0", (result.get("processes_trimmed") or 0) >= 0)

    if result.get("needed"):
        check("limpou quando necessário", result.get("cleaned") is True)
        check("mensagem com resultado", "MB" in (result.get("message") or ""))
    else:
        check("sem necessidade: nada foi limpo", result.get("cleaned") is False)
        check("sem necessidade: nenhum processo tocado", (result.get("processes_trimmed") or 0) == 0)
        check("sem necessidade: sem ganho reportado", result.get("freed_mb") == 0.0)
        check("sem necessidade: mensagem explica", "nada a limpar" in (result.get("message") or "").lower())

    if not result.get("gain") and result.get("cleaned"):
        check("aviso quando não há ganho", any("ganho" in w for w in result.get("warnings") or []))

    external_freed = round(after["available_mb"] - before["available_mb"], 1)
    check(
        "medição externa plausível",
        -total <= external_freed <= total,
        f"antes={before['available_mb']} depois={after['available_mb']}",
    )

    # --- histórico e rotas -------------------------------------------------
    check("histórico é uma lista", isinstance(ram_cleaner.history(5), list))
    routes = ram_cleaner.routes()
    expected = {
        "/api/ram_status", "/api/ram_clean", "/api/ram_auto_config",
        "/api/ram_auto_config_save", "/api/ram_history",
    }
    check("rotas completas", expected <= set(routes))
    check("rotas chamáveis", all(callable(fn) for fn in routes.values()))
    status = ram_cleaner.ram_status()
    check("ram_status ok", status.get("ok") is True and status.get("memory", {}).get("ok") is True)

    # --- resumo ------------------------------------------------------------
    summary = {
        "checks": len(CHECKS),
        "failures": FAILURES,
        "medicao": {
            "antes_disponivel_mb": before["available_mb"],
            "depois_disponivel_mb": after["available_mb"],
            "antes_carga_percent": before["load_percent"],
            "depois_carga_percent": after["load_percent"],
            "freed_mb_reportado": result.get("freed_mb"),
            "necessario": result.get("needed"),
            "processos_ajustados": result.get("processes_trimmed"),
        },
        "memoria": {k: info.get(k) for k in ("total_mb", "used_mb", "available_mb", "load_percent", "cache_mb", "commit_used_mb", "commit_limit_mb", "standby_mb", "modified_mb")},
        "admin": ram_cleaner.is_admin(),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
