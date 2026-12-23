"""Teste real dos módulos de bateria e temperatura do Carbon Pulse.

Lê os dados reais deste notebook (WMI/CIM + powercfg) e imprime o que está
disponível. Sensor ausente aparece como "Não disponível" - nada é inventado.

Execução (na raiz do projeto):
    uv run --no-project --python 3.13 python Tests\\test_battery_thermal.py
"""

from __future__ import annotations

import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "src"))

from battery.battery_center import (  # noqa: E402
    export_battery_report,
    get_status,
    list_profiles,
)
from thermal.temp_monitor import (  # noqa: E402
    clear_history,
    get_history,
    get_temperatures,
)


def fmt(value: object, unit: str = "") -> str:
    """Formata um valor real ou 'Não disponível' (nunca chuta)."""
    if value is None or value == "":
        return "Não disponível"
    if isinstance(value, bool):
        return "Sim" if value else "Não"
    if isinstance(value, float):
        text = f"{value:.1f}".replace(".", ",")
    elif isinstance(value, int):
        text = f"{value:,}".replace(",", ".")
    else:
        text = str(value)
    return f"{text} {unit}".strip()


def section(title: str) -> None:
    print()
    print("=" * 68)
    print(title)
    print("=" * 68)


def main() -> int:
    # Saída em UTF-8 também quando redirecionada (acentos do PT-BR no Windows).
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

    section("BATERIA (dados reais deste notebook)")
    status = get_status(force=True)
    assert status["ok"] is True, status.get("message")
    assert isinstance(status["present"], bool)

    if not status["present"]:
        print(status["message"])
    else:
        rows = [
            ("Bateria", fmt(status["name"])),
            ("Fabricante", fmt(status["manufacturer"])),
            ("Número de série", fmt(status["serial"])),
            ("Porcentagem", fmt(status["percent"], "%")),
            ("Estado de carga", fmt(status["state"])),
            ("Fonte de energia", fmt(status["power_source"])),
            ("Na tomada", fmt(status["on_ac"])),
            ("Carregando", fmt(status["charging"])),
            ("Descarregando", fmt(status["discharging"])),
            ("Tempo restante", fmt(status["remaining_time_min"], "min")),
            ("Capacidade atual", fmt(status["current_capacity_mwh"], "mWh")),
            ("Carga completa", fmt(status["full_charge_capacity_mwh"], "mWh")),
            ("Capacidade de projeto", fmt(status["design_capacity_mwh"], "mWh")),
            ("Saúde estimada", fmt(status["health_percent"], "%")),
            ("Desgaste estimado", fmt(status["wear_percent"], "%")),
            ("Ciclos de carga", fmt(status["cycle_count"])),
            ("Tensão atual", fmt(status["voltage_mv"], "mV")),
            ("Tensão de projeto", fmt(status["design_voltage_mv"], "mV")),
            ("Taxa de carga", fmt(status["charge_rate_mw"], "mW")),
            ("Taxa de descarga", fmt(status["discharge_rate_mw"], "mW")),
            ("Temperatura da bateria", fmt(status["temperature_c"], "°C")),
        ]
        for label, value in rows:
            print(f"  {label:<26} {value}")

        assert status["percent"] is None or 0 <= status["percent"] <= 100
        for key in ("health_percent", "wear_percent"):
            value = status[key]
            assert value is None or 0 <= value <= 100, (key, value)

        print("\n  Alertas:")
        if status["alerts"]:
            for alert in status["alerts"]:
                print(f"    [{alert['level']}] {alert['message']}")
        else:
            print("    Nenhum alerta.")
        print("\n  Recomendações:")
        if status["recommendations"]:
            for rec in status["recommendations"]:
                print(f"    - {rec}")
        else:
            print("    Nenhuma.")

    section("PERFIS DE ENERGIA (powercfg)")
    profiles = list_profiles()
    assert profiles["ok"] is True, profiles.get("message")
    active = profiles.get("active") or {}
    print(f"  Ativo: {fmt(active.get('name'))} ({fmt(active.get('guid'))})")
    print("  Esquemas existentes neste PC:")
    assert profiles["schemes"], "powercfg não retornou nenhum esquema"
    for scheme in profiles["schemes"]:
        mark = "*" if scheme["active"] else " "
        print(f"   {mark} {scheme['name']}  {scheme['guid']}")
    print("  Perfis do Carbon Pulse:")
    for profile in profiles["profiles"]:
        state = "ativo" if profile["active"] else ("disponível" if profile["available"] else "indisponível")
        print(f"    - {profile['name']}: {state}")

    section("RELATÓRIO HTML NATIVO (powercfg /batteryreport -> exports\\)")
    report = export_battery_report()
    print(f"  ok: {report['ok']}")
    print(f"  caminho: {fmt(report.get('path'))}")
    print(f"  mensagem: {report.get('message')}")

    section("TEMPERATURA (dados reais deste notebook)")
    snap = get_temperatures(force=True)
    assert snap["ok"] is True, snap.get("message")
    assert {"cpu", "gpu", "ssd", "fans", "alerts"} <= set(snap)

    print(f"  CPU: {fmt(snap['cpu']['name'])}")
    print(f"       temperatura: {fmt(snap['cpu']['temp_c'], '°C')}")
    for zone in snap["thermal_zones"]:
        print(f"       zona {zone['name']}: {fmt(zone['temp_c'], '°C')} ({zone['source']})")

    print("  GPU:")
    if snap["gpu"]:
        for gpu in snap["gpu"]:
            print(f"       {gpu['name']}: {fmt(gpu['temp_c'], '°C')}")
    else:
        print("       Não disponível")
    for counter in snap["gpu_temp_counters"]:
        print(f"       contador {counter['counter']}: {fmt(counter['value'])}")

    print("  SSD/discos:")
    if snap["ssd"]:
        for disk in snap["ssd"]:
            print(
                f"       {disk['name']} ({fmt(disk['media'])}): "
                f"temperatura {fmt(disk['temp_c'], '°C')}, "
                f"máxima {fmt(disk['temp_max_c'], '°C')}, "
                f"desgaste {fmt(disk['wear_percent'], '%')}, "
                f"saúde {fmt(disk['health'])}"
            )
    else:
        print("       Não disponível")

    print("  Ventoinhas:")
    if snap["fans"]:
        for fan in snap["fans"]:
            print(f"       {fan['name']}: rotação {fmt(fan['speed_rpm'], 'RPM')}")
    else:
        print("       Não disponível")

    print("\n  Alertas:")
    if snap["alerts"]:
        for alert in snap["alerts"]:
            print(f"    [{alert['level']}] {alert['message']}")
    else:
        print("    Nenhum alerta.")
    print("\n  Observações:")
    for note in snap["notes"]:
        print(f"    - {note}")

    section("HISTÓRICO EM MEMÓRIA (limite)")
    clear_history()
    get_temperatures(force=True)
    get_temperatures(force=True)
    history = get_history()
    assert history["count"] == 2, history["count"]
    assert history["limit"] > 0
    print(f"  Amostras: {history['count']} (limite {history['limit']})")
    for key, label in (("cpu", "CPU"), ("gpu", "GPU"), ("ssd", "SSD"), ("fan_rpm", "Ventoinha")):
        stats = history["stats"][key]
        print(
            f"  {label:<9} mín {fmt(stats['min'])}, máx {fmt(stats['max'])}, "
            f"média {fmt(stats['avg'])}, amostras {stats['samples']}"
        )

    section("RESUMO REAL DESTE NOTEBOOK")
    print(
        f"  Bateria: {fmt(status['percent'], '%')} | "
        f"projeto {fmt(status['design_capacity_mwh'], 'mWh')} | "
        f"carga completa {fmt(status['full_charge_capacity_mwh'], 'mWh')} | "
        f"saúde {fmt(status['health_percent'], '%')} | "
        f"desgaste {fmt(status['wear_percent'], '%')} | "
        f"ciclos {fmt(status['cycle_count'])}"
    )
    print(
        f"  Temperaturas: CPU {fmt(snap['cpu']['temp_c'], '°C')} | "
        f"GPU {fmt(snap['gpu'][0]['temp_c'] if snap['gpu'] else None, '°C')} | "
        f"SSD {fmt(snap['ssd'][0]['temp_c'] if snap['ssd'] else None, '°C')}"
    )
    print(
        f"  Ventoinha: {fmt(snap['fans'][0]['speed_rpm'] if snap['fans'] else None, 'RPM')} | "
        f"Relatório nativo: {'OK' if report['ok'] else 'indisponível'} | "
        f"Esquema ativo: {fmt(active.get('name'))}"
    )
    print("\n  Teste concluído: estruturas válidas; valores ausentes marcados como 'Não disponível'.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
