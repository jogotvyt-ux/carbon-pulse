# CARBON PULSE v0.15 — Manual do Usuário

**CARBON PULSE v0.15 • @estais_bem_morto**

Bem-vindo ao Carbon Pulse: seu centro de **otimização, manutenção, diagnóstico
e recuperação** para Windows. Este manual explica instalação, uso de cada
seção, desfazer alterações, solução de problemas e desinstalação.

> Este manual acompanha a versão **0.15**. Recursos que dependem do seu
> hardware podem aparecer como **“Não disponível”** quando o Windows não
> expõe a informação.

---

## Índice

1. [O que é o Carbon Pulse](#1-o-que-é-o-carbon-pulse)
2. [Requisitos](#2-requisitos)
3. [Instalação](#3-instalação)
4. [Primeira execução](#4-primeira-execução)
5. [A interface](#5-a-interface)
6. [Seções do aplicativo](#6-seções-do-aplicativo)
7. [Histórico, backups e desfazer](#7-histórico-backups-e-desfazer)
8. [O que o Carbon Pulse nunca faz](#8-o-que-o-carbon-pulse-nunca-faz)
9. [Seus dados e privacidade](#9-seus-dados-e-privacidade)
10. [Problemas comuns](#10-problemas-comuns)
11. [Desinstalação](#11-desinstalação)
12. [Documentação e contato](#12-documentação-e-contato)

---

## 1. O que é o Carbon Pulse

O Carbon Pulse reúne, em uma única janela:

- **Otimização:** ajustes explicados, com risco, exigência de administrador e
  possibilidade de desfazer.
- **Manutenção:** limpeza de RAM e de disco, gestão de inicialização e
  processos.
- **Diagnóstico:** hardware, uso em tempo real, bateria, temperatura, drivers.
- **Recuperação:** ferramentas de resgate quando o PC está lento ou com
  problemas.

Princípios de produto:

- **Nada de função falsa.** Todo botão faz algo de verdade.
- **Nada de número inventado.** Sem dado real, aparece **“Não disponível”**.
- **Tudo que altera o sistema passa por snapshot e histórico**, com
  **Desfazer** quando tecnicamente possível.

O Carbon Pulse não é um “acelerador mágico”: ele mostra o que mediu, o que fez
e o que pode ser revertido.

---

## 2. Requisitos

| Item | Requisito |
|---|---|
| Sistema | Windows 10 ou 11 (64 bits recomendado) |
| Runtime de interface | **WebView2 Runtime** (já vem no Windows 11; no Windows 10 pode ser necessário instalar o runtime oficial da Microsoft) |
| Permissões | Usuário comum para usar e instalar; **administrador apenas** para ações específicas |
| Espaço em disco | Pequeno (~12 MB para o executável, mais dados e backups) |
| Internet | Não é necessária para o uso básico |

O aplicativo instalado não pede que você abra terminais nem instale Python.

---

## 3. Instalação

A instalação é **por usuário** e não exige administrador.

1. Abra a pasta `Installer` do pacote.
2. Clique com o botão direito em `Instalar.ps1` e escolha
   **“Executar com PowerShell”**.
   - Se a política de execução bloquear, abra o PowerShell na pasta e rode:
     ```powershell
     powershell -NoProfile -ExecutionPolicy Bypass -File .\Instalar.ps1
     ```
3. O instalador:
   - copia `CarbonPulse.exe` para `%LOCALAPPDATA%\Programs\Carbon Pulse`;
   - cria atalhos na Área de Trabalho e no Menu Iniciar;
   - registra o aplicativo em **Configurações → Aplicativos** (chave HKCU,
     sem privilégios de administrador).
4. Abra pelo atalho **Carbon Pulse**.

Opções do instalador:

| Parâmetro | Efeito |
|---|---|
| `-SourceExe "C:\caminho\CarbonPulse.exe"` | Usa um executável específico |
| `-Force` | Reinstala mesmo que já exista uma versão aberta |
| `-NoShortcuts` | Não cria atalhos |

> Se o Windows SmartScreen avisar que o arquivo é desconhecido, clique em
> **“Mais informações” → “Executar assim mesmo”**. O aplicativo é distribuído
> por @estais_bem_morto e não tem assinatura digital comercial.

Instruções resumidas também estão em `Installer\INSTALAR.txt`.

---

## 4. Primeira execução

Na primeira abertura, o Carbon Pulse:

- detecta o hardware e o sistema;
- cria o banco local `data/carbonpulse.db`;
- prepara as preferências iniciais (tema e idioma);
- mostra a tela de boas-vindas / configuração inicial.

Não há cadastro, conta ou login. Se uma ação precisar de administrador, o
próprio aplicativo informa isso e o Windows exibe o pedido (UAC) — nunca antes
disso.

---

## 5. A interface

- **Janela única:** navegação lateral à esquerda, conteúdo à direita.
- **Identidade fixa:** no canto inferior esquerdo aparece sempre
  **CARBON PULSE v0.15 • @estais_bem_morto**.
- **Tema padrão:** **Blood Carbon** (preto/AMOLED, vermelho-sangue, vermelho
  neon e cinza metálico). Outros temas ficam em Configurações.
- **Idioma:** interface em **PT-BR** por padrão, com 6 idiomas disponíveis.
- **“Não disponível”:** quando um sensor, driver ou contador não expõe o dado,
  o Carbon Pulse não chuta: mostra esse texto.

Ao executar uma ação, você verá uma mensagem de resultado (`ok` ou erro) e,
quando aplicável, a indicação de que a alteração foi registrada no histórico.

---

## 6. Seções do aplicativo

### 6.1 Início

Painel com o resumo do PC:

- processador, memória, discos, placa de vídeo e sistema operacional
  detectados;
- uso atual de CPU, RAM e disco;
- atalhos para as tarefas mais comuns.

Informações que o hardware não fornecer aparecem como **“Não disponível”**.

### 6.2 Memória RAM

- Mostra uso atual e processos que mais consomem memória.
- **Limpar RAM:** libera memória de trabalho de processos não críticos.
- Processos essenciais do Windows são protegidos e nunca encerrados.
- A ação é registrada no histórico.

### 6.3 Armazenamento

- Análise de uso do disco e de pastas que só acumulam temporários.
- **Limpeza de disco:** remove arquivos temporários e caches seguros.
- **Ferramentas de arquivos:** localizar, duplicados e grandes arquivos.
- **Nada** é apagado em Documentos, Fotos, Vídeos ou Downloads sem que você
  escolha o arquivo e confirme.

### 6.4 Inicialização e Processos

- Lista os programas que iniciam com o Windows.
- Permite **suspender/desativar** itens (o estado original é salvo e pode ser
  restaurado).
- Lista processos em execução com uso de CPU/RAM; encerramento é protegido
  contra processos críticos.

### 6.5 Otimizador

- Catálogo de ajustes do Windows, cada um com **descrição, risco,
  exigência de administrador e possibilidade de desfazer**.
- **Perfis** agrupam ajustes para objetivos comuns (ex.: desempenho, jogos,
  economia).
- Antes de aplicar, o Carbon Pulse tira um **snapshot** do estado original.
- Você pode **reverter** ajustes pelo próprio histórico.

### 6.6 Central de Drivers

- Reúne informações de dispositivos e drivers.
- Indica itens sem driver ou com problema quando o Windows informa.
- Ações de manutenção são feitas por mecanismos seguros do Windows; o Carbon
  Pulse não instala arquivos de fonte desconhecida.

### 6.7 Resgate do PC

Ferramentas de recuperação para quando o computador está instável:

- diagnóstico de integridade do sistema;
- reparos seguros do Windows quando aplicável (com aviso e tempo estimado);
- limpeza de estados corrompidos;
- sempre com registro do que foi feito.

### 6.8 Bateria e Temperatura

- Carga, estado de energia e saúde da bateria (quando o hardware informa).
- Temperaturas de CPU/GPU/sensores (quando o driver expõe).
- Sem sensor disponível → **“Não disponível”**.

### 6.9 Configurações

- **Tema** (padrão Blood Carbon).
- **Idioma** (PT-BR padrão; 6 idiomas).
- Preferências gerais, informações da versão e acesso à documentação.
- Configuração inicial (primeira execução) pode ser refeita por aqui.

---

## 7. Histórico, backups e desfazer

Toda alteração relevante segue o mesmo caminho:

1. **Snapshot** do estado original (registro do Windows, configuração ou
   arquivo de backup).
2. Aplicação da alteração.
3. Registro no **histórico** (SQLite) com detalhes e o que é necessário para
   reverter.
4. **Desfazer** disponível quando a reversão é tecnicamente segura.

- O histórico fica no banco local `data/carbonpulse.db`.
- Backups ficam na pasta de backups do aplicativo (`BACKUP_DIR`).
- Exportações que você gerar vão para `EXPORT_DIR`.

Se uma reversão não for possível com segurança, o Carbon Pulse informa isso em
vez de fingir que desfez.

---

## 8. O que o Carbon Pulse nunca faz

- Nunca desativa **Defender, Firewall, Windows Update** ou serviços essenciais.
- Nunca apaga **arquivos pessoais** (Documentos, Fotos, Vídeos, Downloads).
- Nunca encerra **processos críticos** (`csrss`, `winlogon`, `wininit`,
  `services`, `lsass`, `smss`, `fontdrvhost`, `dwm`, `audiodg`).
- Nunca pede administrador sem necessidade; cada ação que exige elevação
  informa isso.
- Nunca abre a rede: a API local escuta apenas em `127.0.0.1`.

Detalhes técnicos em `Documentation\SEGURANCA.md`.

---

## 9. Seus dados e privacidade

- Todos os dados (histórico, preferências, backups) ficam **no seu PC**.
- Não há conta, login, telemetria de identificação pessoal ou sincronização em
  nuvem.
- A comunicação entre a interface e o motor do aplicativo é local
  (`127.0.0.1`), com exigência de header próprio para comandos.
- Para apagar tudo, desinstale (veja abaixo); backups e exportações que você
  criou podem ser removidos manualmente.

---

## 10. Problemas comuns

| Sintoma | Causa provável | Solução |
|---|---|---|
| Janela em branco ou não abre | WebView2 ausente/desatualizado | Instale o **WebView2 Runtime** oficial da Microsoft e reabra |
| SmartScreen bloqueia o instalador ou o `.exe` | Arquivo sem assinatura comercial | “Mais informações” → “Executar assim mesmo” |
| “A execução de scripts foi desabilitada” | Política do PowerShell | Rode com `-ExecutionPolicy Bypass` (seção 3) |
| Ação pediu senha de administrador | A ação precisa de elevação | Aceite o UAC somente se confiar na ação descrita |
| Dado aparece como “Não disponível” | Sensor/driver não expõe a informação | Normal em alguns hardwares; não é erro |
| Ajuste não pode ser desfeito | Reversão insegura | O histórico informa o motivo; restaure manualmente o backup se necessário |
| Instalação falhou | Executável ausente ou arquivo em uso | Use `-SourceExe` ou feche o app e rode com `-Force` |

Se o problema persistir: desinstale, reinicie o Windows e reinstale.

---

## 11. Desinstalação

**Pelo Windows:** Configurações → Aplicativos → Aplicativos instalados →
**Carbon Pulse** → Desinstalar.

**Ou pelo script:**

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Installer\Desinstalar.ps1
```

Opções:

| Parâmetro | Efeito |
|---|---|
| `-Force` | Não pergunta nada; encerra o app se estiver aberto |
| `-KeepData` | Preserva o histórico em `%LOCALAPPDATA%\Carbon Pulse-Data` antes de remover |

O desinstalador remove atalhos, a chave de registro do aplicativo e a pasta
`%LOCALAPPDATA%\Programs\Carbon Pulse` — e **somente** isso (há guarda de
caminho).

---

## 12. Documentação e contato

| Arquivo | Conteúdo |
|---|---|
| `Documentation\MANUAL-PT-BR.md` | Este manual |
| `Documentation\ARQUITETURA.md` | Módulos, fluxo interno e justificativa da stack |
| `Documentation\SEGURANCA.md` | Princípios de segurança e limites |
| `Installer\INSTALAR.txt` | Instalação passo a passo |
| `LEIA-ME.txt` | Visão rápida do projeto |

Desenvolvido por **@estais_bem_morto**.

**CARBON PULSE v0.15 • @estais_bem_morto** — identidade permanente do aplicativo.
