# Revisão de textos do site do Carbon Pulse

**Data:** 22/12/2026 · **Revisor:** agente A-REVISAO
**Escopo:** `site/index.html` e todos os fragmentos `site/conteudo/*.html` (01 a 12).
Nenhum HTML foi alterado; este relatório é o único arquivo criado.

---

## Resumo rápido (o que resolver primeiro)

1. **Versão confusa.** O site trata a v0.15 como versão atual (02, 05, 12, index), mas o projeto está na **v0.1** (o código diz `CP.version = '0.1'`, o LEIA-ME diz v0.1 e o plano é v0.1 → v0.2). Não encontrei "0.15" no código.
2. **Promessas sem base.** O botão "Compre agora" aponta para `https://discord.gg/SEU_CONVITE` (convite de exemplo). O turbo do processador e o "consertar a internet" aparecem como prontos em 04 e como planos da v0.2 em 05.
3. **Arquivos pessoais:** o index e o 06 dizem "nunca apaga"; o 03 e o 09 dizem "só apaga se você escolher e confirmar". O código de limpeza de disco nunca toca em Documentos, Fotos, Vídeos ou Downloads.
4. **Desfazer:** o index promete "Tudo com desfazer"; o FAQ diz "Na maioria das vezes, sim".
5. **Gramática a corrigir já:** "Por isso isso" (07), "perguntar a temperatura para" (07), "Explicando como para uma criança" (09), "A bike não vira mágica" (09).
6. **Jargão para criança:** "API local", "127.0.0.1", "header", "TODO", "SQLite", "snapshot", "cache".

---

## Conferência de fatos contra o projeto

O que confirmei lendo os documentos e o código do Carbon Pulse (sem alterar nada):

- **Versão atual:** código `ui/js/app.js` (`CP.version = '0.1'`), `LEIA-ME.txt` ("CARBON PULSE v0.1") e `Documentation/PLANO-V0.2.md` (v0.1 → v0.2). O site fala em v0.15 como atual → **precisa ser resolvido**.
- **Turbo do processador:** só aparece no `PLANO-V0.2.md` (item C2, futuro). 04 e 02 dizem que já existe na v0.15 → **contradição**.
- **Abas Rede, Processador e Vídeo:** "Rede" existe como card do painel e no idioma; não encontrei páginas próprias de Processador ou Vídeo em `ui/pages`. Se existirem em outra versão, o texto precisa dizer de onde vêm.
- **Tema de Natal:** existe (`christmas` em `ui/js/themes.js`) → os textos de 04 e 12 estão apoiados.
- **Perguntas da primeira execução:** existem (`src/core/first_run.py`, incluindo tema e experiência) → o 12 está apoiado.
- **6 idiomas:** confirmado (`src/localization/languages.json`, LEIA-ME e manual).
- **~12 MB:** confirmado (`MANUAL-PT-BR.md`: ~12 MB para o executável).
- **Instalação por usuário, sem administrador:** confirmado (`MANUAL-PT-BR.md`).
- **Limpeza de disco nunca toca em pastas pessoais:** confirmado (`src/storage/disk_cleaner.py`: "NUNCA apaga Documentos, Fotos, Vídeos, Downloads").
- **audiodg na lista de processos protegidos:** confere com o código; o problema no site é só o jargão.

---

## Revisão por arquivo

### `site/index.html`

| Arquivo | Linha/Trecho | Problema | Sugestão |
|---|---|---|---|
| site/index.html | L83 | "Seu centro de otimização, manutenção, diagnóstico e recuperação para Windows" soa truncado ("centro… para") e é longo para criança. | "Tudo para otimizar, manter, diagnosticar e recuperar o seu Windows em um só lugar." |
| site/index.html | L374 e L898 | "BETA v0.15" e "v0.15 BETA (prévia da v0.2)": a versão do projeto é a v0.1 (ver conferência acima). Além disso, a ordem "BETA v0.15" muda em relação a "v0.15 BETA" (04, 12). | Confirmar a versão real e padronizar "v0.15 BETA" (ou corrigir para v0.1) em todo o site. |
| site/index.html | L380-384 e L890-893 | O botão "Compre agora" aponta para `https://discord.gg/SEU_CONVITE`, que é um convite de exemplo. A compra é prometida, mas o link não leva a lugar nenhum. | Usar o convite real do Discord (de preferência em um único lugar para atualizar) ou esconder o botão até ter o link. |
| site/index.html | L384 | "Compra pelo nosso Discord" diverge de "Discord do desenvolvedor" (11 e FAQ). | "A compra, a entrega e o suporte acontecem no Discord do desenvolvedor." |
| site/index.html | L408 | "Hardware detectado" e "drivers" sem explicação; criança não sabe o que é hardware nem driver. | "Mostra as peças do PC (e os drivers, os programas que fazem cada peça funcionar), o uso em tempo real, a bateria e a temperatura." |
| site/index.html | L423 | Repetição: "Cada seção foi feita para fazer algo de verdade". | "Cada seção faz algo de verdade — e mostra exatamente o que fez." |
| site/index.html | L464 | "Snapshots automáticos antes de cada mudança e histórico completo em SQLite": dois termos técnicos na mesma frase, quando o resto do site usa "foto" e "caderninho". | "Ele guarda uma cópia do estado anterior antes de cada mudança e mantém o histórico completo." |
| site/index.html | L497 | "até 6 idiomas" contradiz "6 idiomas" (10), "6 opções" (03) e o LEIA-ME ("6 idiomas disponíveis"). | "idioma (PT-BR por padrão, com 6 idiomas disponíveis)" |
| site/index.html | L514 | "zero TODO disfarçado" é gíria de programação; ninguém fora da área entende. | "nenhum botão de enfeite" ou "nenhum botão que não faz nada". |
| site/index.html | L524 | "Tudo com desfazer" é uma promessa absoluta; o FAQ (08, L36) diz "Na maioria das vezes, sim" e o LEIA-ME diz "Desfazer quando possível". | "Desfazer sempre que for seguro". |
| site/index.html | L538 | A lista de processos (csrss, winlogon, lsass, dwm, audiodg…) é incompreensível para criança. A lista confere com o código, mas não precisa estar no site. | "Nunca encerra processos essenciais do Windows." (deixar a lista técnica na documentação) |
| site/index.html | L539 | "API local escuta apenas em 127.0.0.1, com header próprio para comandos" é jargão pesado para um site que se diz para todos. | "O app só conversa com ele mesmo dentro do seu PC: nenhum outro computador consegue se conectar." |
| site/index.html | L545-877 | Todo o conteúdo dos fragmentos 01-10 está copiado aqui. Qualquer correção precisa ser feita duas vezes, e já há divergência: 11-como-comprar e 12-v015-app existem, mas não estão no index. | Gerar essa parte a partir dos fragmentos (ou incluir os 12) para não duplicar texto. |
| site/index.html | L899 | "um ótimo ano novo" em minúscula para a festa "Ano Novo"; a mensagem sazonal também envelhece mal fora de dezembro. | "Feliz Natal e um ótimo Ano Novo!" ou remover a mensagem depois da data. |
| site/index.html | L382, L892, 08 L26 e 11 L13 | O mesmo botão aparece como "Compre agora" e "COMPRE AGORA". | Padronizar "Compre agora". |

### `site/conteudo/01-visao-geral.html`

| Arquivo | Linha/Trecho | Problema | Sugestão |
|---|---|---|---|
| 01-visao-geral.html | L11-14 | "qualquer pessoa que usa" é coloquial; "nuvem" não é explicada; a frase é longa demais para criança. | "Serve para qualquer pessoa que use Windows 10 ou 11… Nada é enviado para a internet (nem para a 'nuvem')." |
| 01-visao-geral.html | L12 | "Não precisa criar conta nem fazer login" está sem sujeito. | "Você não precisa criar conta nem fazer login." |
| 01-visao-geral.html | L32-33 | "A versão inicial publicada é a v0.1. A v0.15 BETA está em desenvolvimento…" contradiz 02 ("É a versão de agora"), 05 ("Hoje o Carbon Pulse está na v0.15"), o rodapé do index e o código (v0.1). O leitor não sabe qual é a versão atual. | Escolher uma verdade só: "A versão estável é a v0.1. A v0.15 BETA está disponível para testes e a v0.2 é o próximo lançamento estável." |
| 01-visao-geral.html | L34 | A assinatura "CARBON PULSE • @estais_bem_morto" fica dentro do parágrafo de versão; em 03 ela usa a classe `.assinatura`. | Separar em `<p class="assinatura">`. |

### `site/conteudo/02-historia-versoes.html`

| Arquivo | Linha/Trecho | Problema | Sugestão |
|---|---|---|---|
| 02-historia-versoes.html | L7 | "Foi a primeira versão para todo mundo usar." tem ordem estranha. | "Foi a primeira versão lançada para todos." |
| 02-historia-versoes.html | L11 | "É a versão de agora" + "abas Rede, Processador e Vídeo" + turbo: o turbo só está no PLANO-V0.2 (C2) e não encontrei páginas de Processador/Vídeo em `ui/pages`. | Alinhar com o que existe de fato; se for beta, "É a versão de teste de agora" e listar só recursos reais. |
| 02-historia-versoes.html | L11 | "várias correções de erros" é redundante (correção de erros = corrigir erros). | "vários problemas corrigidos" ou "vários errinhos consertados". |
| 02-historia-versoes.html | L15 | "um botão para reaplicar ajustes que o Windows desfez sozinho": parece que o Windows tem vontade própria. | "um botão para aplicar de novo ajustes que o Windows voltou ao padrão". |
| 02-historia-versoes.html | L19 | "fica melhor a cada dia" promete melhoria diária sem base. | "vai melhorando a cada versão". |

### `site/conteudo/03-v01-detalhes.html`

| Arquivo | Linha/Trecho | Problema | Sugestão |
|---|---|---|---|
| 03-v01-detalhes.html | L3 | "9 partes": a interface atual lista mais seções (Jogos, Perfis, Histórico, Diagnóstico, Processos, Rede…). A contagem pode estar desatualizada. | Confirmar a contagem real; se não for exata, dizer "as principais seções". |
| 03-v01-detalhes.html | L14 | "libera a memória dos programas que não precisam dela" pode ser lido como o app tirando memória de outros programas. | "libera a memória que está presa em cache, sem fechar nenhum programa". |
| 03-v01-detalhes.html | L14 | "sem fechar os programas essenciais do Windows" dá a entender que ele pode fechar os não essenciais. | "sem fechar nenhum programa". |
| 03-v01-detalhes.html | L19 | "nunca são apagados sem você escolher e confirmar" contradiz o index (L537) e o 06 ("Nunca apaga seus arquivos pessoais"), além do código (`disk_cleaner.py`). Sugere que o app pode apagar se o usuário confirmar. | "seus documentos, fotos e vídeos nunca são apagados". |
| 03-v01-detalhes.html | L19 | "caches seguros" é jargão. | "arquivos temporários e restos guardados por programas". |
| 03-v01-detalhes.html | L34 | "aparelhos do PC" soa como eletrodomésticos. | "peças e dispositivos do PC". |
| 03-v01-detalhes.html | L39 | "limpeza de coisas corrompidas" é vago e assustador. | "limpeza de arquivos temporários corrompidos e de configurações quebradas do Windows". |
| 03-v01-detalhes.html | L44 | "a saúde dela": pronome ambíguo (bateria? tomada?). | "a saúde da bateria". |
| 03-v01-detalhes.html | L49 | "6 opções" x "6 idiomas". | "6 idiomas disponíveis". |

### `site/conteudo/04-v015-novidades.html`

| Arquivo | Linha/Trecho | Problema | Sugestão |
|---|---|---|---|
| 04-v015-novidades.html | L2 | Hífen usado como travessão. | "v0.15 BETA — o presente de Natal". |
| 04-v015-novidades.html | L4 | "versão de teste da v0.2" contradiz 05 ("nada disso existe ainda") e o código (v0.1). | "Esta é uma versão de teste: uma prévia do que pode entrar na v0.2." |
| 04-v015-novidades.html | L7 | "um botão para consertar a internet lenta" promete demais: não dá para "consertar a internet". | "um botão para ajudar a encontrar e resolver problemas comuns de conexão". |
| 04-v015-novidades.html | L8 | Diz que já dá para ligar/desligar o turbo, mas o turbo está no plano da v0.2 (PLANO-V0.2, C2). | Remover da v0.15 ou marcar claramente "em teste". |
| 04-v015-novidades.html | L10 | "os textos foram reescritos" contradiz 12 (L11): "continua… do jeito que já era antes". | Escolher uma versão: "vários textos foram simplificados". |
| 04-v015-novidades.html | L13 | "Tudo o que aparece nesta lista ainda está EM DESENVOLVIMENTO" se contradiz com "o app ganhou" (já tem). | "Tudo o que aparece nesta lista está em teste nesta beta: pode mudar…". |

### `site/conteudo/05-v02-planos.html`

| Arquivo | Linha/Trecho | Problema | Sugestão |
|---|---|---|---|
| 05-v02-planos.html | L5 | "Hoje o Carbon Pulse está na v0.15" contradiz o código (v0.1) e 01 ("v0.15… em desenvolvimento"). | Alinhar a versão em todo o site. |
| 05-v02-planos.html | L5 | "nada disso existe ainda" contradiz 04 e 12, que dizem que a v0.15 já tem Rede, Processador, Vídeo, tema de Natal e perguntas na primeira execução. | "parte disso já está em teste na v0.15; o restante ainda não existe". |
| 05-v02-planos.html | L8 | "Tudo com botão de corrigir e desfazer": "botão de corrigir" soa estranho. | "Tudo com um botão para corrigir e, quando possível, desfazer." |
| 05-v02-planos.html | L13 | "o plano prevê que todos passem no PC atual": "o plano prevê" é vago e "todos" é ambíguo (todos os testes? todas as funções?). | "cada função nova terá um teste próprio, e todos os testes precisam passar no PC atual antes do lançamento". |
| 05-v02-planos.html | L16 | Repete o L5 e "por completo" é forte demais para um plano. | "A v0.15 mostra parte do que a v0.2 pode trazer." |

### `site/conteudo/06-seguranca.html`

| Arquivo | Linha/Trecho | Problema | Sugestão |
|---|---|---|---|
| 06-seguranca.html | L3 | "sem mexer no que é seu": ambíguo, porque o app mexe em configurações do Windows, que também são do usuário. | "sem tocar nos seus arquivos pessoais". |
| 06-seguranca.html | L6 | "antivírus nem o Microsoft Defender": o Defender é o antivírus do Windows; a frase trata os dois como coisas diferentes. | "Nunca desliga o antivírus (o Microsoft Defender do Windows)." |
| 06-seguranca.html | L7 | Grafia inconsistente: "firewall" minúsculo aqui, "Firewall" no index; "atualização do Windows" x "Windows Update". | "Nunca desliga o Firewall nem o Windows Update." |

### `site/conteudo/07-como-funciona.html`

| Arquivo | Linha/Trecho | Problema | Sugestão |
|---|---|---|---|
| 07-como-funciona.html | L53 | "Por isso isso não é um erro" repete "isso". | "Por isso, isso não é um erro…" ou "Então isso não é um erro nem um defeito". |
| 07-como-funciona.html | L52 | "perguntar a temperatura para um termômetro": regência incorreta (pergunta-se algo **a** alguém). | "perguntar a temperatura a um termômetro quebrado". |
| 07-como-funciona.html | L33 | "ele fala isso na sua cara" é agressivo; para criança soa como bronca. | "ele avisa com clareza". |
| 07-como-funciona.html | L5 | "Tudo o que ele faz segue os mesmos quatro passos": consultar ou medir não muda nada nem tem desfazer. | "Tudo o que ele muda segue os mesmos quatro passos". |
| 07-como-funciona.html | L29 | O título "Ele dá um botão de DESFAZER" promete sempre, mas o próprio texto diz que nem sempre há botão. | "Ele oferece o botão de DESFAZER quando é seguro." |
| 07-como-funciona.html | L47 | "o número não exista naquele momento": um número não deixa de existir; o sensor é que não informa. | "ou que a informação não esteja disponível naquele momento". |

### `site/conteudo/08-faq.html`

| Arquivo | Linha/Trecho | Problema | Sugestão |
|---|---|---|---|
| 08-faq.html | L5 | A pergunta diz "qualquer Windows", mas a resposta só fala de Windows 10 e 11. | "Funciona no meu Windows?" ou começar com "Não em qualquer um: ele foi feito para Windows 10 e 11." |
| 08-faq.html | L6 | "instalar antes um programa" tem ordem confusa; "de graça" é informal. | "No Windows 10, pode ser preciso instalar antes um programa gratuito da Microsoft, o WebView2." |
| 08-faq.html | L16 | "pesa" pode ser confundido com memória RAM. O valor de ~12 MB confere com o manual, mas é espaço em disco. | "ocupa mais ou menos 12 MB em disco" (e citar o manual como fonte). |
| 08-faq.html | L21 | "Qualquer pessoa consegue" é absoluto. O manual confirma que não exige administrador, mas instalar ainda exige saber baixar e executar. | "Para usar não precisa de administrador: a instalação é feita só para o seu usuário. Só ações específicas pedem permissão." |
| 08-faq.html | L26 | O botão é grafado "COMPRE AGORA", mas o botão real diz "Compre agora"; o link é o convite de exemplo. | Padronizar o texto e usar o link real. |
| 08-faq.html | L31 | Aspas retas aqui e aspas curvas (“Não disponível”) em outros arquivos. | Padronizar as aspas (usar “ ” em todo o site). |
| 08-faq.html | L36 | "Na maioria das vezes, sim" está em tensão com "Tudo com desfazer" (index, L524). | Manter este texto (é mais honesto) e suavizar o do index. |
| 08-faq.html | L24-27 | Falta uma pergunta sobre preço; o 11 diz que o valor é combinado no Discord. | Acrescentar: "Quanto custa? O valor é combinado no Discord com o desenvolvedor." |

### `site/conteudo/09-guia-para-criancas.html`

| Arquivo | Linha/Trecho | Problema | Sugestão |
|---|---|---|---|
| 09-guia-para-criancas.html | L2 | "Explicando como para uma criança" é uma frase quebrada, parece título incompleto. | "Explicando de um jeito simples (para crianças)". |
| 09-guia-para-criancas.html | L3 | "achar o caderno certo" é coloquial. | "encontrar o caderno certo". |
| 09-guia-para-criancas.html | L3 | "tira da mochila as coisas que você não está usando agora" sugere que o app fecha ou tira programas em uso; a limpeza de RAM não funciona assim. | "organiza a mochila: libera o espaço que estava preso, sem jogar nada importante fora". |
| 09-guia-para-criancas.html | L4 | "o app só mexe neles se você escolher e confirmar" contradiz "Nunca apaga arquivos pessoais" (index e 06) e o código. | "o app nunca apaga seus documentos, fotos e vídeos". |
| 09-guia-para-criancas.html | L5 | "A bike não vira mágica" não é natural. | "A bike não faz mágica, mas roda muito melhor." |
| 09-guia-para-criancas.html | L5 | "freio afinado": "afinar" não é o verbo usual para freio de bicicleta. | "freio regulado". |
| 09-guia-para-criancas.html | L6 | "é só usar o histórico para retornar ao começo" promete reverter tudo sempre; o FAQ diz que nem sempre é seguro. | "o histórico mostra o que mudou e permite desfazer quando for seguro". |

### `site/conteudo/10-bastidores.html`

| Arquivo | Linha/Trecho | Problema | Sugestão |
|---|---|---|---|
| 10-bastidores.html | L26 | "Fala 6 idiomas" é informal e diverge de "6 opções" e "até 6 idiomas". | "6 idiomas disponíveis". |
| 10-bastidores.html | L28 | "O app está disponível em 6 idiomas" repete o título sem dizer quais. | Listar os idiomas (se confirmado) ou remover a repetição. |
| 10-bastidores.html | L12 | "O nome vem dessa mistura de preto com vermelho" não explica "Carbon". | "Carbon (o preto do carvão) + Blood (o vermelho do sangue)". |
| 10-bastidores.html | L17 | "Uma página web dentro de uma janela" pode dar a entender um site na internet. | "Uma interface de site dentro de uma janela do Windows". |

### `site/conteudo/11-como-comprar.html`

| Arquivo | Linha/Trecho | Problema | Sugestão |
|---|---|---|---|
| 11-como-comprar.html | L7 | "combina o valor" é abstrato para criança. | "combina o preço por lá". |
| 11-como-comprar.html | L13 | "Clique em COMPRE AGORA" x botão real "Compre agora"; o link é o convite de exemplo. | "Clique em Compre agora" e usar o link real. |
| 11-como-comprar.html | L28 | "Depois do combinado" é informal e ambíguo. | "Depois de combinar". |
| 11-como-comprar.html | Arquivo inteiro | O fragmento não está incluído no `index.html`; o FAQ manda o usuário para o botão sem explicar o processo de compra. | Incluir a seção no index (ou linkar para ela). |

### `site/conteudo/12-v015-app.html`

| Arquivo | Linha/Trecho | Problema | Sugestão |
|---|---|---|---|
| 12-v015-app.html | L3 | "BETA v0.15" x "v0.15 BETA" (04 e index). | Padronizar "v0.15 BETA". |
| 12-v015-app.html | L10 | Frase muito longa; "perguntas mais elaboradas" contradiz "descrições simples"; falta artigo em "experiência com computador". | "Na primeira vez que abre o app, ele faz algumas perguntas para se ajustar a você: como usa o PC, qual tema prefere e quanto entende de computador." |
| 12-v015-app.html | L11 | "continua… do jeito que já era antes" contradiz 04 ("os textos foram reescritos"). | Alinhar com o 04. |
| 12-v015-app.html | L5 | "tema de Natal oficial" é palavra forte para um tema sazonal e opcional. | "tema de Natal (opcional)". |
| 12-v015-app.html | L14 | "versão de teste da v0.2" repete a confusão de versões. | "prévia do que pode entrar na v0.2". |
| 12-v015-app.html | Arquivo inteiro | O fragmento não está incluído no `index.html`. | Incluir ou remover, para não ficar um arquivo órfão. |

---

## Observações extras (fora do texto)

- O `index.html` embute os fragmentos 01-10, mas não o 11 e o 12. Isso cria duas fontes de verdade e já gerou divergências.
- A classe `.selo` está definida duas vezes no CSS do index (L164 e L309), com estilos diferentes; a segunda definição vence.
- Aspas: o site mistura `"assim"` e `“assim”`. Vale escolher um padrão.
- "Não disponível" x "Indisponível": o idioma do app tem "Indisponível" para status e alguns trechos usam "Não disponível". Confira o texto exato que aparece na interface para o site citar igual.
