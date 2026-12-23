# CARBON PULSE

**Seu centro de otimização, manutenção, diagnóstico e recuperação para Windows.**

Desenvolvido por **[@estais_bem_morto](https://discord.gg/HdbGYX4Nkb)** (antigo @gamerbreno) 🔴

---

## O que é?

O Carbon Pulse reúne em uma única janela tudo o que você precisa para cuidar do seu PC:

| Área | O que faz |
|---|---|
| ⚡ **Otimização** | 200 ajustes do Windows explicados um por um, com nível de risco, exigência de administrador e possibilidade de desfazer |
| 🧹 **Manutenção** | Limpeza segura de RAM e disco, controle da inicialização e dos processos |
| 🩺 **Diagnóstico** | Hardware, uso em tempo real, bateria, temperatura, drivers, rede |
| 🛟 **Recuperação** | Ferramentas de resgate quando o PC está lento ou instável |

## Princípios

- **Nada de função falsa** – todo botão faz algo de verdade.
- **Nada de número inventado** – sem dado real, aparece “Não disponível”.
- **Tudo com desfazer** – snapshot antes de cada mudança, histórico em SQLite e reversão quando seguro.

## O que ele NUNCA faz

- Nunca desativa Microsoft Defender, Firewall ou Windows Update.
- Nunca apaga arquivos pessoais (Documentos, Fotos, Vídeos, Downloads).
- Nunca encerra processos críticos do Windows.
- Nunca pede administrador sem necessidade.

## Edições

Versão **Grátis** com o essencial, e os painéis **Básico** (50), **Super** (85),
**Extreme Premium** (140) e **Supreme Carbon** (200 otimizações). Ativação por chave
no próprio app (Planos e Edições).
## 🆓 Versão grátis (limitada)

A versão gratuita é **bem limitada**: ela **não** inclui as 200 otimizações. Mas tem
coisas importantes: hardware e diagnóstico, memória RAM, armazenamento,
inicialização e configurações.

📥 **Baixe no site:** https://jogotvyt-ux.github.io/carbon-pulse/ (botão "Baixar versão grátis")
ou direto em https://github.com/jogotvyt-ux/carbon-pulse/releases/tag/v0.2

Os painéis pagos (Básico, Super, Extreme Premium e Supreme Carbon) liberam as
**200 otimizações completas** e as ferramentas extras.

## Requisitos

- Windows 10 ou 11 (64 bits)
- WebView2 Runtime (já vem no Windows 11)

## Instalação

Baixe o `Setup-CarbonPulse.exe` da versão desejada e siga o assistente
(aceite os termos e escolha a pasta). Não exige administrador para instalar.

## Desenvolvimento

- Python 3.13 (só biblioteca padrão) rodado por [`uv`](https://docs.astral.sh/uv/)
- Interface em HTML/CSS/JS dentro do WebView2
- Banco SQLite local (WAL)

```powershell
# rodar a interface de desenvolvimento
uv run --no-project --python 3.13 python src\server_http.py

# testes
uv run --no-project --python 3.13 python Tests\test_geral.py

# gerar o executável
powershell -ExecutionPolicy Bypass -File scripts\build.ps1
```

## Links

- 🌐 Site: <https://bright-starship-5eda9a.netlify.app>
- 🛒 Loja / suporte: <https://discord.gg/HdbGYX4Nkb>

---

*CARBON PULSE • @estais_bem_morto — Performance além dos limites.*
