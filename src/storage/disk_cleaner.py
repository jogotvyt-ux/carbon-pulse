"""Limpeza de disco do Carbon Pulse (A5, Windows).

O que este módulo faz
--------------------
- Analisa, SEM apagar nada, as principais fontes de espaço recuperável:
  temporários do usuário (%TEMP%) e do Windows, miniaturas do Explorer,
  Lixeira, logs antigos, relatórios de erro, caches de navegadores, caches
  de aplicativos, temporários de instalação e o cache removível do Windows
  Update.
- Cada categoria devolve MB ocupados, número de arquivos, MB recuperáveis e
  o risco da limpeza (``baixo``, ``medio`` ou ``alto``).
- ``limpar(categorias, confirm=True)`` mostra uma PRÉVIA (dry-run) por padrão
  e só apaga quando ``confirm=True`` é passado explicitamente.

Regras de segurança
-------------------
- NUNCA apaga Documentos, Fotos, Vídeos, Downloads (nem Música/Desktop).
- Só apaga arquivos DENTRO das pastas de cache de cada categoria; links,
  junções e caminhos que escapam da raiz são recusados.
- Arquivos em uso por outro processo são ignorados e reportados.
- A limpeza real é registrada no histórico (SQLite) quando o núcleo do
  projeto está disponível; arquivos de cache não têm "Desfazer".

Dependências
------------
``src/core/paths.py``, ``src/core/db.py`` e ``src/core/history.py`` (A1)
quando existem. Só stdlib + ctypes (APIs documentadas do Windows).

Rotas HTTP (CONTRACT.md: GET sem argumento, POST com payload)
------------------------------------------------------------
- GET  ``/api/storage_categories`` -> :func:`storage_categories`
- POST ``/api/storage_analyze``    -> :func:`storage_analyze`
- POST ``/api/storage_clean``      -> :func:`storage_clean`
"""
from __future__ import annotations

import ctypes
import fnmatch
import importlib
import json
import os
import stat
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable

MODULE_VERSION = "0.1"
IS_WINDOWS = os.name == "nt"

MB = 1024 * 1024
_MAX_ARQUIVOS_PADRAO = 200_000
_IDADE_LOG_DIAS = 30

# ---------------------------------------------------------------------------
# Dependências do A1 (paths/db/history) com fallback silencioso
# ---------------------------------------------------------------------------


def _import_core(name: str):
    """Importa ``src.core.<name>`` ou ``core.<name>`` se algum existir."""
    for candidato in (f"src.core.{name}", f"core.{name}"):
        try:
            return importlib.import_module(candidato)
        except Exception:
            continue
    return None


_db = _import_core("db")
_history = _import_core("history")

# ---------------------------------------------------------------------------
# Constantes de segurança
# ---------------------------------------------------------------------------

# Nomes de pasta que a limpeza NUNCA pode tocar (comparação sem caixa).
NOMES_PROTEGIDOS = frozenset(
    {
        "documents",
        "documentos",
        "fotos",
        "photos",
        "pictures",
        "imagens",
        "videos",
        "vídeos",
        "downloads",
        "desktop",
        "área de trabalho",
        "area de trabalho",
        "music",
        "música",
        "musicas",
        "músicas",
    }
)

# Padrões de nomes típicos de instaladores deixados em pastas temporárias.
PADROES_INSTALACAO = (
    "msi*.log",
    "*.msi",
    "*.msp",
    "*.mst",
    "setup*.log",
    "*install*.log",
    "dd_*.log",
    "dd_*.tmp",
    "nsw*.tmp",
)


# ---------------------------------------------------------------------------
# Utilidades gerais
# ---------------------------------------------------------------------------


def _mb(bytes_value: int | float) -> float:
    """Converte bytes em MB com duas casas decimais."""
    return round(float(bytes_value) / MB, 2)


def _agora_iso() -> str:
    """Data/hora local em ISO 8601 (segundos)."""
    return datetime.now().isoformat(timespec="seconds")


def is_admin() -> bool:
    """True quando o processo está elevado (administrador)."""
    if not IS_WINDOWS:
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _junction(caminho: str | Path) -> bool:
    """True para links simbólicos e junções (não devem ser seguidos)."""
    try:
        if os.path.islink(caminho):
            return True
        isjunction = getattr(os.path, "isjunction", None)
        return bool(isjunction(caminho)) if isjunction else False
    except OSError:
        return True


def _casa(nome: str, padroes: Iterable[str]) -> bool:
    """Compara o nome do arquivo com padrões glob, sem diferenciar caixa."""
    alvo = nome.casefold()
    return any(fnmatch.fnmatchcase(alvo, padrao.casefold()) for padrao in padroes)


def _ambiente() -> dict[str, Path]:
    """Pastas reais do sistema, lidas das variáveis de ambiente."""
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    local = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
    roaming = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
    temp = Path(os.environ.get("TEMP") or local / "Temp")
    windir = Path(os.environ.get("WINDIR") or r"C:\Windows")
    programdata = Path(os.environ.get("PROGRAMDATA") or r"C:\ProgramData")
    return {
        "home": home,
        "local": local,
        "roaming": roaming,
        "temp": temp,
        "windir": windir,
        "programdata": programdata,
    }


def _normal(caminho: str | Path) -> str:
    """Caminho absoluto e normalizado (resolve links para a checagem)."""
    return os.path.normcase(os.path.realpath(str(caminho)))


def _dentro(caminho: str | Path, base: str | Path) -> bool:
    """True quando ``caminho`` está contido em ``base`` (após resolver links)."""
    try:
        alvo, raiz = _normal(caminho), _normal(base)
        return os.path.commonpath([alvo, raiz]) == raiz
    except (ValueError, OSError):
        return False


def _protegido(caminho: str | Path) -> bool:
    """True quando o caminho pertence a uma pasta pessoal protegida."""
    try:
        partes = Path(os.path.realpath(str(caminho))).parts
    except OSError:
        partes = Path(str(caminho)).parts
    return any(parte.casefold().strip() in NOMES_PROTEGIDOS for parte in partes)


# ---------------------------------------------------------------------------
# Varredura de diretórios
# ---------------------------------------------------------------------------


class _Contagem:
    """Acumuladores de uma varredura (bytes, arquivos, exemplos, erros)."""

    __slots__ = ("bytes", "arquivos", "ignorados", "exemplos", "truncado")

    def __init__(self) -> None:
        self.bytes = 0
        self.arquivos = 0
        self.ignorados = 0
        self.exemplos: list[str] = []
        self.truncado = False


def _percorrer(
    base: str | Path,
    *,
    padroes: Iterable[str] | None = None,
    excluir: Iterable[str] | None = None,
    idade_min_dias: float = 0,
    max_arquivos: int = _MAX_ARQUIVOS_PADRAO,
    ao_arquivo: Callable[[str, os.stat_result], None] | None = None,
) -> _Contagem:
    """Percorre ``base`` somando arquivos regulares que casam com os filtros.

    ``ao_arquivo`` recebe cada arquivo aceito (usado pela limpeza para apagar).
    Links/junções não são seguidos, erros de acesso são contados e um limite
    de arquivos evita varreduras sem fim.
    """
    contagem = _Contagem()
    base = Path(base)
    try:
        if not base.is_dir():
            return contagem
    except OSError:
        return contagem

    agora = time.time()

    def _erro(_exc: OSError) -> None:
        contagem.ignorados += 1

    for raiz, dirs, arquivos in os.walk(
        str(base), topdown=True, followlinks=False, onerror=_erro
    ):
        dirs[:] = [d for d in dirs if not _junction(os.path.join(raiz, d))]
        for nome in arquivos:
            caminho = os.path.join(raiz, nome)
            try:
                st = os.stat(caminho, follow_symlinks=False)
            except OSError:
                contagem.ignorados += 1
                continue
            if not stat.S_ISREG(st.st_mode):
                continue
            if idade_min_dias and (agora - st.st_mtime) < idade_min_dias * 86400:
                continue
            if padroes and not _casa(nome, padroes):
                continue
            if excluir and _casa(nome, excluir):
                continue
            contagem.bytes += st.st_size
            contagem.arquivos += 1
            if len(contagem.exemplos) < 8:
                contagem.exemplos.append(caminho)
            if ao_arquivo is not None:
                ao_arquivo(caminho, st)
            if contagem.arquivos >= max_arquivos:
                contagem.truncado = True
                return contagem
    return contagem


# ---------------------------------------------------------------------------
# Categorias de limpeza (pastas reais do sistema)
# ---------------------------------------------------------------------------


def _expandir(alvo: dict) -> list[Path]:
    """Resolve um alvo em pastas existentes (aceita um glob, ex. ``*/Cache``)."""
    base = Path(alvo["base"])
    padrao = alvo.get("glob")
    if not padrao:
        try:
            return [base] if base.is_dir() else []
        except OSError:
            return []
    try:
        return sorted(
            p for p in base.glob(padrao) if p.is_dir() and not _junction(p)
        )
    except OSError:
        return []


def _categorias(roots: dict | None = None) -> dict[str, dict]:
    """Monta a especificação das categorias (nomes, risco, pastas-alvo).

    ``roots`` substitui as pastas de uma categoria (usado pelos testes e por
    cenários personalizados); o resto continua igual.
    """
    env = _ambiente()
    temp = env["temp"]
    windir = env["windir"]
    local = env["local"]
    roaming = env["roaming"]
    programdata = env["programdata"]

    chrome = local / "Google" / "Chrome" / "User Data"
    edge = local / "Microsoft" / "Edge" / "User Data"
    brave = local / "BraveSoftware" / "Brave-Browser" / "User Data"
    firefox = local / "Mozilla" / "Firefox" / "Profiles"
    discord = roaming / "discord"

    def alvo(base: str | Path, **extra) -> dict:
        dados = {"base": Path(base)}
        dados.update(extra)
        return dados

    caches_navegador: list[dict] = []
    for perfil in (chrome, edge, brave, firefox):
        for padrao in ("*/Cache", "*/Code Cache", "*/GPUCache", "*/cache2"):
            caches_navegador.append(alvo(perfil, glob=padrao))

    categorias = {
        "temp_usuario": {
            "nome": "Temporários do usuário",
            "descricao": "Arquivos temporários em %TEMP% do usuário.",
            "risco": "baixo",
            "admin": False,
            "alvos": [alvo(temp, excluir=PADROES_INSTALACAO)],
        },
        "temp_windows": {
            "nome": "Temporários do Windows",
            "descricao": "Arquivos temporários de C:\\Windows\\Temp.",
            "risco": "baixo",
            "admin": True,
            "alvos": [alvo(windir / "Temp", excluir=PADROES_INSTALACAO)],
        },
        "miniaturas": {
            "nome": "Miniaturas do Explorer",
            "descricao": "Cache de miniaturas (thumbcache) do Windows Explorer.",
            "risco": "baixo",
            "admin": False,
            "alvos": [
                alvo(
                    local / "Microsoft" / "Windows" / "Explorer",
                    padroes=("thumbcache_*.db",),
                )
            ],
        },
        "lixeira": {
            "nome": "Lixeira",
            "descricao": "Itens na Lixeira do Windows (esvaziar é irreversível).",
            "risco": "alto",
            "admin": False,
            "tipo": "lixeira",
            "alvos": [],
        },
        "logs_antigos": {
            "nome": "Logs antigos do Windows",
            "descricao": f"Logs do Windows com mais de {_IDADE_LOG_DIAS} dias.",
            "risco": "medio",
            "admin": True,
            "alvos": [
                alvo(windir / "Logs", idade_min_dias=_IDADE_LOG_DIAS),
                alvo(windir / "Panther", idade_min_dias=_IDADE_LOG_DIAS),
                alvo(
                    windir / "System32" / "LogFiles" / "CBS",
                    idade_min_dias=_IDADE_LOG_DIAS,
                ),
            ],
        },
        "relatorios_erro": {
            "nome": "Relatórios de erro",
            "descricao": "Relatórios do Windows Error Reporting e dumps de falha.",
            "risco": "medio",
            "admin": False,
            "alvos": [
                alvo(local / "Microsoft" / "Windows" / "WER"),
                alvo(programdata / "Microsoft" / "Windows" / "WER"),
                alvo(local / "CrashDumps"),
                alvo(windir / "Minidump"),
            ],
        },
        "caches_navegadores": {
            "nome": "Caches de navegadores",
            "descricao": "Cache de Chrome, Edge, Brave e Firefox (sem tocar nos perfis).",
            "risco": "baixo",
            "admin": False,
            "alvos": caches_navegador,
        },
        "caches_apps": {
            "nome": "Caches de aplicativos",
            "descricao": "Caches de apps e de ferramentas de desenvolvimento.",
            "risco": "baixo",
            "admin": False,
            "alvos": [
                alvo(local / "Microsoft" / "Windows" / "INetCache"),
                alvo(local / "pip" / "Cache"),
                alvo(local / "npm-cache"),
                alvo(local / "uv" / "cache"),
                alvo(discord / "Cache"),
                alvo(discord / "Code Cache"),
                alvo(discord / "GPUCache"),
            ],
        },
        "temporarios_instalacao": {
            "nome": "Temporários de instalação",
            "descricao": "Restos de instaladores (MSI, logs de setup) em pastas temporárias.",
            "risco": "baixo",
            "admin": False,
            "alvos": [
                alvo(temp, padroes=PADROES_INSTALACAO),
                alvo(windir / "Temp", padroes=PADROES_INSTALACAO),
            ],
        },
        "windows_update": {
            "nome": "Cache do Windows Update",
            "descricao": "Downloads de atualização removíveis (são baixados de novo).",
            "risco": "medio",
            "admin": True,
            "alvos": [alvo(windir / "SoftwareDistribution" / "Download")],
        },
    }

    if roots:
        for cid, bases in roots.items():
            if cid not in categorias:
                continue
            if isinstance(bases, (str, Path)):
                bases = [bases]
            categorias[cid]["alvos"] = [alvo(b) for b in bases]
            if cid == "lixeira":
                # Com raiz de teste, a Lixeira é tratada como uma pasta comum.
                categorias[cid]["tipo"] = "arquivos"
    return categorias


def _selecionar(cats: dict[str, dict], categorias) -> tuple[list[str], str | None]:
    """Valida a lista de categorias pedida (None = todas, na ordem do mapa)."""
    if not categorias:
        return list(cats), None
    if isinstance(categorias, str):
        categorias = [categorias]
    ids: list[str] = []
    for cid in categorias:
        cid = str(cid)
        if cid not in cats:
            return [], f"Categoria desconhecida: {cid}. Válidas: {', '.join(cats)}"
        if cid not in ids:
            ids.append(cid)
    if not ids:
        return [], "Nenhuma categoria selecionada."
    return ids, None


# ---------------------------------------------------------------------------
# Lixeira (APIs documentadas: SHQueryRecycleBinW / SHEmptyRecycleBinW)
# ---------------------------------------------------------------------------


class _SHQUERYRBINFO(ctypes.Structure):
    """Estrutura de ``SHQueryRecycleBinW`` (shell32)."""

    _fields_ = [
        ("cbSize", ctypes.c_ulong),
        ("i64Size", ctypes.c_longlong),
        ("i64NumItems", ctypes.c_longlong),
    ]


def _info_lixeira() -> tuple[int, int] | None:
    """Tamanho (bytes) e número de itens da Lixeira, ou None se indisponível."""
    if not IS_WINDOWS:
        return None
    try:
        info = _SHQUERYRBINFO()
        info.cbSize = ctypes.sizeof(info)
        resultado = ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(info))
        if resultado != 0:
            return None
        return int(info.i64Size), int(info.i64NumItems)
    except Exception:
        return None


def _esvaziar_lixeira() -> int:
    """Esvazia a Lixeira sem confirmação do Windows. Devolve o HRESULT."""
    if not IS_WINDOWS:
        return -1
    try:
        flags = 0x1 | 0x2 | 0x4  # sem confirmação, sem progresso, sem som
        return int(ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, flags))
    except Exception:
        return -1


# ---------------------------------------------------------------------------
# Análise (somente leitura)
# ---------------------------------------------------------------------------


def _analisar_categoria(cid: str, spec: dict, max_arquivos: int) -> dict:
    """Analisa uma categoria e devolve MB, arquivos, recuperável e risco."""
    admin = is_admin()
    resultado: dict[str, Any] = {
        "id": cid,
        "nome": spec["nome"],
        "descricao": spec["descricao"],
        "risco": spec["risco"],
        "admin": bool(spec.get("admin")),
        "admin_disponivel": admin,
        "mb": 0.0,
        "arquivos": 0,
        "recuperavel_mb": 0.0,
        "ignorados": 0,
        "truncado": False,
        "exemplos": [],
        "caminhos": [],
    }

    if spec.get("tipo") == "lixeira":
        info = _info_lixeira()
        resultado["caminhos"] = ["Lixeira do Windows"]
        if info is None:
            resultado.update(mb=None, arquivos=None, recuperavel_mb=None)
            resultado["aviso"] = "Lixeira não pôde ser consultada neste sistema."
        else:
            tamanho, itens = info
            resultado.update(mb=_mb(tamanho), arquivos=itens, recuperavel_mb=_mb(tamanho))
        return resultado

    bytes_total = 0
    for alvo in spec["alvos"]:
        for base in _expandir(alvo):
            resultado["caminhos"].append(str(base))
            varredura = _percorrer(
                base,
                padroes=alvo.get("padroes"),
                excluir=alvo.get("excluir"),
                idade_min_dias=alvo.get("idade_min_dias", 0),
                max_arquivos=max_arquivos,
            )
            bytes_total += varredura.bytes
            resultado["arquivos"] += varredura.arquivos
            resultado["ignorados"] += varredura.ignorados
            resultado["truncado"] = resultado["truncado"] or varredura.truncado
            for exemplo in varredura.exemplos:
                if len(resultado["exemplos"]) < 8:
                    resultado["exemplos"].append(exemplo)

    resultado["mb"] = _mb(bytes_total)
    resultado["recuperavel_mb"] = (
        resultado["mb"] if (not spec.get("admin") or admin) else 0.0
    )
    return resultado


def analisar(
    categorias: Iterable[str] | None = None,
    *,
    roots: dict | None = None,
    max_arquivos: int = _MAX_ARQUIVOS_PADRAO,
) -> dict:
    """Analisa o disco sem apagar nada.

    Devolve por categoria: MB ocupados, arquivos, MB recuperáveis e risco.
    ``None`` (ou ``"Não disponível"`` na UI) aparece quando o Windows não
    responde (ex.: Lixeira inacessível).
    """
    cats = _categorias(roots)
    ids, erro = _selecionar(cats, categorias)
    if erro:
        return {"ok": False, "message": erro}
    resultados = [_analisar_categoria(cid, cats[cid], max_arquivos) for cid in ids]
    total = round(sum((r["mb"] or 0) for r in resultados), 2)
    recuperavel = round(sum((r["recuperavel_mb"] or 0) for r in resultados), 2)
    return {
        "ok": True,
        "message": (
            f"Análise concluída: {total:.2f} MB em {len(resultados)} categoria(s); "
            "nada foi apagado."
        ),
        "admin": is_admin(),
        "total_mb": total,
        "recuperavel_mb": recuperavel,
        "total_arquivos": sum((r["arquivos"] or 0) for r in resultados),
        "gerado_em": _agora_iso(),
        "categorias": resultados,
    }


# ---------------------------------------------------------------------------
# Limpeza (prévia por padrão; só apaga com confirm=True)
# ---------------------------------------------------------------------------


def _motivo(resultado: dict, nome: str) -> None:
    """Conta um motivo de arquivo ignorado/protegido."""
    motivos = resultado["motivos"]
    motivos[nome] = motivos.get(nome, 0) + 1


def _apagar(caminho: str) -> tuple[bool, str]:
    """Tenta apagar um arquivo. Devolve (apagou, motivo da falha)."""
    if _junction(caminho):
        return False, "link"
    try:
        os.chmod(caminho, stat.S_IWRITE)
    except OSError:
        pass
    try:
        os.remove(caminho)
        return True, ""
    except FileNotFoundError:
        return False, "sumiu"
    except PermissionError:
        return False, "em_uso"
    except OSError as exc:
        winerror = getattr(exc, "winerror", None)
        if winerror in (32, 33):
            return False, "em_uso"
        if winerror == 5:
            return False, "sem_permissao"
        return False, "erro"


def _podar_vazias(base: Path) -> int:
    """Remove subpastas vazias após a limpeza (nunca a própria raiz)."""
    removidas = 0
    raiz_norm = os.path.normcase(os.path.abspath(str(base)))
    for raiz, _dirs, _arquivos in os.walk(
        str(base), topdown=False, followlinks=False, onerror=lambda _e: None
    ):
        if os.path.normcase(os.path.abspath(raiz)) == raiz_norm:
            continue
        if _junction(raiz) or _protegido(raiz):
            continue
        try:
            os.rmdir(raiz)
            removidas += 1
        except OSError:
            pass
    return removidas


def _limpar_lixeira(resultado: dict, apagar: bool) -> dict:
    """Prévia ou esvaziamento real da Lixeira."""
    info = _info_lixeira()
    resultado["caminhos"] = ["Lixeira do Windows"]
    if info is None:
        resultado["mb_previsto"] = None
        resultado["arquivos_previstos"] = None
        resultado["motivos"]["indisponivel"] = 1
        return resultado
    tamanho, itens = info
    resultado["mb_previsto"] = _mb(tamanho)
    resultado["arquivos_previstos"] = itens
    if not apagar:
        return resultado
    codigo = _esvaziar_lixeira()
    depois = _info_lixeira()
    restante = depois[0] if depois is not None else tamanho
    itens_depois = depois[1] if depois is not None else itens
    resultado["mb_liberados"] = _mb(max(tamanho - restante, 0))
    resultado["arquivos_removidos"] = max(itens - itens_depois, 0)
    resultado["mb_ignorados"] = _mb(max(restante, 0))
    if codigo not in (0, 1):  # S_OK ou S_FALSE (já estava vazia)
        resultado["ignorados"] += 1
        _motivo(resultado, "falha_lixeira")
    return resultado


def _limpar_categoria(
    cid: str, spec: dict, apagar: bool, max_arquivos: int
) -> dict:
    """Prévia (dry-run) ou limpeza real de uma categoria."""
    resultado: dict[str, Any] = {
        "id": cid,
        "nome": spec["nome"],
        "risco": spec["risco"],
        "admin": bool(spec.get("admin")),
        "mb_previsto": 0.0,
        "mb_liberados": 0.0,
        "mb_ignorados": 0.0,
        "arquivos_previstos": 0,
        "arquivos_removidos": 0,
        "ignorados": 0,
        "protegidos": 0,
        "pastas_removidas": 0,
        "motivos": {},
        "caminhos": [],
        "truncado": False,
    }
    if spec.get("tipo") == "lixeira":
        return _limpar_lixeira(resultado, apagar)

    bytes_previsto = 0
    bytes_liberados = 0
    bytes_ignorados = 0

    for alvo in spec["alvos"]:
        for base in _expandir(alvo):
            resultado["caminhos"].append(str(base))

            def _ao_arquivo(caminho: str, st: os.stat_result, base=base) -> None:
                nonlocal bytes_previsto, bytes_liberados, bytes_ignorados
                if _protegido(caminho) or not _dentro(caminho, base):
                    resultado["protegidos"] += 1
                    _motivo(resultado, "protegido")
                    return
                bytes_previsto += st.st_size
                resultado["arquivos_previstos"] += 1
                if not apagar:
                    return
                apagou, motivo = _apagar(caminho)
                if apagou:
                    bytes_liberados += st.st_size
                    resultado["arquivos_removidos"] += 1
                else:
                    bytes_ignorados += st.st_size
                    resultado["ignorados"] += 1
                    _motivo(resultado, motivo)

            varredura = _percorrer(
                base,
                padroes=alvo.get("padroes"),
                excluir=alvo.get("excluir"),
                idade_min_dias=alvo.get("idade_min_dias", 0),
                max_arquivos=max_arquivos,
                ao_arquivo=_ao_arquivo,
            )
            resultado["ignorados"] += varredura.ignorados
            resultado["truncado"] = resultado["truncado"] or varredura.truncado
            if apagar:
                resultado["pastas_removidas"] += _podar_vazias(base)

    resultado["mb_previsto"] = _mb(bytes_previsto)
    resultado["mb_liberados"] = _mb(bytes_liberados)
    resultado["mb_ignorados"] = _mb(bytes_ignorados)
    return resultado


def _registrar_historico(resultados: list[dict], mb: float, arquivos: int) -> str:
    """Registra a limpeza no histórico do SQLite. Devolve o estado do registro."""
    detalhe = (
        f"Limpeza de disco: {mb:.2f} MB liberados, "
        f"{arquivos} arquivo(s) removido(s)."
    )
    resumo = {
        "kind": "filesystem",
        "desfazer": False,
        "motivo": "Arquivos de cache removidos não podem ser restaurados.",
        "categorias": [
            {
                "id": r["id"],
                "mb_liberados": r["mb_liberados"],
                "arquivos_removidos": r["arquivos_removidos"],
            }
            for r in resultados
            if r["arquivos_removidos"] or r["mb_liberados"]
        ],
    }
    undo_json = json.dumps(resumo, ensure_ascii=False)
    if _history is not None and hasattr(_history, "record"):
        try:
            _history.record("limpeza_disco", detalhe, None, "ok")
            return "registrado"
        except Exception:
            pass
    if _db is not None and hasattr(_db, "add_history"):
        try:
            _db.add_history("limpeza_disco", detalhe, undo_json, "ok")
            return "registrado"
        except Exception:
            pass
    return "indisponivel"


def limpar(
    categorias: Iterable[str] | None = None,
    confirm: bool = False,
    *,
    roots: dict | None = None,
    max_arquivos: int = _MAX_ARQUIVOS_PADRAO,
) -> dict:
    """Limpa as categorias pedidas.

    Sem ``confirm=True`` devolve apenas a PRÉVIA (nada é apagado). Com
    ``confirm=True`` apaga somente arquivos dentro das pastas de cache da
    categoria, ignora arquivos em uso e nunca toca em pastas pessoais.
    """
    cats = _categorias(roots)
    ids, erro = _selecionar(cats, categorias)
    if erro:
        return {"ok": False, "message": erro}

    apagar = bool(confirm)
    resultados = [
        _limpar_categoria(cid, cats[cid], apagar, max_arquivos) for cid in ids
    ]
    mb_previsto = round(sum((r["mb_previsto"] or 0) for r in resultados), 2)
    mb_liberados = round(sum((r["mb_liberados"] or 0) for r in resultados), 2)
    arquivos_previstos = sum((r["arquivos_previstos"] or 0) for r in resultados)
    arquivos_removidos = sum(r["arquivos_removidos"] for r in resultados)
    ignorados = sum(r["ignorados"] for r in resultados)
    protegidos = sum(r["protegidos"] for r in resultados)

    historico = "nao_executado"
    if apagar:
        historico = _registrar_historico(resultados, mb_liberados, arquivos_removidos)
        mensagem = (
            f"Limpeza concluída: {mb_liberados:.2f} MB liberados em "
            f"{arquivos_removidos} arquivo(s); {ignorados} ignorado(s)."
        )
    else:
        mensagem = (
            f"Prévia: {mb_previsto:.2f} MB poderiam ser liberados de "
            f"{arquivos_previstos} arquivo(s). Nada foi apagado."
        )

    return {
        "ok": True,
        "message": mensagem,
        "dry_run": not apagar,
        "admin": is_admin(),
        "mb_previsto": mb_previsto,
        "mb_liberados": mb_liberados,
        "arquivos_previstos": arquivos_previstos,
        "arquivos_removidos": arquivos_removidos,
        "ignorados": ignorados,
        "protegidos": protegidos,
        "historico": historico,
        "gerado_em": _agora_iso(),
        "categorias": resultados,
    }


# ---------------------------------------------------------------------------
# Rotas HTTP do módulo (CONTRACT.md)
# ---------------------------------------------------------------------------


def _max_arquivos(payload: dict) -> int:
    """Lê ``max_arquivos`` do payload com validação."""
    try:
        return max(1, int(payload.get("max_arquivos") or _MAX_ARQUIVOS_PADRAO))
    except (TypeError, ValueError):
        return _MAX_ARQUIVOS_PADRAO


def _roots(payload: dict) -> dict | None:
    """Lê ``roots`` do payload (dict categoria -> lista de pastas)."""
    roots = payload.get("roots")
    return roots if isinstance(roots, dict) else None


def storage_categories() -> dict:
    """GET /api/storage_categories - metadados das categorias (sem varrer)."""
    cats = _categorias()
    return {
        "ok": True,
        "message": "Categorias de limpeza de disco.",
        "admin": is_admin(),
        "categorias": [
            {
                "id": cid,
                "nome": spec["nome"],
                "descricao": spec["descricao"],
                "risco": spec["risco"],
                "admin": bool(spec.get("admin")),
            }
            for cid, spec in cats.items()
        ],
    }


def storage_analyze(payload: dict) -> dict:
    """POST /api/storage_analyze - análise do disco sem apagar nada."""
    payload = payload if isinstance(payload, dict) else {}
    return analisar(
        payload.get("categorias"),
        roots=_roots(payload),
        max_arquivos=_max_arquivos(payload),
    )


def storage_clean(payload: dict) -> dict:
    """POST /api/storage_clean - prévia ou limpeza (exige ``confirm: true``)."""
    payload = payload if isinstance(payload, dict) else {}
    return limpar(
        payload.get("categorias"),
        confirm=bool(payload.get("confirm")),
        roots=_roots(payload),
        max_arquivos=_max_arquivos(payload),
    )


def routes() -> dict[str, Callable[..., dict]]:
    """Mapa de rotas deste módulo para o roteador do servidor."""
    return {
        "/api/storage_categories": storage_categories,
        "/api/storage_analyze": storage_analyze,
        "/api/storage_clean": storage_clean,
    }


if __name__ == "__main__":
    # Execução direta (dev): mostra a análise real, sem apagar nada.
    dados = analisar()
    print(f"Admin: {dados['admin']}  Total: {dados['total_mb']} MB")
    for categoria in dados["categorias"]:
        print(
            f"  {categoria['id']:<22} {str(categoria['mb']):>10} MB "
            f"{categoria['arquivos']:>8} arq.  risco={categoria['risco']}"
        )
