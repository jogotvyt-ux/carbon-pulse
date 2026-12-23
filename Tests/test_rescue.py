"""Teste do módulo de resgate do PC (src/rescue/pc_rescue.py).

Executa a análise REAL no modo rápido nesta máquina (via job em segundo plano,
para exercitar também o progresso real), imprime cada problema com suas
evidências e valida a estrutura dos dados e as travas de segurança dos reparos.

Uso (na raiz do projeto):
    uv run --no-project --python 3.13 python Tests\\test_rescue.py
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from rescue import pc_rescue  # noqa: E402


def _imprimir_problema(problema: dict) -> None:
    gravidade = problema["gravidade"]
    rotulo = pc_rescue.ROTULOS_GRAVIDADE.get(gravidade, "?")
    print(f"\n  [{gravidade}] {problema['titulo']}  ({rotulo})")
    print(f"      id: {problema['id']} | ação: {problema['acao']} | risco: {problema['risco']} | reversível: {'sim' if problema['reversivel'] else 'não'}")
    print(f"      causa provável: {problema['causa_provavel']}")
    for evidencia in problema["evidencias"]:
        print(f"      evidência: {evidencia}")
    print(f"      solução: {problema['solucao']}")
    print(f"      benefício: {problema['beneficio']}")


def rodar_analise_rapida() -> dict:
    print("Iniciando análise rápida em segundo plano (progresso real)...")
    inicio = time.time()
    trabalho = pc_rescue.start_analysis("rapido")
    job_id = trabalho["job_id"]
    ultimo_percentual = -1
    ultima_etapa = ""
    status = None
    while True:
        status = pc_rescue.analysis_status(job_id)
        assert status is not None, "job deveria existir"
        if status["progresso"] != ultimo_percentual or status["etapa"] != ultima_etapa:
            ultimo_percentual = status["progresso"]
            ultima_etapa = status["etapa"]
            print(f"  [{status['progresso']:3d}%] {status['etapa']} ({status['concluidas']}/{status['total']})")
        if status["estado"] in ("concluido", "erro"):
            break
        assert time.time() - inicio < 600, "análise demorou demais"
        time.sleep(0.5)
    assert status["estado"] == "concluido", f"análise falhou: {status.get('erro')}"
    assert status["progresso"] == 100
    return status["resultado"]


def validar(resultado: dict) -> None:
    assert resultado["ok"] is True
    assert resultado["nivel"] == "rapido"
    assert resultado["duracao_s"] >= 0
    assert isinstance(resultado["admin"], bool)
    assert resultado["plataforma"]
    resumo = resultado["resumo"]
    problemas = resultado["problemas"]
    assert resumo["total"] == len(problemas)
    assert sum(resumo["por_gravidade"].values()) == len(problemas)
    assert resumo["criticos"] == sum(1 for p in problemas if p["gravidade"] >= 4)

    # ordenado por gravidade (decrescente)
    gravidades = [p["gravidade"] for p in problemas]
    assert gravidades == sorted(gravidades, reverse=True)

    campos = ("id", "titulo", "causa_provavel", "gravidade", "evidencias",
              "solucao", "beneficio", "risco", "reversivel", "acao")
    ids = set()
    for problema in problemas:
        for campo in campos:
            assert campo in problema, f"problema {problema.get('id')} sem campo {campo}"
        assert 1 <= problema["gravidade"] <= 5
        assert problema["evidencias"], f"problema {problema['id']} sem evidência real"
        assert all(isinstance(e, str) and e.strip() for e in problema["evidencias"])
        assert problema["acao"] == "info" or problema["acao"] in pc_rescue.REPAIRS
        assert problema["id"] not in ids, f"id duplicado: {problema['id']}"
        ids.add(problema["id"])
        if problema["acao"] != "info":
            assert problema["acao"] in resumo["reparos_sugeridos"]

    for verificacao in resultado["verificacoes"]:
        assert verificacao["id"] and verificacao["nome"]
    for indisponivel in resultado["nao_disponivel"]:
        assert indisponivel["id"] and indisponivel["motivo"]
    assert resultado["reparos_disponiveis"], "descritores de reparo deveriam estar presentes"

    # trava de segurança: reparo avançado/perigoso NUNCA roda sem autorização
    avancado = next(r for r in pc_rescue.list_repairs() if r["modo"] == "avancado")
    recusado = pc_rescue.run_repairs([avancado["id"]], modo="avancado", autorizar=False)
    assert recusado["resultados"][0]["status"] == "recusado", "reparo avançado deveria ser recusado"
    ignorado = pc_rescue.run_repairs([avancado["id"]], modo="inteligente", autorizar=True)
    assert ignorado["resultados"][0]["status"] == "ignorado", "modo inteligente não roda reparo avançado"

    # rotas conforme CONTRACT.md
    rotas = pc_rescue.routes()
    assert isinstance(rotas, dict) and rotas
    for caminho, funcao in rotas.items():
        assert caminho.startswith("/api/rescue/"), caminho
        assert callable(funcao)
    assert pc_rescue._rota_analisar({"nivel": "inexistente"})["ok"] is False


def testar_limpeza_de_temporarios() -> None:
    """A limpeza só apaga arquivos antigos, preserva recentes e gera snapshot."""
    import os
    import tempfile
    import time

    with tempfile.TemporaryDirectory() as raiz:
        base = Path(raiz) / "Temp"
        (base / "sub").mkdir(parents=True)
        antigo = base / "antigo.tmp"
        antigo.write_text("x" * 2048, encoding="utf-8")
        os.utime(antigo, (time.time() - 3 * 86400,) * 2)
        recente = base / "recente.tmp"
        recente.write_text("y", encoding="utf-8")
        antigo_sub = base / "sub" / "antigo2.tmp"
        antigo_sub.write_text("z" * 512, encoding="utf-8")
        os.utime(antigo_sub, (time.time() - 3 * 86400,) * 2)

        data_original = pc_rescue.DATA_DIR
        pc_rescue.DATA_DIR = Path(raiz) / "dados"
        try:
            resultado = pc_rescue._limpar_temporarios([base], "teste")
        finally:
            pc_rescue.DATA_DIR = data_original

        assert not antigo.exists(), "arquivo antigo deveria ter sido removido"
        assert not antigo_sub.exists(), "arquivo antigo em subpasta deveria ter sido removido"
        assert recente.exists(), "arquivo recente NUNCA pode ser apagado"
        assert resultado["detalhes"]["removidos"] == 2
        assert resultado["snapshot"] and Path(resultado["snapshot"]).exists(), "snapshot obrigatório"
    print("Limpeza de temporários: OK (2 antigos removidos, 1 recente preservado, snapshot gravado)")


def main() -> int:
    print("=" * 78)
    print("CARBON PULSE - Teste do Resgate do PC (modo rápido, dados reais)")
    print("=" * 78)
    print(f"Admin: {'sim' if pc_rescue.is_admin() else 'não'} | Windows: {pc_rescue.IS_WINDOWS}")

    resultado = rodar_analise_rapida()
    validar(resultado)

    metricas = resultado["metricas"]
    sistema = metricas.get("sistema", {})
    print("\nSistema:", sistema.get("descricao", "Não disponível"))
    print("Máquina:", sistema.get("fabricante"), sistema.get("modelo"))
    ram = metricas.get("ram", {})
    cpu = metricas.get("cpu", {})
    print(f"RAM: {ram.get('usada_pct', '?')}% em uso ({ram.get('total_gb', '?')} GB) | "
          f"CPU: {cpu.get('carga_pct', '?')}% | {cpu.get('nome', 'Não disponível')}")
    for volume in metricas.get("volumes", []):
        print(f"Disco {volume['letra']} ({volume['tipo']}): {volume['livre_gb']} GB livres de {volume['total_gb']} GB "
              f"({volume['livre_pct']}%)")
    discos = metricas.get("discos", [])
    if discos:
        print("Discos:", ", ".join(f"{d['nome']} [{d['tipo']}, {d['saude']}, {d['tamanho_gb']} GB]" for d in discos))

    print(f"\nDuração da análise: {resultado['duracao_s']} s")
    print(f"Verificações executadas: {len(resultado['verificacoes'])}")
    if resultado["nao_disponivel"]:
        print("Não disponível nesta máquina:")
        for item in resultado["nao_disponivel"]:
            print(f"  - {item['nome']}: {item['motivo']}")

    problemas = resultado["problemas"]
    print(f"\nProblemas encontrados: {len(problemas)}")
    for problema in problemas:
        _imprimir_problema(problema)

    print("\nResumo por gravidade:", json.dumps(resultado["resumo"]["por_gravidade"], ensure_ascii=False))
    testar_limpeza_de_temporarios()
    print(f"\nRESULTADO: {len(problemas)} problema(s) encontrado(s) de verdade com evidências reais.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
