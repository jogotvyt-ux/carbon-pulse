"""Primeira inicialização e modo SUPER LOW-END do Carbon Pulse (Agente 14).

Responsabilidades deste módulo:
- apresentar as boas-vindas na primeira abertura e fazer três perguntas
  essenciais (utilização principal, perfil desejado e animações) e, em seguida,
  perguntas extras de personalização (uso do PC, objetivo do Windows, tema,
  dicas no app e nível de experiência);
- salvar as respostas permanentemente em SQLite via ``src/core/db.py`` e, se o
  banco ainda não existir (ou falhar), usar fallback JSON em ``data/``;
- nunca mais exibir o assistente depois de concluído, mantendo a opção
  "refazer configuração" usada pelas definições (``reset``);
- detecção real de hardware modesto e modo SUPER LOW-END (≤ 4 GB de RAM ou
  ≤ 2 threads), com ativação automática e manual;
- rotas locais consumidas por ``ui/pages/settings.js``.

Rotas expostas por ``routes()``:
    /api/first_run/status        (GET)  -> status
    /api/first_run/complete      (POST) -> complete
    /api/first_run/reset         (POST) -> reset
    /api/first_run/super_low_end (POST) -> super_low_end
    /api/first_run/export        (POST) -> export_settings
    /api/first_run/import        (POST) -> import_settings

Nenhum número é inventado: quando a leitura de hardware não é possível o campo
fica ``None`` e a interface mostra "Não disponível".

As perguntas extras ficam em ``EXTRA_QUESTIONS`` (fora de ``QUESTIONS``) para
não quebrar o contrato das três perguntas essenciais: ``status()`` continua
expondo ``questions`` com as três originais e passa a incluir ``more_questions``
com as extras. Todas as extras são opcionais e têm um padrão seguro.
"""

from __future__ import annotations

import json
import os
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parents[2]
DATA_DIR = BASE / "data"
FALLBACK_FILE = "first_run.json"

WELCOME_TITLE = "BEM-VINDO AO CARBON PULSE"
WELCOME_SUBTITLE = "Seu Windows merece mais desempenho."

KEY_DONE = "first_run_done"
KEY_COMPLETED_AT = "first_run_completed_at"
KEY_SUPER_LOW_END = "super_low_end"
KEY_SUPER_SOURCE = "super_low_end_source"

LOW_END_RAM_LIMIT_GB = 4
LOW_END_THREAD_LIMIT = 2
EXPORT_VERSION = 1

#: As três perguntas essenciais da primeira inicialização (contrato original).
#: Mantidas iguais (ids, ordem e opções) para compatibilidade com a UI e os testes.
QUESTIONS = (
    {
        "id": "main_use",
        "title": "Utilização principal",
        "question": "Para que você mais vai usar o Carbon Pulse?",
        "explanation": (
            "Pense no que você mais faz no computador. "
            "Isso só ajuda o app a sugerir ajustes que combinam com você."
        ),
        "options": (
            {"id": "jogos", "label": "Jogos"},
            {"id": "estudos", "label": "Estudos"},
            {"id": "trabalho", "label": "Trabalho"},
            {"id": "uso_geral", "label": "Uso geral"},
            {"id": "maximo_desempenho", "label": "Máximo desempenho"},
        ),
    },
    {
        "id": "profile",
        "title": "Perfil desejado",
        "question": "Como o Carbon Pulse deve equilibrar desempenho e consumo?",
        "explanation": (
            "Equilibrado deixa o PC esperto sem exagerar. "
            "Alto desempenho deixa tudo mais rápido e gasta mais energia. "
            "Economia gasta menos energia. Personalizado é você que escolhe."
        ),
        "options": (
            {"id": "equilibrado", "label": "Equilibrado"},
            {"id": "alto_desempenho", "label": "Alto desempenho"},
            {"id": "economia", "label": "Economia"},
            {"id": "personalizado", "label": "Personalizado"},
        ),
    },
    {
        "id": "animations",
        "title": "Animações",
        "question": "Quanto de animação você quer na interface?",
        "explanation": (
            "Animação são os movimentos e brilhos na tela. "
            "Completas é mais bonito e mais pesado; leves é só o essencial; "
            "desativadas é mais rápido, bom para PC fraco."
        ),
        "options": (
            {"id": "completas", "label": "Completas"},
            {"id": "equilibradas", "label": "Equilibradas"},
            {"id": "leves", "label": "Leves"},
            {"id": "desativadas", "label": "Desativadas"},
        ),
    },
)

#: Perguntas extras de personalização (opcionais, com padrão seguro).
#:
#: Ficam separadas de ``QUESTIONS`` de propósito: o contrato das três perguntas
#: essenciais continua idêntico (mesmos ids, ordem e opções). As respostas são
#: gravadas com ``set_setting`` em ``core.db`` como ``first_run_<id>``, do mesmo
#: jeito que as essenciais, e reaproveitam a normalização de ``_match_option``.
#:
#: Cada item tem:
#:   id/title/question  -> iguais ao formato original;
#:   explanation        -> texto curto em PT-BR simples (entende aos 10 anos);
#:   default            -> opção usada quando o usuário preferir pular;
#:   options            -> ids estáveis + rótulos claros.
EXTRA_QUESTIONS = (
    {
        "id": "pc_use",
        "title": "Seu dia a dia",
        "question": "Para que você mais usa o PC?",
        "explanation": (
            "Pense no que você faz mais quando senta no computador. "
            "Isso só ajuda o Carbon Pulse a dar dicas que combinam com você; "
            "nada muda no Windows agora."
        ),
        "default": "trabalho",
        "options": (
            {"id": "jogos", "label": "Jogos"},
            {"id": "estudos", "label": "Estudos"},
            {"id": "trabalho", "label": "Trabalho"},
            {"id": "filmes", "label": "Filmes e vídeos"},
        ),
    },
    {
        "id": "windows_goal",
        "title": "Objetivo do Windows",
        "question": "Você quer o Windows mais rápido ou mais econômico?",
        "explanation": (
            "Rápido: tudo abre mais depressa e o PC usa mais energia. "
            "Econômico: gasta menos energia (bom para notebook) e pode ficar "
            "um pouco mais lento. Equilibrado: um pouco de cada, sem exagero."
        ),
        "default": "equilibrado",
        "options": (
            {"id": "rapido", "label": "Mais rápido"},
            {"id": "economico", "label": "Mais econômico"},
            {"id": "equilibrado", "label": "Equilibrado (recomendado)"},
        ),
    },
    {
        "id": "theme",
        "title": "Tema do app",
        "question": "Qual tema você prefere: Blood Carbon ou Natal?",
        "explanation": (
            "É só a cor do app. Blood Carbon é preto com vermelho. "
            "Natal é verde e vermelho, com cara de festa. Dá para trocar depois."
        ),
        "default": "blood_carbon",
        "options": (
            {"id": "blood_carbon", "label": "Blood Carbon (preto e vermelho)"},
            {"id": "natal", "label": "Natal (verde e vermelho)"},
        ),
    },
    {
        "id": "tips",
        "title": "Dicas no app",
        "question": "Quer receber dicas simples dentro do app?",
        "explanation": (
            'São recadinhos curtos, tipo "limpe aqui para liberar espaço". '
            "Elas nunca mudam nada no seu PC sozinhas: você sempre decide."
        ),
        "default": "sim",
        "options": (
            {"id": "sim", "label": "Sim, quero dicas"},
            {"id": "nao", "label": "Não, obrigado"},
        ),
    },
    {
        "id": "experience",
        "title": "Sua experiência",
        "question": "Quanto você já entende de computador?",
        "explanation": (
            "Iniciante: explica tudo devagar e com palavras simples. "
            "Intermediário: já conhece um pouco. "
            "Avançado: mostra detalhes técnicos e menos explicação."
        ),
        "default": "iniciante",
        "options": (
            {"id": "iniciante", "label": "Iniciante"},
            {"id": "intermediario", "label": "Intermediário"},
            {"id": "avancado", "label": "Avançado"},
        ),
    },
)


# ---------------------------------------------------------------------------
# Persistência: SQLite (src/core/db.py) com fallback JSON em data/
# ---------------------------------------------------------------------------

def _db():
    """Devolve o módulo ``src/core/db.py`` quando disponível, senão ``None``."""
    try:
        from src.core import db  # importado aqui para sobreviver ao banco ausente

        return db
    except Exception:
        try:
            from core import db  # quando ``src`` é a raiz de importação

            return db
        except Exception:
            return None


def _json_path() -> Path:
    return DATA_DIR / FALLBACK_FILE


def _read_json() -> dict:
    try:
        with _json_path().open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json(data: dict) -> None:
    path = _json_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    with temp.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
    os.replace(temp, path)


def _get(key: str, default=None):
    """Lê uma configuração do SQLite; em falha/ausência lê o JSON de fallback."""
    db = _db()
    if db is not None:
        try:
            return db.get_setting(key, default)
        except Exception:
            pass
    return _read_json().get(key, default)


def _set(key: str, value) -> str:
    """Grava uma configuração; devolve ``"sqlite"`` ou ``"json"`` conforme o destino."""
    db = _db()
    if db is not None:
        try:
            db.set_setting(key, value)
            return "sqlite"
        except Exception:
            pass
    data = _read_json()
    data[key] = value
    _write_json(data)
    return "json"


def _as_bool(value, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on", "sim")
    return default


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# Primeira inicialização
# ---------------------------------------------------------------------------

def is_first_run() -> bool:
    """``True`` enquanto o assistente inicial nunca foi concluído."""
    return not _as_bool(_get(KEY_DONE, False), False)


def get_answers() -> dict:
    """Respostas já salvas (usadas como padrão ao refazer a configuração)."""
    answers = {}
    for question in QUESTIONS:
        value = _get("first_run_" + question["id"], None)
        if value is not None:
            answers[question["id"]] = value
    return answers


def get_extra_answers() -> dict:
    """Respostas extras já salvas (inclui os padrões gravados na conclusão).

    Fica separada de :func:`get_answers` de propósito: o contrato das três
    perguntas essenciais não muda.
    """
    answers = {}
    for question in EXTRA_QUESTIONS:
        value = _get("first_run_" + question["id"], None)
        if value is not None:
            answers[question["id"]] = value
    return answers


def _question_payload(question: dict) -> dict:
    """Monta uma pergunta para a UI, incluindo explicação/padrão quando existirem."""
    data = {
        "id": question["id"],
        "title": question["title"],
        "question": question["question"],
        "options": [dict(option) for option in question["options"]],
    }
    if "explanation" in question:
        data["explanation"] = question["explanation"]
    if "default" in question:
        data["default"] = question["default"]
    return data


def _questions_payload(questions=QUESTIONS) -> list:
    """Perguntas prontas para a UI (as essenciais por padrão, ou as informadas)."""
    return [_question_payload(question) for question in questions]


def _normalize(text) -> str:
    text = str(text).strip().lower()
    text = unicodedata.normalize("NFD", text)
    text = "".join(char for char in text if unicodedata.category(char) != "Mn")
    return text.replace("-", "_").replace(" ", "_")


def _match_option(value, options) -> str | None:
    wanted = _normalize(value)
    for option in options:
        if wanted in (_normalize(option["id"]), _normalize(option["label"])):
            return option["id"]
    return None


def _resolve_extra_answers(source: dict) -> tuple[dict, dict]:
    """Resolve as perguntas extras: resposta válida > padrão seguro.

    Devolve ``(respostas, invalidas)``. Valores ausentes usam ``default``;
    valores enviados mas desconhecidos entram em ``invalidas`` (nada é salvo
    pela metade).
    """
    answers: dict = {}
    invalid: dict = {}
    for question in EXTRA_QUESTIONS:
        raw = source.get(question["id"])
        if raw is None or raw == "":
            answers[question["id"]] = question.get("default")
            continue
        matched = _match_option(raw, question["options"])
        if matched is None:
            invalid[question["id"]] = raw
        else:
            answers[question["id"]] = matched
    return answers, invalid


def status(payload=None) -> dict:
    """Estado do assistente + modelo do PC + hardware real + SUPER LOW-END."""
    hardware = detect_hardware()
    machine = detect_machine()
    mode = evaluate_super_low_end(hardware=hardware, persist=False)
    data = {
        "ok": True,
        "first_run": is_first_run(),
        "machine": machine,
        "hardware": hardware,
        "super_low_end": mode,
        "answers": get_answers(),
        "extra_answers": get_extra_answers(),
    }
    if data["first_run"]:
        data.update(
            {
                "title": WELCOME_TITLE,
                "subtitle": WELCOME_SUBTITLE,
                "questions": _questions_payload(),
                # Extras opcionais, com explicação e padrão seguro.
                "more_questions": _questions_payload(EXTRA_QUESTIONS),
            }
        )
    else:
        data["message"] = "Configuração inicial já concluída."
    return data


def complete(payload=None) -> dict:
    """Valida e salva as respostas; a partir daqui o assistente não volta.

    As três perguntas essenciais são obrigatórias. As extras
    (``EXTRA_QUESTIONS``) são opcionais: ausentes recebem o padrão seguro de
    cada uma, e um valor enviado mas desconhecido é recusado antes de gravar.
    """
    payload = payload or {}
    if not is_first_run():
        return {
            "ok": False,
            "message": 'Configuração inicial já concluída. Use "Refazer configuração" nas definições.',
        }

    source = payload.get("answers") if isinstance(payload.get("answers"), dict) else payload
    answers: dict = {}
    missing: list = []
    invalid: dict = {}

    for question in QUESTIONS:
        raw = source.get(question["id"])
        if raw is None or raw == "":
            missing.append(question["id"])
            continue
        matched = _match_option(raw, question["options"])
        if matched is None:
            invalid[question["id"]] = raw
        else:
            answers[question["id"]] = matched

    if missing or invalid:
        return {
            "ok": False,
            "message": "Responda as três perguntas com opções válidas para continuar.",
            "missing": missing,
            "invalid": invalid,
        }

    # Perguntas extras são opcionais: ausentes usam o padrão seguro; enviadas
    # com valor desconhecido são recusadas antes de gravar qualquer coisa.
    extra_answers, extra_invalid = _resolve_extra_answers(source)
    if extra_invalid:
        return {
            "ok": False,
            "message": (
                "Algumas perguntas extras têm opções inválidas. "
                "Escolha uma das opções mostradas (ou deixe em branco para usar o padrão)."
            ),
            "invalid": extra_invalid,
        }

    for key, value in {**answers, **extra_answers}.items():
        _set("first_run_" + key, value)
    _set(KEY_DONE, True)
    _set(KEY_COMPLETED_AT, _now())

    mode = evaluate_super_low_end(persist=True)
    return {
        "ok": True,
        "message": "Tudo pronto! Suas preferências foram salvas.",
        "answers": answers,
        "extra_answers": extra_answers,
        "super_low_end": mode,
    }


def reset(payload=None) -> dict:
    """Reabre o assistente ("refazer configuração"), mantendo as respostas antigas como padrão.

    Devolve também ``more_questions``/``extra_defaults`` com as perguntas extras
    e as respostas anteriores delas (se houver).
    """
    _set(KEY_DONE, False)
    _set(KEY_COMPLETED_AT, None)
    return {
        "ok": True,
        "message": "Configuração inicial reaberta.",
        "first_run": True,
        "defaults": get_answers(),
        "questions": _questions_payload(),
        # Extras também voltam, com as respostas antigas como padrão.
        "extra_defaults": get_extra_answers(),
        "more_questions": _questions_payload(EXTRA_QUESTIONS),
    }


# ---------------------------------------------------------------------------
# Hardware real e modo SUPER LOW-END
# ---------------------------------------------------------------------------

def _windows_ram_gb():
    import ctypes

    class _MemoryStatusEx(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    status = _MemoryStatusEx()
    status.dwLength = ctypes.sizeof(_MemoryStatusEx)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None
    return round(status.ullTotalPhys / (1024 ** 3), 1)


def _linux_ram_gb():
    with open("/proc/meminfo", "r", encoding="utf-8") as handle:
        for line in handle:
            if line.startswith("MemTotal:"):
                kib = int(line.split()[1])
                return round(kib / (1024 ** 2), 1)
    return None


def _total_ram_gb():
    """RAM total em GB (dado real) ou ``None`` quando não é possível medir."""
    try:
        if sys.platform == "win32":
            return _windows_ram_gb()
        if sys.platform.startswith("linux"):
            return _linux_ram_gb()
    except Exception:
        pass
    return None


def assess_hardware(ram_gb, threads) -> dict:
    """Aplica a regra do SUPER LOW-END: ≤ 4 GB de RAM ou ≤ 2 threads."""
    reasons = []
    if ram_gb is not None and ram_gb <= LOW_END_RAM_LIMIT_GB:
        reasons.append(f"RAM total de {ram_gb:g} GB (limite: {LOW_END_RAM_LIMIT_GB} GB)")
    if threads is not None and threads <= LOW_END_THREAD_LIMIT:
        reasons.append(f"CPU com {threads} thread(s) (limite: {LOW_END_THREAD_LIMIT})")
    return {
        "ram_gb": ram_gb,
        "threads": threads,
        "low_end": bool(reasons),
        "reasons": reasons,
    }


def detect_machine() -> dict:
    """Detecta marca e modelo do computador (WMI no Windows). Nada é inventado."""
    machine = {"brand": None, "model": None, "display": "Não disponível"}
    try:
        if sys.platform == "win32":
            ps = ("Get-CimInstance Win32_ComputerSystem | "
                  "Select-Object Manufacturer, Model | ConvertTo-Json -Compress")
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps],
                capture_output=True, text=True, timeout=20,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if out.returncode == 0 and out.stdout.strip():
                data = json.loads(out.stdout)
                machine["brand"] = (data.get("Manufacturer") or "").strip() or None
                machine["model"] = (data.get("Model") or "").strip() or None
                partes = [p for p in (machine["brand"], machine["model"]) if p]
                if partes:
                    machine["display"] = " ".join(partes)
    except Exception:
        pass
    return machine


def detect_hardware() -> dict:
    """Lê RAM e threads reais do computador (sem valores inventados)."""
    hardware = assess_hardware(_total_ram_gb(), os.cpu_count())
    hardware["ram_display"] = (
        f"{hardware['ram_gb']:g} GB" if hardware["ram_gb"] is not None else "Não disponível"
    )
    hardware["threads_display"] = (
        hardware["threads"] if hardware["threads"] is not None else "Não disponível"
    )
    return hardware


def _edition_hint(hardware: dict) -> dict:
    """Dica simples: PC fraco ganha o modo leve (já aplicado pelo SUPER LOW-END)."""
    if hardware.get("low_end"):
        return {"leve": True,
                "message": ("Seu computador tem pouca memória ou poucos núcleos. "
                            "O modo leve (Super Low-End) já é ativado para deixar tudo mais rápido.")}
    return {"leve": False,
            "message": "Seu computador aguenta todos os recursos do app."}


def evaluate_super_low_end(hardware: dict | None = None, persist: bool = True) -> dict:
    """Resolve o modo SUPER LOW-END (automático ou escolha manual) e salva.

    Regra: hardware fraco ativa o modo automaticamente; uma escolha manual do
    usuário sempre prevalece (inclusive para desligar em hardware fraco).
    """
    info = hardware or detect_hardware()
    if "low_end" not in info:
        info = assess_hardware(info.get("ram_gb"), info.get("threads"))

    enabled = _as_bool(_get(KEY_SUPER_LOW_END, False), False)
    source = _get(KEY_SUPER_SOURCE, "auto") or "auto"

    if source != "manual":
        enabled, source = bool(info["low_end"]), "auto"

    if persist:
        _set(KEY_SUPER_LOW_END, enabled)
        _set(KEY_SUPER_SOURCE, source)

    return {
        "enabled": enabled,
        "source": source,
        "auto_recommended": bool(info["low_end"]),
        "hardware": info,
    }


def set_super_low_end(enabled: bool) -> dict:
    """Ativação/desativação manual do modo SUPER LOW-END."""
    enabled = bool(enabled)
    _set(KEY_SUPER_LOW_END, enabled)
    _set(KEY_SUPER_SOURCE, "manual")
    mode = evaluate_super_low_end(persist=False)
    mode["ok"] = True
    mode["message"] = (
        "Modo SUPER LOW-END ativado manualmente."
        if enabled
        else "Modo SUPER LOW-END desativado manualmente."
    )
    return mode


def super_low_end(payload=None) -> dict:
    """Rota do modo SUPER LOW-END.

    ``{"enabled": bool}`` ativa/desativa manualmente; payload vazio devolve o
    controle ao modo automático e reaplica a recomendação do hardware.
    """
    payload = payload or {}
    if "enabled" in payload:
        return set_super_low_end(_as_bool(payload.get("enabled")))
    _set(KEY_SUPER_SOURCE, "auto")
    mode = evaluate_super_low_end(persist=True)
    mode["ok"] = True
    mode["message"] = (
        "Modo SUPER LOW-END ativado." if mode["enabled"] else "Modo SUPER LOW-END desativado."
    )
    return mode


# ---------------------------------------------------------------------------
# Exportar / importar configurações
# ---------------------------------------------------------------------------

def export_settings(payload=None) -> dict:
    """Exporta as configurações deste módulo como JSON reutilizável."""
    return {
        "ok": True,
        "version": EXPORT_VERSION,
        "exported_at": _now(),
        "settings": {
            "first_run_done": not is_first_run(),
            "completed_at": _get(KEY_COMPLETED_AT, None),
            "answers": get_answers(),
            "extra_answers": get_extra_answers(),
            "super_low_end": _as_bool(_get(KEY_SUPER_LOW_END, False), False),
            "super_low_end_source": _get(KEY_SUPER_SOURCE, "auto") or "auto",
        },
    }


def import_settings(payload=None) -> dict:
    """Importa um JSON gerado por :func:`export_settings` (ou o bloco ``settings``)."""
    payload = payload or {}
    data = payload.get("settings", payload) if isinstance(payload, dict) else None
    if not isinstance(data, dict):
        return {"ok": False, "message": "Formato de configuração inválido."}

    answers_source = data.get("answers") if isinstance(data.get("answers"), dict) else data
    applied: dict = {}
    for question in QUESTIONS:
        raw = answers_source.get(question["id"])
        if raw is None:
            continue
        matched = _match_option(raw, question["options"])
        if matched is not None:
            _set("first_run_" + question["id"], matched)
            applied[question["id"]] = matched

    # Extras: usa o bloco próprio quando existir; ausentes mantêm o valor atual.
    extras_source = (
        data.get("extra_answers")
        if isinstance(data.get("extra_answers"), dict)
        else answers_source
    )
    for question in EXTRA_QUESTIONS:
        raw = extras_source.get(question["id"])
        if raw is None:
            continue
        matched = _match_option(raw, question["options"])
        if matched is not None:
            _set("first_run_" + question["id"], matched)
            applied[question["id"]] = matched

    if "super_low_end" in data:
        value = _as_bool(data.get("super_low_end"), False)
        _set(KEY_SUPER_LOW_END, value)
        _set(KEY_SUPER_SOURCE, "manual")
        applied["super_low_end"] = value

    answered_all = all(question["id"] in applied for question in QUESTIONS)
    if "first_run_done" in data:
        _set(KEY_DONE, _as_bool(data.get("first_run_done"), answered_all))
    elif answered_all:
        _set(KEY_DONE, True)

    if not applied and "first_run_done" not in data:
        return {"ok": False, "message": "Nenhuma configuração reconhecida no arquivo."}

    return {"ok": True, "message": "Configurações importadas.", "applied": applied}


# ---------------------------------------------------------------------------
# Rotas
# ---------------------------------------------------------------------------

def routes() -> dict:
    """Contrato do roteador: ``{"/api/<nome>": callable}``."""
    return {
        "/api/first_run/status": status,
        "/api/first_run/complete": complete,
        "/api/first_run/reset": reset,
        "/api/first_run/super_low_end": super_low_end,
        "/api/first_run/export": export_settings,
        "/api/first_run/import": import_settings,
    }
