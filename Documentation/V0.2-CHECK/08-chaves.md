# A-CHECK-CHAVES — cadeia de chaves

**Item:** 08 · **Projeto:** Carbon Pulse · **Data:** 2026-12-23
**Escopo:** `site/assets/keys.json` (50 hashes) × `C:\Users\SnyX\Downloads\Chaves Carbon Pulse\*.txt` (5 arquivos por edição) × `C:\Users\SnyX\Downloads\KEYS-ATIVACAO.txt`
**Método:** script Python próprio (executado em `%TEMP%`, fora do repositório). Para cada chave dos TXT foi calculado
`sha256( chave.strip().upper().replace(" ", "").replace("-", "") )` em hex, a mesma normalização do app
(`src/core/edition.py:155-163`), e comparado com o dicionário `hashes` do `keys.json` (hash → edição).

## Resultado

**OK — nenhuma divergência encontrada.**

| Verificação | Esperado | Encontrado | Status |
|---|---|---|---|
| Hashes no `keys.json` | 50 | 50 | OK |
| Hashes por edição no `keys.json` | 10 × 5 edições | gratis 10, basico 10, super 10, extreme 10, supreme 10 | OK |
| Chaves por arquivo TXT de edição | 10 | 10 em cada um dos 5 arquivos | OK |
| Chaves por seção do `KEYS-ATIVACAO.txt` | 10 | 10 em cada uma das 5 seções | OK |
| Chaves TXT cujo hash existe no `keys.json` | 50/50 | 50/50 | OK |
| Chave TXT com edição divergente do `keys.json` | 0 | 0 | OK |
| Hash órfão no `keys.json` (sem chave TXT) | 0 | 0 | OK |
| Chave do TXT faltando no `keys.json` | 0 | 0 | OK |
| Colisão de hash / chave repetida entre edições | 0 | 0 | OK |
| Arquivo da edição × seção correspondente do `KEYS-ATIVACAO.txt` | idênticos | idênticos nas 5 edições | OK |

## Por edição

| Edição | Chaves TXT | Hashes JSON | Casamento | Exemplo de hash (prefixo) |
|---|---|---|---|---|
| gratis | 10 | 10 | 10/10 | `f1131e29…` |
| basico | 10 | 10 | 10/10 | `1b42d920…` |
| super | 10 | 10 | 10/10 | `a2bc5a1c…` |
| extreme | 10 | 10 | 10/10 | `1e51aa42…` |
| supreme | 10 | 10 | 10/10 | `cf34dbb6…` |

- As 50 chaves dos TXT são únicas; aparecem 2 vezes cada (arquivo da edição + seção do `KEYS-ATIVACAO.txt`), totalizando 100 ocorrências consistentes.
- Forma normalizada tem 24 caracteres em todas as chaves.
- A normalização em MAIÚSCULA é obrigatória: em minúsculas, 0 de 50 hashes casariam.
- `keys.json` (versão 4, atualizado 2026-12-22): todos os 50 valores são hex de 64 caracteres em minúsculas e nenhuma chave crua aparece no arquivo público.

## Divergências

Nenhuma. Todos os 50 hashes publicados no site correspondem exatamente às 50 chaves dos TXT, cada um na edição certa.

## Observações (não bloqueantes)

- O campo `formato` do `keys.json` diz "sha256 da chave sem hifens, em MAIUSCULAS": a chave é normalizada em MAIÚSCULA antes do hash, mas o hex do digest é gravado em minúsculas (padrão do `hexdigest` e consistente com a comparação feita pelo app). É só uma nuance de redação do campo.
- `PAINEL-EXTREME-PREMIUM.txt` corresponde à edição `extreme` no `keys.json` (mesmo nome de seção no `KEYS-ATIVACAO.txt`).
