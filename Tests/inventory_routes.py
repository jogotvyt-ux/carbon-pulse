# -*- coding: utf-8 -*-
"""Inventario das rotas expostas por cada modulo (integracao)."""
import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

MODULOS = [
    "hardware.monitor", "hardware.detect", "memory.ram_cleaner", "storage.disk_cleaner",
    "storage.files_tools", "startup.startup_manager", "processes.process_manager",
    "optimization.engine", "drivers.driver_center", "rescue.pc_rescue",
    "battery.battery_center", "thermal.temp_monitor", "core.first_run",
]

for name in MODULOS:
    try:
        m = importlib.import_module(name)
        r = m.routes() if hasattr(m, "routes") else {}
        if r:
            print(name + ":")
            for rota in sorted(r):
                print("   ", rota)
        else:
            print(name + ": (sem rotas)")
    except Exception as e:
        print(f"{name}: ERRO {type(e).__name__}: {e}")

print()
try:
    from hardware import monitor
    nomes = [n for n in dir(monitor) if not n.startswith("_") and callable(getattr(monitor, n))]
    print("hardware.monitor funcoes:", nomes[:16])
except Exception as e:
    print("monitor ERRO", e)
