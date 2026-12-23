# A-CHECK-ATIVAÇÃO

**Item:** 01 · **Projeto:** Carbon Pulse · **Data:** 2026-12-23
**Escopo:** ativação de chave pela página Planos e Edições (`src/core/edition.py::_fetch_keys`, `edition_set`) no app compilado (PyInstaller onefile).

## Sintoma

Ao ativar uma chave na página Planos e Edições, o app SEMPRE responde
"Sem internet para conferir a chave. Conecte-se e tente de novo." — mesmo com internet
funcionando e mesmo com um servidor HTTP local em `127.0.0.1` servindo o `keys.json`.
O Python solto (`uv run`) "consegue baixar o arquivo", mas a ativação compilada falha.

## O que foi testado

Reprodução mínima em `%TEMP%\opencode\cp01` (fora do repositório), com o mesmo build do app:

- Script `client.py`: faz `urllib.request.urlopen` do JSON e depois repete exatamente o
  caminho do `_fetch_keys` (`json.loads(resposta.read().decode("utf-8"))`), gravando
  a exceção real em `result.log`.
- Servidor HTTP local (`http.server`) em `127.0.0.1:8799` servindo dois arquivos:
  - `keys.json` sem BOM (gerado no teste);
  - `keys_bom.json` = cópia byte a byte de `site/assets/keys.json`.
- Build:
  `uv run --no-project --python 3.13 --with pyinstaller python -m PyInstaller --noconfirm --clean --onefile --noconsole --name cp01client client.py`
  (mesmas flags do `scripts/build.ps1`, que usa `--windowed` = `--noconsole`).
- Executado o `.exe` gerado e comparado com `uv run --no-project --python 3.13 python client.py`.

Resultado (idêntico no EXE e no Python direto):

| URL servida | Download | `_fetch_keys` (decode utf-8 + json.loads) |
|---|---|---|
| `keys.json` sem BOM | OK (53 bytes) | OK — 2 hashes |
| `keys_bom.json` (cópia do do site) | OK (5119 bytes, começa `EF BB BF`) | **FALHA: `JSONDecodeError: Unexpected UTF-8 BOM (decode using utf-8-sig)`** |

Também testado no EXE e no Python direto, contra os endereços reais:

| URL | Resultado |
|---|---|
| `https://bright-starship-5eda9a.netlify.app/assets/keys.json` (`DEFAULT_KEY_URL`) | **HTTP 404 Not Found** (endereço morto) |
| `https://files.catbox.moe/inb71k.json` (`FALLBACK_KEY_URL`, e valor gravado em `key_server_url`) | Download OK (5119 bytes, começa `EF BB BF`); às vezes `RemoteDisconnected` (instável) |

Conclusão do mínimo: **o PyInstaller NÃO é a causa**. O EXE onefile/noconsole baixa
HTTP local e HTTPS normalmente (inclusive o certificado TLS do Windows), e falha no
mesmo ponto que o Python direto.

## Causa raiz

O `keys.json` publicado é salvo em UTF-8 **com BOM** (`EF BB BF`), e `_fetch_keys`
decodifica com `"utf-8"` antes do `json.loads`:

`src/core/edition.py:182-183`
```python
with urllib.request.urlopen(pedido, timeout=KEY_TIMEOUT) as resposta:
    dados = json.loads(resposta.read().decode("utf-8"))
```

`json.loads` de uma `str` que começa com `\ufeff` levanta
`JSONDecodeError: Unexpected UTF-8 BOM (decode using utf-8-sig)` (o BOM só é tratado
quando se passam bytes). A exceção cai no `except Exception` (linha 185), é tentada de novo,
falha de novo, e no fim `edition_set` (linhas 350-362) engole o erro e mostra
"Sem internet para conferir a chave". Por isso é **sempre**, mesmo com internet boa.

Evidências:

- `site/assets/keys.json`: primeiros bytes `239,187,191` = `EF BB BF` (BOM). O arquivo no
  catbox é o mesmo (5119 bytes, mesmo conteúdo, mesmo BOM).
- `data/carbonpulse.db` tem `key_server_url = "https://files.catbox.moe/inb71k.json"` e o
  histórico registra ativações recusadas com
  "Ativacao de Supreme Carbon nao conferida: sem internet ou servidor fora do ar."
  (22:24, 23:46 e 23:48 de 2026-12-22).
- O endereço oficial (`DEFAULT_KEY_URL`) retorna 404, então a única fonte que responde é a
  do catbox, que tem BOM.
- `Tests/test_edition_keys.py` não pega o bug: na linha 58 ele grava o `keys.json` de teste
  com `encoding="utf-8"` (sem BOM), e só na linha 104 lê o arquivo real com `utf-8-sig`.
  Ou seja, o teste exercita um formato diferente do publicado.

Por que parece "só no exe": o download realmente funciona nos dois lados
(é o que se vê ao testar a URL isolada no `uv run`); o que falha é o parse logo depois.
Quando o teste com `uv run` usa um `keys.json` sem BOM, a ativação passa; com o arquivo
real (com BOM), falha igual no exe.

## Correção recomendada

1. Decodificar tolerando BOM (e qualquer encoding que o JSON detecte) em
   `src/core/edition.py`:

```python
with urllib.request.urlopen(pedido, timeout=KEY_TIMEOUT) as resposta:
    bruto = resposta.read()
# utf-8-sig remove o BOM se existir; alternativa: json.loads(bruto) (bytes)
dados = json.loads(bruto.decode("utf-8-sig"))
```

2. Corrigir o `DEFAULT_KEY_URL` (hoje 404) para o endereço publicado de verdade, e manter
   `key_server_url` do banco apontando para uma fonte estável.

3. Não engolir o detalhe do erro em `edition_set`: registrar `type(erro).__name__: erro`
   no histórico (e/ou em `carbonpulse.log`) para o próximo diagnóstico não virar chute:

```python
except Exception as erro:
    db.add_history(
        "edicao",
        f"Ativacao de {EDITIONS[edition]['name']} nao conferida: {type(erro).__name__}: {erro}"[:300],
        None, "erro")
    return {
        "ok": False,
        "message": "Sem internet para conferir a chave. Conecte-se e tente de novo.",
        "edition": get_edition(),
    }
```

4. Salvar o `keys.json` sem BOM na publicação (`utf8NoBOM`, ou
   `[IO.File]::WriteAllText($p, $txt, [Text.UTF8Encoding]::new($false))`) e ajustar o teste
   para gravar/ler o arquivo no mesmo formato do site (ex.: gravar com `utf-8-sig` no teste,
   garantindo que o parse aceita BOM).

## Observações (não bloqueantes)

- O catbox oscila (`RemoteDisconnected` observado duas vezes); mesmo com o BOM corrigido,
  vale hospedar o `keys.json` em um endereço próprio e estável.
- O BOM vem do arquivo publicado, não do app: qualquer fonte nova (inclusive servidor local)
  que sirva um `keys.json` salvo com BOM reproduz o mesmo erro.
- Proxy/TLS foram descartados: o EXE carregou 25 certificados do Windows e baixou
  https do catbox normalmente; `NO_PROXY` do ambiente não interfere.
