"""Edições (planos) do Carbon Pulse.

O aplicativo tem uma edição gratuita e quatro painéis pagos. Este módulo
guarda os recursos de cada edição, lê e grava a edição ativa no banco
(``src/core/db.py``) e expõe as rotas usadas pela página "Planos e Edições"
(``ui/pages/edition.js``).

As contagens de otimizações dos painéis pagos são as divulgadas no site do
projeto (``site/conteudo/24-planos-e-produtos.html``): Básico 50, Super 85,
Extreme Premium 140 e Supreme Carbon 200. Nenhum preço é definido aqui: a
compra e a ativação dos painéis pagos serão feitas pela loja oficial.

Rotas:
    GET  /api/edition      -> edition_info
    POST /api/edition_set  -> edition_set

Nesta versão a troca de edição só é aceita com a chave de desenvolvimento
``DEV`` -- é um atalho de teste, não a ativação real da loja.
"""
from __future__ import annotations

import hashlib
import json
import unicodedata
import urllib.request
from datetime import datetime

from . import db

DEFAULT_EDITION = "gratis"
EDITION_SETTING = "edition"
DEV_KEY = "DEV"

#: Onde ficam as chaves validas (arquivo keys.json publicado com o site).
KEY_URL_SETTING = "key_server_url"
DEFAULT_KEY_URL = "https://bright-starship-5eda9a.netlify.app/assets/keys.json"
#: Endereco alternativo (usado quando o oficial ainda nao foi publicado).
FALLBACK_KEY_URL = "https://files.catbox.moe/inb71k.json"
KEY_TIMEOUT = 10

#: Catálogo de recursos: id estável -> rótulo curto + explicação em PT-BR simples.
FEATURES = {
    "hardware": {
        "label": "Hardware e diagnóstico",
        "description": "Mostra processador, placa de vídeo, memória e outros dados reais do computador.",
    },
    "memoria_ram": {
        "label": "Memória RAM",
        "description": "Limpa processos que não estão usando a RAM e mostra quanto foi liberado.",
    },
    "armazenamento": {
        "label": "Armazenamento",
        "description": "Limpa arquivos temporários e caches com segurança e mostra o espaço liberado.",
    },
    "inicializacao": {
        "label": "Inicialização",
        "description": "Controla os programas que abrem junto com o Windows.",
    },
    "configuracoes": {
        "label": "Configurações",
        "description": "Ajustes do aplicativo: tema, idioma, aparência, notificações e modo econômico.",
    },
    "otimizador": {
        "label": "Otimizador",
        "description": "Aplica ajustes de desempenho no Windows com prévia, histórico e desfazer.",
    },
    "rede": {
        "label": "Rede e internet",
        "description": "Diagnostica a conexão, limpa o cache de DNS e mede a velocidade.",
    },
    "energia": {
        "label": "Energia e bateria",
        "description": "Mostra a saúde da bateria e alterna entre economia e máximo desempenho.",
    },
    "jogos": {
        "label": "Jogos",
        "description": "Ajustes seguros para jogos e prioridade para o jogo em execução.",
    },
    "temperatura": {
        "label": "Temperatura",
        "description": "Acompanha a temperatura da CPU e da GPU em tempo real.",
    },
    "resgate": {
        "label": "Resgate",
        "description": "Cria pontos de restauração e reverte alterações feitas pelo aplicativo.",
    },
    "driver_center": {
        "label": "Driver Center",
        "description": "Identifica os drivers instalados e indica a atualização certa do fabricante.",
    },
    "relatorios": {
        "label": "Relatórios",
        "description": "Exporta um relatório completo da saúde do computador.",
    },
}

#: Recursos que a edição gratuita já inclui.
_BASE_FEATURES = ("hardware", "memoria_ram", "armazenamento", "inicializacao", "configuracoes")

#: Edições na ordem de exibição: grátis primeiro, depois os quatro painéis pagos.
#: Cada painel inclui todos os recursos do anterior (lista explícita, sem magia).
EDITIONS = {
    "gratis": {
        "name": "Grátis",
        "summary": "O essencial para manter o PC limpo e organizado.",
        "features": _BASE_FEATURES,
    },
    "basico": {
        "name": "Básico",
        "summary": "Adiciona o otimizador de desempenho.",
        "features": _BASE_FEATURES + ("otimizador",),
    },
    "super": {
        "name": "Super",
        "summary": "Adiciona rede, energia e bateria.",
        "features": _BASE_FEATURES + ("otimizador", "rede", "energia"),
    },
    "extreme": {
        "name": "Extreme Premium",
        "summary": "Adiciona ajustes para jogos e monitoramento de temperatura.",
        "features": _BASE_FEATURES + ("otimizador", "rede", "energia", "jogos", "temperatura"),
    },
    "supreme": {
        "name": "Supreme Carbon",
        "summary": "Adiciona resgate, Driver Center e relatórios.",
        "features": _BASE_FEATURES
        + ("otimizador", "rede", "energia", "jogos", "temperatura", "resgate", "driver_center", "relatorios"),
    },
}

#: Limites por edição. ``max_optimizations`` é a contagem divulgada no site;
#: a edição grátis não inclui o otimizador, por isso o limite é 0.
LIMITS = {
    "gratis": {"max_optimizations": 0},
    "basico": {"max_optimizations": 50},
    "super": {"max_optimizations": 85},
    "extreme": {"max_optimizations": 140},
    "supreme": {"max_optimizations": 200},
}

ACTIVATION_NOTE = (
    "A chave do painel e conferida online na lista oficial do Carbon Pulse. "
    "Pode colar com ou sem hifen."
)


def _normalize(value) -> str:
    """Deixa o nome da edição em minúsculas, sem acentos e sem espaços sobrando."""
    text = str(value or "").strip().lower()
    text = unicodedata.normalize("NFD", text)
    return "".join(char for char in text if unicodedata.category(char) != "Mn")


def _normalize_key(value) -> str:
    """Chave em MAIUSCULAS, sem espacos e sem hifens (aceita colada de qualquer jeito)."""
    return str(value or "").strip().upper().replace(" ", "").replace("-", "")


def _diag(mensagem: str) -> None:
    """Registra uma linha de diagnostico da ativacao (nunca quebra o app)."""
    try:
        from . import paths

        arquivo = paths.BASE / "data" / "ativacao.log"
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        with open(arquivo, "a", encoding="utf-8") as f:
            f.write(f"{datetime.now().isoformat(timespec='seconds')} {mensagem}\n")
    except Exception:
        pass


def _hash_key(value) -> str:
    """Impressao digital (SHA-256) da chave normalizada.

    E isso que fica publico no site: o hash, nunca a chave.
    """
    return hashlib.sha256(_normalize_key(value).encode("utf-8")).hexdigest()


def _fetch_keys_via_powershell(url: str) -> dict[str, str]:
    """Plano B: baixa a lista usando o PowerShell (funciona no app compilado)."""
    import subprocess

    script = (
        "$ProgressPreference='SilentlyContinue';"
        f"(Invoke-WebRequest -Uri '{url}' -UseBasicParsing -TimeoutSec 20).Content"
    )
    saida = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
        capture_output=True, text=True, timeout=40,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if saida.returncode != 0 or not saida.stdout.strip():
        raise RuntimeError((saida.stderr or "powershell falhou").strip()[:200])
    dados = json.loads(saida.stdout.encode("utf-8", "ignore").decode("utf-8-sig"))
    chaves = dados.get("hashes") if isinstance(dados, dict) else None
    if not isinstance(chaves, dict):
        raise ValueError("formato invalido da lista de chaves")
    return {str(k).strip().lower(): str(v).lower() for k, v in chaves.items()}


def _fetch_keys() -> dict[str, str]:
    """Baixa a lista online de hashes (hash -> edicao).

    Tenta o endereco configurado e, se falhar, o alternativo; cada um com
    urllib (2 tentativas) e, por fim, PowerShell como plano B. Levanta
    excecao quando nada responde: quem chamou decide a mensagem.
    """
    urls = [db.get_setting(KEY_URL_SETTING, DEFAULT_KEY_URL) or DEFAULT_KEY_URL]
    if FALLBACK_KEY_URL not in urls:
        urls.append(FALLBACK_KEY_URL)
    _diag("tentando urls: " + " | ".join(urls))
    ultimo_erro = None
    for url in urls:
        for _tentativa in range(2):
            try:
                pedido = urllib.request.Request(
                    url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) CarbonPulse/0.2"})
                with urllib.request.urlopen(pedido, timeout=KEY_TIMEOUT) as resposta:
                    dados = json.loads(resposta.read().decode("utf-8-sig"))
                chaves = dados.get("hashes") if isinstance(dados, dict) else None
                if isinstance(chaves, dict):
                    _diag(f"urllib OK {url} -> {len(chaves)} hashes")
                    return {str(k).strip().lower(): str(v).lower() for k, v in chaves.items()}
                ultimo_erro = ValueError("formato invalido da lista de chaves")
                _diag(f"formato invalido em {url}")
            except Exception as erro:
                ultimo_erro = erro
                _diag(f"urllib falha {url}: {type(erro).__name__}: {erro}")
        try:
            resultado = _fetch_keys_via_powershell(url)
            _diag(f"powershell OK {url} -> {len(resultado)} hashes")
            return resultado
        except Exception as erro:
            ultimo_erro = erro
            _diag(f"powershell falha {url}: {type(erro).__name__}: {erro}")
    raise ultimo_erro or ValueError("lista de chaves indisponivel")
    """Ids das edições na ordem de exibição (grátis primeiro)."""
def edition_ids() -> tuple[str, ...]:
    """Ids das edições na ordem de exibição (grátis primeiro)."""
    return tuple(EDITIONS)


def _edition_from_bundle() -> tuple[str | None, float]:
    """Edicao embutida pelo instalador e quando o arquivo foi escrito.

    O instalador grava ``edition.txt`` ao lado do app com o plano escolhido
    na instalacao (gratis, basico, super, extreme ou supreme).
    """
    try:
        from . import paths

        arquivo = paths.BASE / "edition.txt"
        if arquivo.is_file():
            return arquivo.read_text(encoding="utf-8").strip(), arquivo.stat().st_mtime
    except Exception:
        pass
    return None, 0.0


def get_edition() -> str:
    """Edição ativa: banco primeiro; instalador novo vence UMA vez.

    O instalador grava ``edition.txt`` ao lado do app. Ele é aplicado apenas
    quando o conteúdo é novo (marcador no banco), nunca por cima de uma
    escolha feita depois dentro do app. Um valor desconhecido não quebra
    nada: cai na edição grátis.
    """
    stored = db.get_setting(EDITION_SETTING, None)
    bundle, bundle_marker = _edition_from_bundle()
    bundle_name = _normalize(bundle)
    if bundle_name in EDITIONS:
        aplicado = db.get_setting("edition_bundle_applied", None)
        if str(bundle_marker) != str(aplicado):
            db.set_setting(EDITION_SETTING, bundle_name)
            db.set_setting("edition_bundle_applied", str(bundle_marker))
            stored = bundle_name
    if stored is None:
        stored = bundle_name or DEFAULT_EDITION
    name = _normalize(stored)
    return name if name in EDITIONS else DEFAULT_EDITION


def set_edition(name: str) -> dict:
    """Valida e grava a edição ativa, registrando a mudança no histórico.

    Devolve ``{"ok": bool, "message": str, ...}``. Edição desconhecida é
    recusada sem alterar nada.
    """
    edition = _normalize(name)
    if edition not in EDITIONS:
        return {
            "ok": False,
            "message": (
                "Edição desconhecida. Use Grátis, Básico, Super, "
                "Extreme Premium ou Supreme Carbon."
            ),
        }

    previous = get_edition()
    db.set_setting(EDITION_SETTING, edition)
    if previous == edition:
        detail = f"Edição {EDITIONS[edition]['name']} reativada (já estava ativa)."
        message = f"Sucesso! O plano {EDITIONS[edition]['name']} já está ativo."
    else:
        detail = f"Edição alterada de {EDITIONS[previous]['name']} para {EDITIONS[edition]['name']}."
        message = f"Sucesso! A chave foi aceita e o plano {EDITIONS[edition]['name']} está ativo. Tudo desbloqueado!"
    db.add_history("edicao", detail, None, "ok")
    return {
        "ok": True,
        "message": message,
        "edition": edition,
        "previous": previous,
    }


def edition_allows(feature: str, edition: str | None = None) -> bool:
    """Diz se a edição (a ativa por padrão) inclui o recurso indicado.

    ``feature`` é o id do catálogo (ex.: ``"otimizador"``). Recurso ou edição
    desconhecidos devolvem ``False`` em vez de erro.
    """
    name = _normalize(edition) if edition else get_edition()
    if name not in EDITIONS:
        name = DEFAULT_EDITION
    return feature in EDITIONS[name]["features"]


def limits_for(name: str | None = None) -> dict:
    """Limites da edição informada (ou da ativa).

    Hoje o único limite é ``max_optimizations``. Edição desconhecida cai na
    grátis, de propósito: melhor negar demais do que liberar sem ter direito.
    """
    edition = _normalize(name) if name else get_edition()
    if edition not in EDITIONS:
        edition = DEFAULT_EDITION
    return dict(LIMITS[edition])


def _feature_payload(feature_id: str) -> dict:
    """Recurso pronto para a interface (id + rótulo + explicação)."""
    data = FEATURES[feature_id]
    return {"id": feature_id, "label": data["label"], "description": data["description"]}


def edition_info(payload: dict | None = None) -> dict:
    """Edição atual + todas as edições com seus recursos (GET /api/edition)."""
    current = get_edition()
    return {
        "ok": True,
        "edition": current,
        "edition_name": EDITIONS[current]["name"],
        "limits": limits_for(current),
        "editions": [
            {
                "id": edition,
                "name": data["name"],
                "summary": data["summary"],
                "free": edition == DEFAULT_EDITION,
                "current": edition == current,
                "features": [_feature_payload(feature) for feature in data["features"]],
                "limits": dict(LIMITS[edition]),
            }
            for edition, data in EDITIONS.items()
        ],
        "activation_note": ACTIVATION_NOTE,
    }


def edition_set(payload: dict | None = None) -> dict:
    """Troca a edição ativa (POST /api/edition_set).

    Exige ``{"edition": "...", "key": "..."}``. Por enquanto só aceita a
    chave de desenvolvimento: a ativação real dos painéis pagos será feita
    pela loja oficial. Tentativas recusadas ficam registradas no histórico.
    """
    payload = payload or {}
    edition = _normalize(payload.get("edition"))
    key = str(payload.get("key") or "").strip()

    if not edition:
        return {"ok": False, "message": "Informe a edição desejada."}
    if edition not in EDITIONS:
        return {
            "ok": False,
            "message": (
                "Edição desconhecida. Use Grátis, Básico, Super, "
                "Extreme Premium ou Supreme Carbon."
            ),
        }
    chave = _normalize_key(key)
    _diag(f"recebido: bruta='{str(key)[:10]}...' tam={len(str(key))} | normalizada='{chave[:10]}...' tam={len(chave)}")
    if chave != DEV_KEY:
        try:
            chaves = _fetch_keys()
        except Exception:
            db.add_history(
                "edicao",
                f"Ativacao de {EDITIONS[edition]['name']} nao conferida: sem internet ou servidor fora do ar.",
                None, "erro")
            return {
                "ok": False,
                "message": "Sem internet para conferir a chave. Conecte-se e tente de novo.",
                "edition": get_edition(),
            }
        dono = chaves.get(_hash_key(chave))
        _diag(f"chave {_hash_key(chave)[:12]}... dono={dono}")
        if dono is None:
            db.add_history(
                "edicao",
                f"Tentativa de ativar {EDITIONS[edition]['name']} recusada: chave desconhecida.",
                None, "erro")
            return {
                "ok": False,
                "message": "Chave invalida. Confira se digitou certinho.",
                "edition": get_edition(),
            }
        if dono in EDITIONS:
            # a chave manda: ativa o plano dela, mesmo se outro estiver selecionado
            edition = dono

    return set_edition(edition)


def routes() -> dict:
    """Contrato do roteador: ``{"/api/<nome>": callable}``."""
    return {
        "/api/edition": edition_info,
        "/api/edition_set": edition_set,
    }
