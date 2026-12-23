"""Testes do módulo de armazenamento do Carbon Pulse (A5).

Cobre:
- a análise real do disco (sem apagar nada);
- a limpeza numa pasta de teste em %TEMP% (só o conteúdo do cache é apagado,
  arquivos em uso são ignorados);
- a barreira de proteção: documentos/fotos/vídeos/downloads fictícios NÃO
  podem ser tocados nem quando estão dentro da raiz analisada;
- as ferramentas de arquivos (grandes, duplicados, vazias e consumo).

Nada fora das pastas de teste é apagado. Execute na raiz do projeto:
    uv run --no-project --python 3.13 python Tests\\test_storage.py
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.storage import disk_cleaner, files_tools  # noqa: E402

FALHAS: list[str] = []
CHECAGENS = 0


def check(condicao: bool, mensagem: str) -> None:
    """Registra uma verificação sem interromper o restante dos testes."""
    global CHECAGENS
    CHECAGENS += 1
    if condicao:
        print(f"  [ok] {mensagem}")
    else:
        FALHAS.append(mensagem)
        print(f"  [FALHOU] {mensagem}")


def criar_arquivo(caminho: Path, tamanho: int, conteudo: bytes = b"") -> Path:
    """Cria um arquivo de teste com o tamanho pedido."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    if conteudo:
        dados = (conteudo * (tamanho // len(conteudo) + 1))[:tamanho]
    else:
        dados = os.urandom(tamanho)
    caminho.write_bytes(dados)
    return caminho


def nova_pasta(prefixo: str) -> Path:
    """Pasta temporária de teste dentro de %TEMP%."""
    return Path(tempfile.mkdtemp(prefix=prefixo, dir=os.environ.get("TEMP")))


# ---------------------------------------------------------------------------
# 1. Análise real do disco
# ---------------------------------------------------------------------------


def teste_analise() -> None:
    print("\n== 1. Análise real do disco (somente leitura) ==")
    inicio = time.time()
    resultado = disk_cleaner.analisar()
    duracao = time.time() - inicio

    check(resultado.get("ok") is True, "analisar() respondeu ok")
    categorias = resultado.get("categorias") or []
    esperadas = {
        "temp_usuario",
        "temp_windows",
        "miniaturas",
        "lixeira",
        "logs_antigos",
        "relatorios_erro",
        "caches_navegadores",
        "caches_apps",
        "temporarios_instalacao",
        "windows_update",
    }
    ids = {c["id"] for c in categorias}
    check(ids == esperadas, f"10 categorias analisadas ({len(ids)})")

    obrigatorios = {"mb", "arquivos", "recuperavel_mb", "risco"}
    faltando = [
        (c["id"], chave)
        for c in categorias
        for chave in obrigatorios
        if chave not in c
    ]
    check(not faltando, "toda categoria devolve MB, arquivos, recuperável e risco")

    soma = round(sum((c["mb"] or 0) for c in categorias), 2)
    check(
        abs(soma - resultado.get("total_mb", -1)) < 0.5,
        f"total_mb confere com a soma das categorias ({resultado.get('total_mb')} MB)",
    )

    temp_cat = next((c for c in categorias if c["id"] == "temp_usuario"), None)
    temp_real = Path(os.environ.get("TEMP", ""))
    caminhos = [Path(p) for p in (temp_cat or {}).get("caminhos", [])]
    check(
        any(os.path.normcase(str(p)) == os.path.normcase(str(temp_real)) for p in caminhos),
        f"%TEMP% real foi analisado ({temp_real})",
    )

    print(
        f"\n  {'categoria':<24}{'MB':>12}{'arquivos':>12}{'recuperável':>14}{'risco':>8}"
    )
    for categoria in categorias:
        print(
            f"  {categoria['id']:<24}"
            f"{str(categoria['mb']):>12}"
            f"{str(categoria['arquivos']):>12}"
            f"{str(categoria['recuperavel_mb']):>14}"
            f"{categoria['risco']:>8}"
        )
    print(
        f"  {'TOTAL':<24}{resultado.get('total_mb'):>12}"
        f"{resultado.get('total_arquivos'):>12}"
        f"{resultado.get('recuperavel_mb'):>14}"
    )
    print(f"  (análise em {duracao:.1f}s; admin={resultado.get('admin')})")


# ---------------------------------------------------------------------------
# 2. Limpeza segura numa pasta de teste em %TEMP%
# ---------------------------------------------------------------------------


def teste_limpeza() -> None:
    print("\n== 2. Limpeza segura (sandbox em %TEMP%) ==")
    sandbox = nova_pasta("carbon_pulse_a5_limpeza_")
    try:
        cache = sandbox / "cache"
        arquivo_a = criar_arquivo(cache / "a.bin", 1_000_000, b"A")
        arquivo_b = criar_arquivo(cache / "sub" / "b.bin", 500_000, b"B")
        em_uso = criar_arquivo(cache / "em_uso.lock", 2048, b"L")
        fora = criar_arquivo(sandbox / "fora_do_cache.txt", 10_000, b"F")

        documentos = sandbox / "Documents" / "importante.txt"
        documentos.parent.mkdir(parents=True)
        documentos.write_text("documento fictício: não apagar", encoding="utf-8")
        fotos = criar_arquivo(sandbox / "Fotos" / "foto.jpg", 4096, b"J")
        videos = criar_arquivo(sandbox / "Videos" / "video.mp4", 8192, b"V")
        downloads = criar_arquivo(sandbox / "Downloads" / "pacote.zip", 16384, b"Z")

        handle = open(em_uso, "rb")  # arquivo aberto: deve ser ignorado
        try:
            previa = disk_cleaner.limpar(
                ["temp_usuario"], confirm=False, roots={"temp_usuario": [cache]}
            )
            check(previa.get("ok") is True and previa.get("dry_run") is True,
                  "prévia responde ok e marca dry_run")
            check(previa.get("arquivos_previstos") == 3,
                  f"prévia conta 3 arquivos ({previa.get('arquivos_previstos')})")
            check(previa.get("mb_previsto", 0) >= 1.4,
                  f"prévia estima {previa.get('mb_previsto')} MB")
            check(arquivo_a.exists() and arquivo_b.exists(),
                  "prévia NÃO apaga nada")

            limpeza = disk_cleaner.limpar(
                ["temp_usuario"], confirm=True, roots={"temp_usuario": [cache]}
            )
            check(limpeza.get("ok") is True and limpeza.get("dry_run") is False,
                  "limpeza confirmada responde ok")
            check(not arquivo_a.exists() and not arquivo_b.exists(),
                  "conteúdo do cache foi apagado")
            check(em_uso.exists() and limpeza.get("ignorados", 0) >= 1,
                  f"arquivo em uso ignorado ({limpeza.get('ignorados')} ignorado(s))")
            check(fora.exists(), "arquivo fora da pasta de cache não foi tocado")
            check(limpeza.get("mb_liberados", 0) >= 1.4,
                  f"MB liberados medidos: {limpeza.get('mb_liberados')}")
            check(limpeza.get("historico") in ("registrado", "indisponivel"),
                  f"histórico: {limpeza.get('historico')}")
        finally:
            handle.close()

        # Raiz cobrindo as pastas pessoais: elas continuam protegidas.
        protecao = disk_cleaner.limpar(
            ["temp_usuario"], confirm=True, roots={"temp_usuario": [sandbox]}
        )
        check(protecao.get("protegidos", 0) >= 4,
              f"4+ caminhos pessoais recusados ({protecao.get('protegidos')})")
        check(documentos.exists()
              and documentos.read_text(encoding="utf-8") == "documento fictício: não apagar",
              "documento fictício intacto")
        check(fotos.exists() and videos.exists() and downloads.exists(),
              "fotos, vídeos e downloads fictícios intactos")
        check(sandbox.exists(), "a raiz em si nunca é apagada")

        # Apontando direto para uma pasta protegida: nada pode sair.
        direto = disk_cleaner.limpar(
            ["temp_usuario"], confirm=True,
            roots={"temp_usuario": [documentos.parent]},
        )
        check(direto.get("arquivos_removidos") == 0 and documentos.exists(),
              "limpeza apontada para Documents não remove nada")
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)


# ---------------------------------------------------------------------------
# 3. Ferramentas de arquivos
# ---------------------------------------------------------------------------


def teste_ferramentas() -> None:
    print("\n== 3. Ferramentas de arquivos ==")
    sandbox = nova_pasta("carbon_pulse_a5_files_")
    try:
        grande = criar_arquivo(sandbox / "grande.bin", 2 * 1024 * 1024, b"G")
        mesmo_conteudo = b"C" * 1000
        dup_a = criar_arquivo(sandbox / "dup" / "a.bin", 300_000, mesmo_conteudo)
        dup_b = criar_arquivo(sandbox / "dup" / "b.bin", 300_000, mesmo_conteudo)
        diferente = criar_arquivo(sandbox / "dup" / "c.bin", 300_000, b"D" * 1000)
        (sandbox / "vazia" / "sub_vazia").mkdir(parents=True)
        (sandbox / "cheia").mkdir()
        (sandbox / "cheia" / "x.txt").write_text("x", encoding="utf-8")

        grandes = files_tools.arquivos_grandes(sandbox, limite_mb=1)
        check(grandes["ok"] and len(grandes["arquivos"]) == 1,
              "arquivos_grandes filtra pelo limite")
        check(Path(grandes["arquivos"][0]["caminho"]) == grande,
              f"maior arquivo correto ({grandes['arquivos'][0]['mb']} MB)")

        duplicados = files_tools.duplicados(sandbox, tamanho_minimo_mb=0)
        grupos = duplicados["grupos"]
        check(duplicados["ok"] and len(grupos) == 1,
              f"um grupo de duplicados ({len(grupos)})")
        nomes = {Path(p).name for p in grupos[0]["arquivos"]} if grupos else set()
        check(nomes == {"a.bin", "b.bin"},
              "hash separa arquivos de mesmo tamanho e conteúdo diferente")
        check(grupos and grupos[0]["desperdicio_mb"] >= 0.28,
              f"desperdício medido: {grupos[0]['desperdicio_mb']} MB")
        check(str(diferente) not in (grupos[0]["arquivos"] if grupos else []),
              "arquivo diferente ficou fora do grupo")

        vazias = files_tools.pastas_vazias(sandbox)
        nomes_vazias = {Path(p).name for p in vazias["pastas"]}
        check({"sub_vazia", "vazia"} <= nomes_vazias,
              f"pastas vazias encontradas: {sorted(nomes_vazias)}")
        check("cheia" not in nomes_vazias, "pasta com conteúdo não é listada")

        consumo = files_tools.consumo_por_categoria(sandbox)
        por_nome = {c["categoria"]: c for c in consumo["consumo"]}
        check("dup" in por_nome and por_nome["dup"]["arquivos"] == 3,
              "consumo por categoria agrupa a pasta dup")
        check(abs(por_nome.get("dup", {}).get("mb", 0) - 0.86) < 0.05,
              f"consumo de dup: {por_nome.get('dup', {}).get('mb')} MB")
        check("(arquivos soltos)" in por_nome,
              "arquivos soltos na raiz entram como categoria própria")

        rotas_disco = disk_cleaner.routes()
        rotas_files = files_tools.routes()
        check(
            set(rotas_disco) == {
                "/api/storage_categories",
                "/api/storage_analyze",
                "/api/storage_clean",
            },
            "routes() do disk_cleaner expõe as 3 rotas",
        )
        check(
            set(rotas_files) == {
                "/api/storage_files_large",
                "/api/storage_files_duplicates",
                "/api/storage_files_empty",
                "/api/storage_files_usage",
            },
            "routes() do files_tools expõe as 4 rotas",
        )
        check(all(callable(f) for f in rotas_disco.values()),
              "todas as rotas são chamáveis")

        meta = rotas_disco["/api/storage_categories"]()
        check(meta["ok"] and len(meta["categorias"]) == 10,
              "GET de categorias responde sem varrer o disco")

        via_rota = rotas_disco["/api/storage_analyze"](
            {"categorias": ["temp_usuario"], "roots": {"temp_usuario": [str(sandbox)]}}
        )
        check(via_rota["ok"] and via_rota["total_mb"] > 2,
              f"rota de análise aceita payload e roots ({via_rota['total_mb']} MB)")

        via_string = disk_cleaner.analisar(
            "temp_usuario", roots={"temp_usuario": [str(sandbox)]}
        )
        check(via_string["ok"] and len(via_string["categorias"]) == 1,
              "categoria única aceita como texto")

        previa_rota = rotas_disco["/api/storage_clean"](
            {"categorias": ["temp_usuario"], "roots": {"temp_usuario": [str(sandbox)]}}
        )
        check(previa_rota["ok"] and previa_rota["dry_run"] is True,
              "rota de limpeza sem confirm devolve só a prévia")
        check(grande.exists() and dup_a.exists() and dup_b.exists(),
              "rota de prévia não apagou nenhum arquivo")
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)


# ---------------------------------------------------------------------------
# Histórico: remove só as entradas criadas por estes testes
# ---------------------------------------------------------------------------


def _marcador_historico() -> int | None:
    try:
        from src.core import db

        linhas = db.query("SELECT COALESCE(MAX(id), 0) AS maior FROM history")
        return int(linhas[0]["maior"]) if linhas else None
    except Exception:
        return None


def _limpar_historico(marcador: int | None) -> None:
    if marcador is None:
        return
    try:
        from src.core import db

        db.query(
            "DELETE FROM history WHERE id > ? AND action = 'limpeza_disco'",
            (marcador,),
        )
    except Exception:
        pass


def main() -> int:
    print("Carbon Pulse - testes de Armazenamento (A5)")
    marcador = _marcador_historico()
    try:
        teste_analise()
        teste_limpeza()
        teste_ferramentas()
    finally:
        _limpar_historico(marcador)

    print(f"\n{CHECAGENS} verificação(ões), {len(FALHAS)} falha(s).")
    if FALHAS:
        for falha in FALHAS:
            print(f" - {falha}")
        print("TESTES DE ARMAZENAMENTO FALHARAM")
        return 1
    print("TODOS OS TESTES DE ARMAZENAMENTO PASSARAM")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
