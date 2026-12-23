# -*- coding: utf-8 -*-
"""
Carbon Pulse - servidor HTTP local (127.0.0.1) e roteador central.

Serve a interface (ui/) e agrega as rotas declaradas por cada modulo via
`routes()` -> {"/api/nome": funcao}. POST exige o header X-Carbon: 1.
Tambem roda sozinho para desenvolvimento:  python src\\server_http.py
"""
import json
import os
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import paths  # noqa: E402

HEADER_TOKEN = ("X-Carbon", "1")
MIME = {
    ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8", ".json": "application/json; charset=utf-8",
    ".png": "image/png", ".svg": "image/svg+xml", ".ico": "image/x-icon",
    ".woff2": "font/woff2", ".txt": "text/plain; charset=utf-8",
}

# Imports estaticos: o PyInstaller so empacota modulos que enxerga aqui.
# Se depender apenas do import dinamico (importlib abaixo), os modulos somem do .exe.
try:
    import hardware.monitor          # noqa: F401
    import hardware.detect           # noqa: F401
    import memory.ram_cleaner        # noqa: F401
    import storage.disk_cleaner      # noqa: F401
    import storage.files_tools       # noqa: F401
    import startup.startup_manager  # noqa: F401
    import processes.process_manager  # noqa: F401
    import optimization.engine      # noqa: F401
    import optimization.catalog_a   # noqa: F401
    import optimization.catalog_b   # noqa: F401
    import optimization.catalog_c   # noqa: F401
    import optimization.catalog_d   # noqa: F401
    import optimization.catalog_e   # noqa: F401
    import optimization.catalog_f   # noqa: F401
    import optimization.profiles    # noqa: F401
    import drivers.driver_center    # noqa: F401
    import rescue.pc_rescue         # noqa: F401
    import battery.battery_center   # noqa: F401
    import thermal.temp_monitor     # noqa: F401
    import cpu.cpu_center           # noqa: F401
    import gpu.gpu_center           # noqa: F401
    import core.first_run           # noqa: F401
    import core.about_info          # noqa: F401
    import core.edition             # noqa: F401
except Exception as _imp_err:  # pragma: no cover
    sys.stderr.write(f"[Carbon] import estatico falhou: {_imp_err}\n")

# modulos que podem contribuir rotas (import defensivo: o projeto cresce em paralelo)
ROUTE_MODULES = [
    "hardware.monitor", "hardware.detect", "memory.ram_cleaner", "storage.disk_cleaner",
    "storage.files_tools", "startup.startup_manager", "processes.process_manager",
    "optimization.engine", "drivers.driver_center", "rescue.pc_rescue",
    "battery.battery_center", "thermal.temp_monitor", "core.first_run",
    "networking.net_tools", "diagnostics.diag", "restoration.restore",
    "cpu.cpu_center", "gpu.gpu_center", "core.about_info", "core.edition",
]

ROUTES = {}
ROUTES_LOCK = threading.Lock()
_SYS_CACHE = {}
_STATUS_CACHE = {}


def _safe(method, fn, arg=None):
    try:
        if arg is not None:
            res = fn(arg)
        else:
            try:
                res = fn()
            except TypeError:
                # rota pensada para POST chamada via GET: entrega payload vazio
                res = fn({})
        return res if isinstance(res, dict) else {"ok": True, "data": res}
    except Exception as e:
        traceback.print_exc()
        return {"ok": False, "message": f"{type(e).__name__}: {e}"[:300]}


def load_routes():
    import importlib
    found = {}
    for name in ROUTE_MODULES:
        try:
            mod = importlib.import_module(name)
        except Exception:
            continue
        try:
            r = mod.routes() if hasattr(mod, "routes") else {}
        except Exception:
            continue
        if isinstance(r, dict):
            found.update(r)
    with ROUTES_LOCK:
        ROUTES.clear()
        ROUTES.update(found)
    return sorted(ROUTES)


def _os_info():
    """Nome/versao do Windows direto do registro (rapido e real)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SOFTWARE\Microsoft\Windows NT\CurrentVersion") as k:
            def q(n):
                try:
                    return winreg.QueryValueEx(k, n)[0]
                except OSError:
                    return None
            return {"caption": q("ProductName") or "Windows",
                    "version": q("DisplayVersion"), "build": q("CurrentBuild")}
    except OSError:
        return {}


def system_info(light=True):
    """Dados de hardware em tempo real (ctypes, rapido) com cache curto."""
    key = "light" if light else "full"
    now = time.time()
    ent = _SYS_CACHE.get(key)
    if ent and now - ent[0] < 3:
        return ent[1]
    try:
        from hardware import monitor
        data = monitor.sample()
    except Exception as e:
        data = {"ok": False, "error": f"hardware indisponivel: {e}"}
    try:
        import ctypes
        data["uptimeHours"] = round(ctypes.windll.kernel32.GetTickCount64() / 3600000.0, 3)
    except Exception:
        data["uptimeHours"] = None
    data["os"] = _os_info()
    data["isAdmin"] = bool(status_summary().get("isAdmin"))
    _SYS_CACHE[key] = (now, data)
    return data


def status_summary():
    now = time.time()
    if _STATUS_CACHE.get("data") is not None and now - _STATUS_CACHE.get("ts", 0) < 30:
        return _STATUS_CACHE["data"]
    data = {}
    try:
        from hardware import detect
        inv = detect.inventory_summary() if hasattr(detect, "inventory_summary") else {}
        data.update(inv or {})
    except Exception:
        pass
    try:
        import ctypes
        data["isAdmin"] = bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        data["isAdmin"] = False
    _STATUS_CACHE.update({"ts": now, "data": data})
    return data


class Handler(BaseHTTPRequestHandler):
    server_version = "CarbonPulse/0.2"

    def log_message(self, fmt, *args):
        sys.stderr.write("[Carbon] %s - %s\n" % (self.address_string(), fmt % args))

    # ---------------------------------------------------------- helpers
    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _file(self, f: Path):
        if not f.is_file():
            self._json({"ok": False, "message": "nao encontrado"}, 404)
            return
        body = f.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", MIME.get(f.suffix.lower(), "application/octet-stream"))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _ui_path(self, sub):
        """Resolve um caminho dentro de ui/ (bloqueia path traversal)."""
        ui = paths.UI_DIR.resolve()
        target = (ui / sub.lstrip("/")).resolve()
        try:
            target.relative_to(ui)
        except ValueError:
            return None
        return target

    def _token_ok(self):
        return self.headers.get(HEADER_TOKEN[0]) == HEADER_TOKEN[1]

    # ---------------------------------------------------------- GET
    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            self._file(paths.UI_DIR / "index.html")
            return
        if path == "/favicon.ico":
            body = (b"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'>"
                    b"<path d='M13 2L4.5 13.5H11L9.5 22L19 9.5H12.5L13 2Z' fill='%23e11d48'/></svg>")
            self.send_response(200)
            self.send_header("Content-Type", "image/svg+xml")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/api/pages":
            pages = sorted(p.name for p in (paths.UI_DIR / "pages").glob("*.js")) \
                if (paths.UI_DIR / "pages").is_dir() else []
            self._json({"pages": pages})
            return
        if path.startswith("/api/system"):
            self._json(system_info(light=("light=1" in self.path or "light" not in self.path)))
            return
        if path == "/api/status":
            self._json(status_summary())
            return
        if path.startswith("/api/"):
            fn = ROUTES.get(path)
            if fn is None:
                load_routes()
                fn = ROUTES.get(path)
            if fn is None:
                self._json({"ok": False, "message": f"rota nao encontrada: {path}"}, 404)
                return
            self._json(_safe("GET", fn))
            return
        # arquivos da interface (css/js/pages/...) e assets publicos
        if path.startswith("/assets/"):
            f = (paths.BASE / "assets" / path[len("/assets/"):]).resolve()
            if not str(f).startswith(str(paths.BASE.resolve())):
                self._json({"ok": False, "message": "caminho invalido"}, 400)
                return
            self._file(f)
            return
        target = self._ui_path(path)
        if target is None:
            self._json({"ok": False, "message": "caminho invalido"}, 400)
            return
        self._file(target)

    # ---------------------------------------------------------- POST
    def do_POST(self):
        path = urlparse(self.path).path
        if not path.startswith("/api/"):
            self._json({"ok": False, "message": "404"}, 404)
            return
        if not self._token_ok():
            self._json({"ok": False, "message": "Forbidden (header X-Carbon: 1 obrigatorio)"}, 403)
            return
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if n < 0 or n > 1_000_000:
                raise ValueError("tamanho invalido")
            payload = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            if not isinstance(payload, dict):
                raise ValueError("JSON deve ser objeto")
        except Exception as e:
            self._json({"ok": False, "message": f"JSON invalido: {e}"}, 400)
            return
        fn = ROUTES.get(path)
        if fn is None:
            load_routes()
            fn = ROUTES.get(path)
        if fn is None:
            self._json({"ok": False, "message": f"rota nao encontrada: {path}"}, 404)
            return
        for cache in (_SYS_CACHE, _STATUS_CACHE):
            cache.pop("ts", None)
            cache.pop("data", None)
            cache.clear()
        self._json(_safe("POST", fn, payload))


def make_server(port=None):
    ports = [port] if port else [int(os.environ.get("CP_PORT", "8765")), 8771, 8791]
    for p in ports:
        try:
            return ThreadingHTTPServer(("127.0.0.1", p), Handler), p
        except OSError:
            continue
    raise OSError("nenhuma porta livre (8765/8771/8791)")


def main():
    paths.ensure_dirs()
    srv, port = make_server()
    rotas = len(load_routes())
    print("=" * 58)
    print("  CARBON PULSE v0.2 - @estais_bem_morto")
    print(f"  Painel: http://127.0.0.1:{port}/")
    print(f"  Rotas de modulos carregadas: {rotas}")
    print("  Feche esta janela para encerrar.")
    print("=" * 58, flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nCarbon Pulse encerrado.")
        srv.shutdown()


if __name__ == "__main__":
    main()
