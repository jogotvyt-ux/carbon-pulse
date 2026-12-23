#!/usr/bin/env python3
"""Testes do Centro de Drivers (AGENTE 10).

Executa somente LEITURA real do PC. Nenhum driver é baixado, exportado ou
instalado: os testes de backup/restauração interceptam ``_run_command`` e
verificam que nada seria executado sem confirmação/administrador.

Rodar na raiz do projeto:
    uv run --no-project --python 3.13 python Tests\\test_drivers.py
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.drivers import driver_center as dc


def test_inventario_real_de_drivers() -> str:
    data = dc.list_drivers()
    assert data["ok"] is True, data
    drivers = data["drivers"]
    assert len(drivers) >= 10, f"Poucos drivers reais: {len(drivers)}"

    required = {
        "device", "manufacturer", "version", "date", "signature", "signed",
        "inf", "class", "category", "category_label", "official_url",
    }
    for driver in drivers:
        missing = required - set(driver)
        assert not missing, f"Driver sem campos {missing}: {driver}"
        assert driver["official_url"].startswith("https://"), driver

    allowed = set(dc.ALLOWED_CATEGORIES)
    for driver in drivers:
        assert driver["category"] in allowed, driver

    categories = data["categories"]
    for key in dc.ALLOWED_CATEGORIES:
        assert key in categories, f"Categoria ausente: {key}"
    assert categories["atualizacoes_disponiveis"] == "Não disponível"
    assert data["updates_available"] == "Não disponível"

    examples = "; ".join(f"{d['device']} v{d['version']}" for d in drivers[:3])
    resumo = ", ".join(f"{k}={v}" for k, v in categories.items())
    print(f"    Drivers reais: {len(drivers)} | erros: {data['counts']['errors']}")
    print(f"    Categorias: {resumo}")
    print(f"    Exemplos: {examples}")
    return f"{len(drivers)} drivers reais, {data['counts']['errors']} dispositivo(s) com erro"


def test_dispositivos_com_erro() -> str:
    data = dc.list_error_devices()
    assert data["ok"] is True
    assert data["count"] == len(data["errors"])
    for error in data["errors"]:
        assert isinstance(error["code"], int) and error["code"] != 0, error
        assert error["description"], error
        assert error["device"], error
    codes = sorted({error["code"] for error in data["errors"]})
    print(f"    Códigos ConfigManagerErrorCode encontrados: {codes}")
    return f"{data['count']} dispositivo(s), códigos {codes}"


def test_mapeamento_de_marca_lenovo() -> str:
    pc = dc.detect_pc()
    assert pc["brand"] == "lenovo", pc
    assert pc["source"] != "Não disponível", pc
    assert "support.lenovo.com" in pc["source"]["official_url"], pc["source"]
    assert any("Vantage" in tool for tool in pc["source"]["tools"]), pc["source"]

    esperado = {
        "Dell Inc.": "dell",
        "HP": "hp",
        "ASUSTeK COMPUTER INC.": "asus",
        "Acer": "acer",
        "Samsung Electronics": "samsung",
        "Micro-Star International Co., Ltd.": "msi",
        "GIGABYTE": "gigabyte",
        "Intel Corporation": "intel",
        "Advanced Micro Devices, Inc.": "amd",
        "NVIDIA": "nvidia",
        "Microsoft": "microsoft",
    }
    for manufacturer, brand in esperado.items():
        assert dc.detect_brand(manufacturer) == brand, (manufacturer, dc.detect_brand(manufacturer))
    print(f"    PC detectado: {pc['manufacturer']} {pc['model']} ({pc['family']})")
    print(f"    Marca: {pc['brand_label']} -> {pc['source']['official_url']}")
    return "Lenovo detectado com fonte oficial support.lenovo.com + Vantage"


def test_mapa_de_fontes_oficiais() -> str:
    obrigatorias = {
        "lenovo", "dell", "hp", "acer", "asus", "samsung", "msi",
        "gigabyte", "intel", "amd", "nvidia", "microsoft",
    }
    assert obrigatorias <= set(dc.BRAND_SOURCES), obrigatorias - set(dc.BRAND_SOURCES)
    for brand in obrigatorias:
        source = dc.BRAND_SOURCES[brand]
        assert source["brand"], brand
        assert source["official_url"].startswith("https://"), source
        assert source["tools"], source
    assert "support.lenovo.com" in dc.BRAND_SOURCES["lenovo"]["official_url"]
    assert "catalog.update.microsoft.com" in dc.BRAND_SOURCES["microsoft"]["official_url"]
    return f"{len(obrigatorias)} marcas com fonte oficial mapeada"


def test_links_de_busca_oficiais() -> str:
    links = dc.build_search_links("lenovo", "82MD")
    urls = [link["url"] for link in links]
    assert any("support.lenovo.com" in url for url in urls), urls
    assert any("catalog.update.microsoft.com/Search.aspx?q=82MD" in url for url in urls), urls
    for link in links:
        assert link["url"].startswith("https://"), link
    print(f"    Links montados: {urls}")
    return "página Lenovo + busca no Microsoft Update Catalog"


def test_nenhuma_instalacao_executada() -> str:
    calls: list[list[str]] = []

    def spy(args, timeout=120):
        calls.append(list(args))
        return {"ok": True, "returncode": 0, "stdout": "", "stderr": ""}

    original_run = dc._run_command
    original_admin = dc.is_admin
    try:
        dc._run_command = spy

        dc.is_admin = lambda: False
        backup = dc.backup_drivers({})
        assert backup["ok"] is False and backup.get("admin") is True, backup
        assert "administrador" in backup["message"]

        dc.is_admin = lambda: True
        sem_confirmacao = dc.restore_drivers({"backup": "qualquer", "confirm": False})
        assert sem_confirmacao["ok"] is False, sem_confirmacao
        assert "Nenhum driver foi instalado" in sem_confirmacao["message"]

        traversal = dc.restore_drivers({"backup": r"..\\..\\evil", "confirm": True})
        assert traversal["ok"] is False, traversal

        inexistente = dc.restore_drivers({"backup": "backup-inexistente", "confirm": True})
        assert inexistente["ok"] is False, inexistente

        vazio = dc.restore_drivers({"confirm": True})
        assert vazio["ok"] is False, vazio
    finally:
        dc._run_command = original_run
        dc.is_admin = original_admin

    assert calls == [], f"ALGUM COMANDO FOI EXECUTADO: {calls}"

    rotas = " ".join(dc.routes().keys()).lower()
    assert "install" not in rotas and "flash" not in rotas and "update" not in rotas, rotas
    return "pnputil nunca chamado; restore exige confirmação + admin; sem rotas de instalação/BIOS"


def test_bios_somente_orientacao() -> str:
    guide = dc.bios_guidance()
    assert guide["ok"] is True
    assert guide["automated"] is False, guide
    assert guide["steps"] and guide["warnings"], guide
    assert guide["official_url"] and guide["official_url"].startswith("https://"), guide
    print(f"    BIOS atual: {guide['current']['version']} ({guide['current']['release_date']})")
    print(f"    Teclas: setup={guide['setup_key']} | boot={guide['boot_key']}")
    return "orientação manual; automated=False; nenhuma rota de flash de BIOS"


def test_backups_e_historico_somente_leitura() -> str:
    existia = dc.DRIVER_BACKUP_DIR.exists()
    backups = dc.list_backups()
    assert backups["ok"] is True
    assert isinstance(backups["backups"], list)
    assert backups["directory"].endswith("driver-backups"), backups["directory"]
    history = dc.driver_history()
    assert history["ok"] is True and isinstance(history["entries"], list)
    if not existia:
        assert not dc.DRIVER_BACKUP_DIR.exists(), "Leitura criou a pasta de backups indevidamente"
    return f"{backups['count']} backup(s), {history['count']} entrada(s) de histórico"


TESTS = [
    ("inventário real de drivers", test_inventario_real_de_drivers),
    ("dispositivos com erro", test_dispositivos_com_erro),
    ("mapeamento de marca (Lenovo)", test_mapeamento_de_marca_lenovo),
    ("mapa de fontes oficiais", test_mapa_de_fontes_oficiais),
    ("links de busca oficiais", test_links_de_busca_oficiais),
    ("nenhuma instalação executada", test_nenhuma_instalacao_executada),
    ("BIOS apenas orientação", test_bios_somente_orientacao),
    ("backups/histórico somente leitura", test_backups_e_historico_somente_leitura),
]


def main() -> int:
    print("=" * 64)
    print("Carbon Pulse - Testes do Centro de Drivers (AGENTE 10)")
    print("=" * 64)
    passed = 0
    for name, func in TESTS:
        try:
            detail = func()
            passed += 1
            print(f"[OK]    {name}: {detail}")
        except Exception:
            print(f"[FALHA] {name}")
            traceback.print_exc()
    print("-" * 64)
    print(f"{passed}/{len(TESTS)} testes OK")
    return 0 if passed == len(TESTS) else 1


if __name__ == "__main__":
    sys.exit(main())
