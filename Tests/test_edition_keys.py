# -*- coding: utf-8 -*-
"""Carbon Pulse - teste das chaves de ativacao online (core.edition).

Sobe um servidor HTTP local fazendo o papel do site com o keys.json,
aponta o app para ele e valida todo o fluxo de ativacao.

Uso: uv run --no-project --python 3.13 python Tests\\test_edition_keys.py
"""
import hashlib
import json
import sys
import tempfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))

import core.paths as paths  # noqa: E402

TMP = Path(tempfile.mkdtemp())
(TMP / "data").mkdir()
paths.BASE = TMP
paths.DB_FILE = TMP / "data" / "carbonpulse.db"

from core import edition  # noqa: E402

PASS = 0
FAIL = 0


def check(nome, condicao, detalhe=""):
    global PASS, FAIL
    if condicao:
        PASS += 1
        print(f"PASS: {nome}")
    else:
        FAIL += 1
        print(f"FAIL: {nome} {detalhe}")


def main():
    # servidor local com as chaves de teste
    servidor_dir = TMP / "www"
    servidor_dir.mkdir()

    def hash_chave(k):
        return hashlib.sha256(k.upper().encode("utf-8")).hexdigest()

    chaves = {
        "versao": 4,
        "hashes": {
            hash_chave("aaaaaaaaaaaaaaaaaaaaaaaa"): "basico",
            hash_chave("bbbbbbbbbbbbbbbbbbbbbbbb"): "supreme",
        },
    }
    (servidor_dir / "keys.json").write_text(json.dumps(chaves), encoding="utf-8-sig")

    handler = lambda *a, **kw: SimpleHTTPRequestHandler(*a, directory=str(servidor_dir), **kw)  # noqa: E731
    servidor = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    porta = servidor.server_address[1]
    threading.Thread(target=servidor.serve_forever, daemon=True).start()

    try:
        from core import db

        db.set_setting(edition.KEY_URL_SETTING, f"http://127.0.0.1:{porta}/keys.json")

        # 1) chave valida do plano certo
        r = edition.edition_set({"edition": "basico", "key": "aaaaaaaaaaaaaaaaaaaaaaaa"})
        check("chave valida ativa o plano", r.get("ok") is True, str(r))
        check("edicao virou basico", edition.get_edition() == "basico", edition.get_edition())

        # 2) a chave manda: chave do basico ativa o basico mesmo escolhendo super
        r = edition.edition_set({"edition": "super", "key": "aaaaaaaaaaaaaaaaaaaaaaaa"})
        check("chave ativa o plano dela mesmo com outro selecionado", r.get("ok") is True, str(r))
        check("edicao virou basico (o da chave)", edition.get_edition() == "basico", edition.get_edition())

        # 3) chave desconhecida
        r = edition.edition_set({"edition": "super", "key": "cccccccccccccccccccccccc"})
        check("chave desconhecida e recusada", r.get("ok") is False, str(r))

        # 4) espacos, hifens e maiusculas nao atrapalham
        r = edition.edition_set({"edition": "supreme", "key": " BBBB-BBBB-BBBB-BBBB-BBBB-BBBB "})
        check("chave com hifens, espacos e maiusculas funciona", r.get("ok") is True, str(r))
        check("edicao virou supreme", edition.get_edition() == "supreme", edition.get_edition())

        # 5) sem internet: erro claro e edicao preservada
        db.set_setting(edition.KEY_URL_SETTING, "http://127.0.0.1:1/keys.json")
        edition.FALLBACK_KEY_URL = "http://127.0.0.1:1/keys.json"
        r = edition.edition_set({"edition": "basico", "key": "aaaaaaaaaaaaaaaaaaaaaaaa"})
        check("sem internet da erro claro", r.get("ok") is False and "internet" in str(r.get("message")).lower(), str(r))
        check("sem internet nao muda a edicao", edition.get_edition() == "supreme", edition.get_edition())
        edition.FALLBACK_KEY_URL = "https://files.catbox.moe/inb71k.json"

        # 6) chave de desenvolvimento continua funcionando
        r = edition.edition_set({"edition": "extreme", "key": "DEV"})
        check("chave DEV funciona", r.get("ok") is True and edition.get_edition() == "extreme", str(r))

        # 7) lista online tem 50 hashes reais publicados no site?
        real = RAIZ / "site" / "assets" / "keys.json"
        if real.is_file():
            dados = json.loads(real.read_text(encoding="utf-8-sig"))
            hashes = dados.get("hashes", {})
            check("keys.json do site tem 50 hashes", len(hashes) == 50, str(len(hashes)))
            check("nenhuma chave crua no arquivo publico",
                  all(len(h) == 64 and all(c in "0123456789abcdef" for c in h) for h in hashes),
                  "formato inesperado")
            por_edicao = {}
            for ed in hashes.values():
                por_edicao[ed] = por_edicao.get(ed, 0) + 1
            check("10 hashes por edicao", all(v == 10 for v in por_edicao.values()), str(por_edicao))
    finally:
        servidor.shutdown()

    print("-" * 50)
    print(f"Resultado: {'PASS' if FAIL == 0 else 'FAIL'}  ({PASS} passaram, {FAIL} falharam)")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
