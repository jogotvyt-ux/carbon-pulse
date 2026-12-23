# -*- coding: utf-8 -*-
"""
CARBON PULSE v0.2 - aplicativo desktop (@estais_bem_morto).

Janela propria via WebView2 (pywebview) servida pelo servidor HTTP local
embutido (src/server_http.py), com a API de modulos integrada.
"""
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import server_http as srv  # noqa: E402
from core import paths  # noqa: E402


def _log(text):
    try:
        with open(paths.BASE / "carbonpulse.log", "a", encoding="utf-8") as f:
            f.write(text + "\n")
    except Exception:
        pass


class Api:
    """Ponte JS -> Python (usada quando a pagina abre via file://)."""

    def log_status(self, text):
        _log("js: " + str(text))
        return True

    def system_info(self, light=True):
        return srv.system_info(light=bool(light))

    def dispatch(self, method, path, payload):
        payload = payload or {}
        if method == "GET":
            if path.startswith("/api/system"):
                return srv.system_info()
            fn = srv.ROUTES.get(path)
            return srv._safe("GET", fn) if fn else {"ok": False, "message": "rota nao encontrada"}
        fn = srv.ROUTES.get(path)
        return srv._safe("POST", fn, payload) if fn else {"ok": False, "message": "rota nao encontrada"}


def main():
    import webview

    paths.ensure_dirs()
    server, port = srv.make_server()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/"
    _log(f"start url={url} admin={srv.status_summary().get('isAdmin')}")
    srv.load_routes()

    window = webview.create_window(
        "CARBON PULSE v0.2", url=url, js_api=Api(),
        width=1360, height=880, min_size=(980, 620), background_color="#0a0a0c",
    )
    window.events.loaded += lambda: _log(f"loaded url={url}")
    webview.start(debug=False)


if __name__ == "__main__":
    main()
