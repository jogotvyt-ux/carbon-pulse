"""Teste do módulo de hardware do Carbon Pulse (inventário + monitor leve).

Imprime o inventário resumido deste PC e mede o tempo do monitor em modo leve.

Executar na raiz do projeto:
    uv run --no-project --python 3.13 python Tests\\test_hardware.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "src"))

from hardware import detect, monitor  # noqa: E402


def _bytes(value) -> str:
    if value is None:
        return "Não disponível"
    units = ("B", "KB", "MB", "GB", "TB")
    number = float(value)
    index = 0
    while number >= 1024 and index < len(units) - 1:
        number /= 1024
        index += 1
    return f"{number:.1f} {units[index]}"


def _value(value) -> str:
    if value is None or value == "" or value == []:
        return "Não disponível"
    return str(value)


def _rate(value) -> str:
    return "Não disponível" if value is None else f"{_bytes(value)}/s"


def _percent(value) -> str:
    return "Não disponível" if value is None else f"{value}%"


def _print_inventory(inv: dict, elapsed: float) -> None:
    print("=" * 66)
    print("CARBON PULSE v0.2 • Teste de Hardware")
    print("=" * 66)
    print(f"Inventário completo: {elapsed:.2f} s")

    computer = inv["computer"]
    print(f"Computador...: {_value(computer['manufacturer'])} {_value(computer['model'])} ({_value(computer['system_type'])})")
    board = inv["motherboard"]
    print(f"Placa-mãe....: {_value(board['manufacturer'])} {_value(board['product'])}")

    for cpu in inv["cpus"]:
        print(
            f"CPU..........: {_value(cpu['name'])} | {_value(cpu['architecture'])} | "
            f"{_value(cpu['cores'])} núcleos / {_value(cpu['threads'])} threads | "
            f"{_value(cpu['max_clock_mhz'])} MHz máx."
        )

    mem = inv["memory"]
    modules = ", ".join(
        f"{_bytes(m['capacity_bytes'])} {_value(m['type'])}-{_value(m['speed_mhz'])}"
        for m in mem["modules"]
    )
    print(
        f"Memória......: {_bytes(mem['total_bytes'])} total • {_bytes(mem['free_bytes'])} livre"
        f" ({_value(mem['percent_used'])}% em uso)"
        + (f" • módulos: {modules}" if modules else "")
    )

    for gpu in inv["gpus"]:
        print(f"GPU..........: {_value(gpu['name'])} | {_value(gpu['type'])} | VRAM: {_bytes(gpu['vram_bytes'])}")
    if not inv["gpus"]:
        print("GPU..........: Não disponível")

    for disk in inv["disks"]:
        print(
            f"Disco........: {_value(disk['model'])} | {_value(disk['media'])} | "
            f"{_bytes(disk['size_bytes'])} | {_value(disk['bus_type'])}"
        )
    if not inv["disks"]:
        print("Disco........: Não disponível")

    os_info = inv["os"]
    print(
        f"Windows......: {_value(os_info['caption'])} {_value(os_info['version'])} "
        f"build {_value(os_info['build'])} ({_value(os_info['architecture'])})"
    )
    bios = inv["bios"]
    secure = "sim" if bios["secure_boot"] else ("não" if bios["secure_boot"] is False else "Não disponível")
    print(
        f"BIOS/UEFI....: {_value(bios['vendor'])} {_value(bios['version'])} "
        f"({_value(bios['release_date'])}) • {_value(bios['firmware_type'])} • Secure Boot: {secure}"
    )

    temps = ", ".join(f"{t['sensor']}: {t['celsius']} °C" for t in inv["temperatures"]) or "Não disponível"
    print(f"Temperaturas.: {temps}")
    fans = ", ".join(
        f"{_value(f['name'])} ({_value(f['speed_rpm'])} RPM)" for f in inv["fans"]
    ) or "Não disponível"
    print(f"Ventoinhas...: {fans}")

    battery = inv["battery"]
    if battery:
        print(
            f"Bateria......: {_value(battery['name'])} • {_value(battery['charge_percent'])}% • "
            f"{_value(battery['status'])} • cheia: {_value(battery['full_charge_capacity_mwh'])} mWh"
        )
    else:
        print("Bateria......: Não disponível")

    print(f"Wi-Fi........: {_value(next((w['name'] for w in inv['wifi']), None))}")
    print(f"Bluetooth....: {_value(next((b['name'] for b in inv['bluetooth']), None))}")
    print(f"Áudio........: {len(inv['audio'])} dispositivo(s)")
    print(f"Chipset......: {_value(' | '.join(inv['chipset']))}")
    print(
        f"USB..........: {len(inv['usb']['controllers'])} controlador(es), "
        f"{len(inv['usb']['devices'])} dispositivo(s)"
    )
    print(f"Touchpad.....: {_value(' | '.join(t['name'] for t in inv['touchpad']))}")
    print(f"Drivers......: {_value(inv['drivers']['count'])} assinados instalados")
    print(f"Problemas....: {len(inv['problem_devices'])} dispositivo(s) com ConfigManagerErrorCode != 0")
    for problem in inv["problem_devices"][:5]:
        print(f"  - {_value(problem['name'])}: código {problem['error_code']} ({_value(problem['error_label'])})")
    if len(inv["problem_devices"]) > 5:
        print(f"  ... e mais {len(inv['problem_devices']) - 5}")


def _print_monitor(snap: dict) -> None:
    cpu = snap["cpu"]
    memory = snap["memory"]
    network = snap["network"]
    battery = snap["battery"]

    cores = " ".join(f"{v:4.0f}" if v is not None else "  --" for v in cpu["per_core_percent"])
    print("Monitor leve:")
    print(f"  CPU........: {_percent(cpu['overall_percent'])} total • {_value(cpu['logical_processors'])} lógicos")
    print(f"  Por núcleo.: [{cores} ]")
    print(f"  RAM........: {_percent(memory['percent_used'])} de {_bytes(memory['total_bytes'])}")
    gpu = snap["gpu"]
    adapters = ", ".join(f"{a['name']} ({_value(a['type'])})" for a in gpu["adapters"]) or "Não disponível"
    print(
        f"  GPU........: {adapters} • uso: {_percent(gpu['utilization_percent'])} "
        f"• VRAM usada: {_bytes(gpu['vram_used_bytes'])}"
    )
    print(f"  Rede.......: ↓ {_rate(network['rx_bytes_per_sec'])} ↑ {_rate(network['tx_bytes_per_sec'])}")
    volumes = " | ".join(f"{v['mount']} {_bytes(v['free_bytes'])} livres" for v in snap["disk"]["volumes"])
    print(f"  Disco......: {volumes or 'Não disponível'}")
    print(
        f"  Bateria....: {_percent(battery['charge_percent'])} • "
        f"{'na tomada' if battery['ac_online'] else ('descarregando' if battery['ac_online'] is False else 'Não disponível')}"
    )


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    started = time.perf_counter()
    inventory = detect.get_inventory()
    inventory_elapsed = time.perf_counter() - started
    assert inventory["ok"], f"Inventário falhou: {inventory.get('message')}"
    assert inventory["cpus"] and inventory["cpus"][0]["name"], "CPU não detectada"
    assert inventory["memory"]["total_bytes"], "Memória não detectada"
    assert inventory["os"]["caption"], "Versão do Windows não detectada"

    _print_inventory(inventory, inventory_elapsed)

    # Primeira amostra cria a base dos deltas (pode dormir 100 ms uma vez).
    warmup = time.perf_counter()
    first = monitor.sample(light=True)
    warmup_elapsed = time.perf_counter() - warmup
    assert first["ok"], first.get("message")
    assert first["cpu"]["per_core_percent"], "CPU por núcleo não medida"

    # Sem cache forçado: mede o custo real de cada amostra.
    readings = []
    snapshot = first
    for _ in range(10):
        tick = time.perf_counter()
        snapshot = monitor.sample(light=True, cache_ttl=0)
        readings.append(time.perf_counter() - tick)

    # Com cache curto padrão: chamada repetida deve ser praticamente gratuita.
    cached_tick = time.perf_counter()
    monitor.sample(light=True)
    cached_elapsed = time.perf_counter() - cached_tick

    # Amostra final legível: uma janela maior para os contadores do Windows.
    time.sleep(0.15)
    snapshot = monitor.sample(light=True, cache_ttl=0)

    print("-" * 66)
    _print_monitor(snapshot)
    print("-" * 66)
    print(f"Monitor leve • 1ª leitura (com base): {warmup_elapsed * 1000:.1f} ms")
    print(
        f"Monitor leve • média de 10 leituras: {sum(readings) / len(readings) * 1000:.2f} ms "
        f"(máx. {max(readings) * 1000:.2f} ms)"
    )
    print(f"Monitor leve • chamada com cache: {cached_elapsed * 1000:.2f} ms")
    print("OK: inventário e monitor responderam com dados reais.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
