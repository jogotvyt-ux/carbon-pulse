"""Utilitários de registro do Windows para o Carbon Pulse.

Reúne leitura/gravação/remoção de chaves e valores, snapshot do estado de uma
chave (para o "Desfazer" do histórico) e exportação de backup ``.reg``.
Somente biblioteca padrão (``winreg`` e ``subprocess``).

Formato do snapshot (JSON-friendly)::

    {
      "path": "HKCU\\Software\\Exemplo",
      "exists": true,
      "values": [{"name": "", "type": 1, "data": "texto"}],
      "subkeys": {"Filha": {...mesmo formato...}}
    }

Valores binários (``REG_BINARY``) são guardados como ``{"__bytes__": "<base64>"}``.
"""
from __future__ import annotations

import base64
import re
import subprocess
import winreg
from datetime import datetime
from pathlib import Path

from . import paths

REG_SZ = winreg.REG_SZ
REG_EXPAND_SZ = winreg.REG_EXPAND_SZ
REG_BINARY = winreg.REG_BINARY
REG_DWORD = winreg.REG_DWORD
REG_DWORD_BIG_ENDIAN = winreg.REG_DWORD_BIG_ENDIAN
REG_MULTI_SZ = winreg.REG_MULTI_SZ
REG_QWORD = winreg.REG_QWORD

_ROOTS = {
    "HKCR": winreg.HKEY_CLASSES_ROOT,
    "HKEY_CLASSES_ROOT": winreg.HKEY_CLASSES_ROOT,
    "HKCU": winreg.HKEY_CURRENT_USER,
    "HKEY_CURRENT_USER": winreg.HKEY_CURRENT_USER,
    "HKLM": winreg.HKEY_LOCAL_MACHINE,
    "HKEY_LOCAL_MACHINE": winreg.HKEY_LOCAL_MACHINE,
    "HKU": winreg.HKEY_USERS,
    "HKEY_USERS": winreg.HKEY_USERS,
    "HKCC": winreg.HKEY_CURRENT_CONFIG,
    "HKEY_CURRENT_CONFIG": winreg.HKEY_CURRENT_CONFIG,
}


def _normalize(path: str) -> str:
    """Padroniza o caminho (barras invertidas, sem barras sobrando)."""
    return str(path).strip().replace("/", "\\").strip("\\")


def _parse(path: str) -> tuple[int, str]:
    """Separa ``HKCU\\Software\\...`` em (handle da raiz, subchave)."""
    caminho = _normalize(path)
    if not caminho:
        raise ValueError("Caminho de registro vazio.")
    partes = caminho.split("\\", 1)
    raiz = _ROOTS.get(partes[0].upper())
    if raiz is None:
        raise ValueError(f"Raiz de registro desconhecida: {partes[0]!r}")
    sub = partes[1] if len(partes) > 1 else ""
    return raiz, sub


def _encode_data(data):
    """Converte dados do registro para algo serializável em JSON."""
    if isinstance(data, bytes):
        return {"__bytes__": base64.b64encode(data).decode("ascii")}
    return data


def _decode_data(data):
    """Desfaz :func:`_encode_data`."""
    if isinstance(data, dict) and "__bytes__" in data:
        return base64.b64decode(data["__bytes__"])
    return data


def _read_values(key) -> list[dict]:
    """Lista os valores de uma chave aberta: nome, tipo e dados."""
    valores = []
    indice = 0
    while True:
        try:
            nome, dados, tipo = winreg.EnumValue(key, indice)
        except OSError:
            break
        valores.append({"name": nome, "type": tipo, "data": _encode_data(dados)})
        indice += 1
    return valores


def reg_get(path: str, name: str | None = None):
    """Lê um valor do registro (``name=None`` = valor padrão da chave).

    Devolve ``None`` quando a chave ou o valor não existem.
    """
    raiz, sub = _parse(path)
    try:
        with winreg.OpenKey(raiz, sub, 0, winreg.KEY_READ) as chave:
            dados, _tipo = winreg.QueryValueEx(chave, name or "")
    except FileNotFoundError:
        return None
    return dados


def reg_set(path: str, name: str | None, value, value_type: int = REG_SZ) -> None:
    """Cria/abre a chave e grava um valor (``name=None`` = valor padrão)."""
    raiz, sub = _parse(path)
    with winreg.CreateKeyEx(raiz, sub, 0, winreg.KEY_ALL_ACCESS) as chave:
        winreg.SetValueEx(chave, name or "", 0, value_type, value)


def reg_del(path: str, name: str | None = None) -> None:
    """Remove um valor (``name`` informado) ou a chave inteira com seus filhos."""
    raiz, sub = _parse(path)
    if name is not None:
        try:
            with winreg.OpenKey(raiz, sub, 0, winreg.KEY_SET_VALUE) as chave:
                winreg.DeleteValue(chave, name)
        except FileNotFoundError:
            return
        return
    _delete_tree(raiz, sub)


def _delete_tree(root, sub: str) -> None:
    """Apaga recursivamente uma chave e tudo o que existe dentro dela."""
    if not sub:
        raise ValueError("Não é permitido apagar uma raiz do registro.")
    try:
        chave = winreg.OpenKey(root, sub, 0, winreg.KEY_ALL_ACCESS)
    except FileNotFoundError:
        return
    with chave:
        while True:
            try:
                filho = winreg.EnumKey(chave, 0)
            except OSError:
                break
            _delete_tree(root, f"{sub}\\{filho}")
    winreg.DeleteKey(root, sub)


def _snapshot_key(root, sub: str, caminho: str) -> dict:
    """Monta o snapshot de uma chave já separada em raiz/subchave."""
    snap: dict = {"path": caminho, "exists": False, "values": [], "subkeys": {}}
    try:
        chave = winreg.OpenKey(root, sub, 0, winreg.KEY_READ)
    except FileNotFoundError:
        return snap
    with chave:
        snap["exists"] = True
        snap["values"] = _read_values(chave)
        indice = 0
        while True:
            try:
                filho = winreg.EnumKey(chave, indice)
            except OSError:
                break
            indice += 1
            sub_filho = f"{sub}\\{filho}" if sub else filho
            snap["subkeys"][filho] = _snapshot_key(
                root, sub_filho, f"{caminho}\\{filho}"
            )
    return snap


def snapshot(path: str, recursive: bool = True) -> dict:
    """Tira um retrato do estado atual da chave (valores e subchaves).

    Com ``recursive=False`` só os valores da própria chave são guardados.
    """
    raiz, sub = _parse(path)
    if not sub:
        raise ValueError("Snapshot de raiz do registro não é permitido.")
    caminho = _normalize(path)
    snap = _snapshot_key(raiz, sub, caminho)
    if not recursive and snap["exists"]:
        snap["subkeys"] = {}
    return snap


def _create_key(path: str):
    """Abre (criando se preciso) a chave com acesso total."""
    raiz, sub = _parse(path)
    return winreg.CreateKeyEx(raiz, sub, 0, winreg.KEY_ALL_ACCESS)


def restore_snapshot(snap: dict) -> None:
    """Restaura a chave exatamente como estava quando o snapshot foi tirado.

    Se a chave não existia, ela é apagada. Se existia, valores e subchaves são
    reconciliados: o que não estava no snapshot é removido e o que estava é
    recriado com o tipo e os dados originais.
    """
    caminho = snap.get("path")
    if not caminho:
        raise ValueError("Snapshot sem caminho de registro.")
    if not snap.get("exists"):
        raiz, sub = _parse(caminho)
        if sub:
            _delete_tree(raiz, sub)
        return

    existentes: set[str] = set()
    with _create_key(caminho) as chave:
        atuais = {valor["name"] for valor in _read_values(chave)}
        desejados = {valor["name"] for valor in snap.get("values", [])}
        for nome in atuais - desejados:
            winreg.DeleteValue(chave, nome)
        for valor in snap.get("values", []):
            winreg.SetValueEx(
                chave, valor["name"], 0, valor["type"],
                _decode_data(valor["data"]),
            )
        indice = 0
        while True:
            try:
                existentes.add(winreg.EnumKey(chave, indice))
            except OSError:
                break
            indice += 1

    desejadas = set(snap.get("subkeys", {}))
    for nome in existentes - desejadas:
        reg_del(f"{caminho}\\{nome}")
    for filho in snap.get("subkeys", {}).values():
        restore_snapshot(filho)


def backup_reg(path: str, file_path: str | None = None, note: str = "") -> str:
    """Exporta a chave para um arquivo ``.reg`` e devolve o caminho do arquivo.

    Por padrão o arquivo vai para ``BACKUP_DIR`` com data/hora no nome. A
    ``note`` é apenas uma marca opcional acrescentada ao nome do arquivo.
    """
    paths.ensure_dirs()
    if file_path is None:
        carimbo = datetime.now().strftime("%Y%m%d_%H%M%S")
        seguro = re.sub(r"[^A-Za-z0-9_.-]+", "_", _normalize(path)).strip("_")
        extra = ""
        if note:
            extra = "_" + re.sub(r"[^A-Za-z0-9_.-]+", "_", note).strip("_")
        file_path = paths.BACKUP_DIR / f"reg_{carimbo}_{seguro}{extra}.reg"
    destino = Path(file_path)
    destino.parent.mkdir(parents=True, exist_ok=True)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    resultado = subprocess.run(
        ["reg", "export", path, str(destino), "/y"],
        capture_output=True,
        text=True,
        creationflags=flags,
    )
    if resultado.returncode != 0:
        detalhe = (resultado.stderr or resultado.stdout or "").strip()
        raise RuntimeError(f"Falha ao exportar o registro: {detalhe}")
    return str(destino)
