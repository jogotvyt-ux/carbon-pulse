"""Ferramentas de arquivos do Carbon Pulse (A5).

O que este módulo faz (SOMENTE leitura: nada é apagado)
------------------------------------------------------
- ``arquivos_grandes``: maiores arquivos de uma pasta, acima de um limite.
- ``duplicados``: grupos de arquivos idênticos - agrupa pelo tamanho e só
  então calcula o hash (BLAKE2b) dos candidatos, economizando I/O.
- ``pastas_vazias``: pastas sem nenhum arquivo (nem subpasta com conteúdo).
- ``consumo_por_categoria``: MB e arquivos por pasta de primeiro nível.

Rotas HTTP (CONTRACT.md: GET sem argumento, POST com payload)
------------------------------------------------------------
- POST ``/api/storage_files_large``      -> :func:`storage_files_large`
- POST ``/api/storage_files_duplicates`` -> :func:`storage_files_duplicates`
- POST ``/api/storage_files_empty``      -> :func:`storage_files_empty`
- POST ``/api/storage_files_usage``      -> :func:`storage_files_usage`
"""
from __future__ import annotations

import hashlib
import heapq
import os
import stat
from datetime import datetime
from pathlib import Path

MB = 1024 * 1024
_MAX_ARQUIVOS_PADRAO = 200_000
_MAX_HASH_PADRAO = 20_000


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------


def _mb(bytes_value: int | float) -> float:
    """Converte bytes em MB com duas casas decimais."""
    return round(float(bytes_value) / MB, 2)


def _modificado(ts: float) -> str:
    """Data de modificação em ISO 8601 local."""
    try:
        return datetime.fromtimestamp(ts).isoformat(timespec="seconds")
    except (OverflowError, OSError, ValueError):
        return "Não disponível"


def _raiz(raiz: str | None) -> Path:
    """Pasta pedida ou, por padrão, o perfil do usuário."""
    if raiz:
        return Path(raiz)
    return Path(os.environ.get("USERPROFILE") or Path.home())


def _junction(caminho: str | Path) -> bool:
    """True para links simbólicos e junções (não devem ser seguidos)."""
    try:
        if os.path.islink(caminho):
            return True
        isjunction = getattr(os.path, "isjunction", None)
        return bool(isjunction(caminho)) if isjunction else False
    except OSError:
        return True


def _iterar(base: Path, max_arquivos: int, meta: dict):
    """Gera (caminho, stat) de arquivos regulares; preenche ``meta``.

    ``meta`` recebe ``arquivos``, ``ignorados`` e ``truncado`` ao final.
    """
    meta.update(arquivos=0, ignorados=0, truncado=False)

    def _erro(_exc: OSError) -> None:
        meta["ignorados"] += 1

    for raiz, dirs, arquivos in os.walk(
        str(base), topdown=True, followlinks=False, onerror=_erro
    ):
        dirs[:] = [d for d in dirs if not _junction(os.path.join(raiz, d))]
        for nome in arquivos:
            caminho = os.path.join(raiz, nome)
            try:
                st = os.stat(caminho, follow_symlinks=False)
            except OSError:
                meta["ignorados"] += 1
                continue
            if not stat.S_ISREG(st.st_mode):
                continue
            yield caminho, st
            meta["arquivos"] += 1
            if meta["arquivos"] >= max_arquivos:
                meta["truncado"] = True
                return


def _inteiro(valor, padrao: int, minimo: int = 0) -> int:
    """Converte um valor do payload em inteiro validado."""
    try:
        return max(minimo, int(valor))
    except (TypeError, ValueError):
        return padrao


# ---------------------------------------------------------------------------
# Arquivos grandes
# ---------------------------------------------------------------------------


def arquivos_grandes(
    raiz: str | None = None,
    limite_mb: int = 100,
    max_resultados: int = 50,
    max_arquivos: int = _MAX_ARQUIVOS_PADRAO,
) -> dict:
    """Lista os maiores arquivos de ``raiz`` acima de ``limite_mb``.

    Usa um heap mínimo do tamanho de ``max_resultados`` para não guardar
    milhões de caminhos na memória.
    """
    base = _raiz(raiz)
    if not base.is_dir():
        return {"ok": False, "message": f"Pasta não encontrada: {base}"}

    limite = max(0, int(limite_mb)) * MB
    max_resultados = max(1, int(max_resultados))
    meta: dict = {}
    maiores: list[tuple[int, int, str, float]] = []
    sequencia = 0
    for caminho, st in _iterar(base, max_arquivos, meta):
        if st.st_size < limite:
            continue
        heapq.heappush(maiores, (st.st_size, sequencia, caminho, st.st_mtime))
        sequencia += 1
        if len(maiores) > max_resultados:
            heapq.heappop(maiores)

    itens = [
        {"caminho": caminho, "mb": _mb(tamanho), "modificado": _modificado(ts)}
        for tamanho, _seq, caminho, ts in sorted(maiores, reverse=True)
    ]
    total = round(sum(item["mb"] for item in itens), 2)
    return {
        "ok": True,
        "message": f"{len(itens)} arquivo(s) acima de {limite_mb} MB em {base}.",
        "raiz": str(base),
        "limite_mb": limite_mb,
        "total_mb": total,
        "arquivos": itens,
        "ignorados": meta["ignorados"],
        "truncado": meta["truncado"],
    }


# ---------------------------------------------------------------------------
# Duplicados (tamanho igual -> hash)
# ---------------------------------------------------------------------------


def _hash_arquivo(caminho: str, bloco: int = MB) -> str | None:
    """Hash BLAKE2b do conteúdo do arquivo (None quando não é legível)."""
    digest = hashlib.blake2b(digest_size=16)
    try:
        with open(caminho, "rb") as arquivo:
            for parte in iter(lambda: arquivo.read(bloco), b""):
                digest.update(parte)
    except OSError:
        return None
    return digest.hexdigest()


def duplicados(
    raiz: str | None = None,
    tamanho_minimo_mb: int = 1,
    max_arquivos: int = _MAX_ARQUIVOS_PADRAO,
    max_hash: int = _MAX_HASH_PADRAO,
    max_grupos: int = 50,
) -> dict:
    """Encontra arquivos idênticos pelo conteúdo (tamanho + hash).

    Só calcula hash de arquivos cujo tamanho aparece mais de uma vez - um
    arquivo único nunca é lido inteiro. ``desperdicio_mb`` é o espaço que
    seria recuperado mantendo uma cópia de cada grupo.
    """
    base = _raiz(raiz)
    if not base.is_dir():
        return {"ok": False, "message": f"Pasta não encontrada: {base}"}

    minimo = max(0, int(tamanho_minimo_mb)) * MB
    meta: dict = {}
    por_tamanho: dict[int, list[str]] = {}
    for caminho, st in _iterar(base, max_arquivos, meta):
        if st.st_size < minimo or st.st_size == 0:
            continue
        por_tamanho.setdefault(st.st_size, []).append(caminho)

    candidatos = {t: lista for t, lista in por_tamanho.items() if len(lista) > 1}
    grupos: list[dict] = []
    hasheados = 0
    hash_truncado = False

    for tamanho in sorted(candidatos, reverse=True):
        por_hash: dict[str, list[str]] = {}
        for caminho in candidatos[tamanho]:
            if hasheados >= max_hash:
                hash_truncado = True
                break
            digest = _hash_arquivo(caminho)
            hasheados += 1
            if digest:
                por_hash.setdefault(digest, []).append(caminho)
        for digest, iguais in por_hash.items():
            if len(iguais) < 2:
                continue
            grupos.append(
                {
                    "hash": digest,
                    "tamanho_mb": _mb(tamanho),
                    "quantidade": len(iguais),
                    "desperdicio_mb": _mb(tamanho * (len(iguais) - 1)),
                    "arquivos": iguais,
                }
            )

    grupos.sort(key=lambda g: g["desperdicio_mb"], reverse=True)
    total_desperdicio = round(sum(g["desperdicio_mb"] for g in grupos), 2)
    exibidos = grupos[: max(1, int(max_grupos))]
    return {
        "ok": True,
        "message": (
            f"{len(grupos)} grupo(s) de duplicados; "
            f"{total_desperdicio} MB poderiam ser recuperados."
        ),
        "raiz": str(base),
        "tamanho_minimo_mb": tamanho_minimo_mb,
        "grupos": exibidos,
        "total_grupos": len(grupos),
        "total_desperdicio_mb": total_desperdicio,
        "hasheados": hasheados,
        "hash_truncado": hash_truncado,
        "ignorados": meta["ignorados"],
        "truncado": meta["truncado"],
    }


# ---------------------------------------------------------------------------
# Pastas vazias
# ---------------------------------------------------------------------------


def pastas_vazias(
    raiz: str | None = None,
    max_resultados: int = 200,
    max_arquivos: int = _MAX_ARQUIVOS_PADRAO,
) -> dict:
    """Lista pastas vazias (sem arquivos e sem subpasta com conteúdo).

    Percorre de baixo para cima: uma pasta só conta como vazia quando todos
    os seus filhos também estão vazios. ``max_arquivos`` limita a varredura.
    """
    base = _raiz(raiz)
    if not base.is_dir():
        return {"ok": False, "message": f"Pasta não encontrada: {base}"}

    base_norm = os.path.normcase(os.path.abspath(str(base)))
    vazias: list[str] = []
    conjunto: set[str] = set()
    ignorados = 0
    visitados = 0

    def _erro(_exc: OSError) -> None:
        nonlocal ignorados
        ignorados += 1

    for raiz_atual, dirs, arquivos in os.walk(
        str(base), topdown=False, followlinks=False, onerror=_erro
    ):
        visitados += 1
        if visitados > max_arquivos:
            break
        if os.path.normcase(os.path.abspath(raiz_atual)) == base_norm:
            continue
        if _junction(raiz_atual):
            continue
        if arquivos:
            continue
        if any(
            os.path.join(raiz_atual, d) not in conjunto for d in dirs
        ):
            continue
        conjunto.add(raiz_atual)
        if len(vazias) < max_resultados:
            vazias.append(raiz_atual)

    return {
        "ok": True,
        "message": f"{len(conjunto)} pasta(s) vazia(s) encontrada(s) em {base}.",
        "raiz": str(base),
        "pastas": vazias,
        "total": len(conjunto),
        "exibidas": len(vazias),
        "ignorados": ignorados,
    }


# ---------------------------------------------------------------------------
# Consumo por categoria (pasta de primeiro nível)
# ---------------------------------------------------------------------------


def consumo_por_categoria(
    raiz: str | None = None,
    max_arquivos: int = _MAX_ARQUIVOS_PADRAO,
) -> dict:
    """Soma MB e arquivos por pasta de primeiro nível de ``raiz``.

    Arquivos soltos na raiz entram como ``(arquivos soltos)``. Uma única
    varredura alimenta todos os grupos (sem repetir I/O).
    """
    base = _raiz(raiz)
    if not base.is_dir():
        return {"ok": False, "message": f"Pasta não encontrada: {base}"}

    meta: dict = {}
    grupos: dict[str, dict] = {}
    total_bytes = 0
    for caminho, st in _iterar(base, max_arquivos, meta):
        relativo = os.path.relpath(caminho, base)
        partes = relativo.split(os.sep, 1)
        topo = partes[0] if len(partes) > 1 else "(arquivos soltos)"
        grupo = grupos.setdefault(topo, {"mb": 0, "arquivos": 0})
        grupo["arquivos"] += 1
        grupo["mb"] += st.st_size
        total_bytes += st.st_size

    lista = [
        {
            "categoria": nome,
            "mb": _mb(dados["mb"]),
            "arquivos": dados["arquivos"],
            "percentual": round(100 * dados["mb"] / total_bytes, 1) if total_bytes else 0.0,
        }
        for nome, dados in grupos.items()
    ]
    lista.sort(key=lambda item: item["mb"], reverse=True)
    return {
        "ok": True,
        "message": f"Consumo de {_mb(total_bytes)} MB em {len(lista)} categoria(s).",
        "raiz": str(base),
        "total_mb": _mb(total_bytes),
        "total_arquivos": meta["arquivos"],
        "consumo": lista,
        "ignorados": meta["ignorados"],
        "truncado": meta["truncado"],
    }


# ---------------------------------------------------------------------------
# Rotas HTTP do módulo (CONTRACT.md)
# ---------------------------------------------------------------------------


def storage_files_large(payload: dict) -> dict:
    """POST /api/storage_files_large - maiores arquivos de uma pasta."""
    payload = payload if isinstance(payload, dict) else {}
    return arquivos_grandes(
        payload.get("raiz"),
        limite_mb=_inteiro(payload.get("limite_mb"), 100),
        max_resultados=_inteiro(payload.get("max_resultados"), 50, 1),
    )


def storage_files_duplicates(payload: dict) -> dict:
    """POST /api/storage_files_duplicates - arquivos duplicados por hash."""
    payload = payload if isinstance(payload, dict) else {}
    return duplicados(
        payload.get("raiz"),
        tamanho_minimo_mb=_inteiro(payload.get("tamanho_minimo_mb"), 1),
        max_grupos=_inteiro(payload.get("max_grupos"), 50, 1),
    )


def storage_files_empty(payload: dict) -> dict:
    """POST /api/storage_files_empty - pastas vazias de uma pasta."""
    payload = payload if isinstance(payload, dict) else {}
    return pastas_vazias(
        payload.get("raiz"),
        max_resultados=_inteiro(payload.get("max_resultados"), 200, 1),
    )


def storage_files_usage(payload: dict) -> dict:
    """POST /api/storage_files_usage - consumo por categoria (1º nível)."""
    payload = payload if isinstance(payload, dict) else {}
    return consumo_por_categoria(payload.get("raiz"))


def routes() -> dict[str, callable]:
    """Mapa de rotas deste módulo para o roteador do servidor."""
    return {
        "/api/storage_files_large": storage_files_large,
        "/api/storage_files_duplicates": storage_files_duplicates,
        "/api/storage_files_empty": storage_files_empty,
        "/api/storage_files_usage": storage_files_usage,
    }
