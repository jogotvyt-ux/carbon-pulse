# CARBON PULSE v0.15 — Segurança

**CARBON PULSE v0.15 • @estais_bem_morto**

Este documento registra os princípios de segurança que o Carbon Pulse segue em
todas as camadas: interface, API local, módulos, registro do Windows,
instalador e desinstalador.

---

## 1. Princípios inegociáveis

1. **Nada muda no sistema sem snapshot do estado original.**
2. **Toda alteração relevante vai para o histórico** (SQLite), com detalhes e
   dados de reversão.
3. **Desfazer quando possível**; quando não for seguro, o app informa em vez
   de fingir.
4. **Nunca desativar Defender, Firewall, Windows Update** ou serviços
   essenciais.
5. **Nunca apagar arquivos pessoais** (Documentos, Fotos, Vídeos, Downloads).
6. **Processos críticos são protegidos.**
7. **Administrador só quando necessário**, e a ação informa `admin: true`.
8. **A API local nunca sai de `127.0.0.1`.**
9. **Sem função falsa, sem número inventado:** dado ausente vira
   **“Não disponível”**.

---

## 2. Antes e depois de qualquer alteração

Fluxo obrigatório dos módulos:

```
medir estado atual
      │
      ▼
snapshot (registro/arquivo/backup)  ──►  BACKUP_DIR
      │
      ▼
aplicar alteração mínima
      │
      ▼
add_history(acao, detalhe, undo_json, status)  ──►  SQLite (WAL)
      │
      ▼
reportar resultado real (ok / mensagem / dados)
```

- **Snapshot:** `src/core/regutil.py` oferece `snapshot`, `restore_snapshot` e
  `backup_reg` para chaves de registro.
- **Histórico:** `src/core/db.py` oferece `add_history(action, detail,
  undo_json, status)`.
- **Desfazer:** `src/core/history.py` centraliza a reversão. Se a operação não
  é reversível com segurança, isso é dito claramente.
- **Nunca** sobrescreva um backup anterior sem necessidade; backups são
  numerados/identificados.

---

## 3. Áreas proibidas

O Carbon Pulse **não** desativa, remove, burla ou “otimiza”:

- Microsoft Defender / antivírus do sistema;
- Firewall do Windows;
- Windows Update (serviço ou política);
- serviços essenciais do Windows;
- proteção contra execução arbitrária (DEP, ASLR, SmartScreen etc.);
- conta de usuário, UAC ou permissões do sistema.

Ajustes de otimização trabalham apenas em itens cosmeticamente reversíveis ou
com impacto real documentado, sempre com explicação e desfazer.

---

## 4. Dados pessoais intocáveis

- Nenhuma limpeza toca Documentos, Fotos, Vídeos ou Downloads.
- Limpezas agem em temporários, caches e arquivos do próprio aplicativo.
- Ferramentas de arquivos apenas **listam/sugerem**; exclusão exige escolha e
  confirmação explícita do usuário.
- Para mover/preservar dados, o desinstalador oferece `-KeepData`.

---

## 5. Processos críticos protegidos

Lista minima protegida em qualquer encerramento/limpeza:

`csrss`, `winlogon`, `wininit`, `services`, `lsass`, `smss`, `fontdrvhost`,
`dwm`, `audiodg`.

Regras adicionais:

- Comparação por nome de imagem, sem diferenciar maiúsculas/minúsculas.
- Processos do próprio Carbon Pulse também não são alvo.
- Encerramento sempre por ID do processo (PID) validado, nunca por nome
  amplo que possa casar com o processo errado.
- Sem `taskkill /F` cego: medir, validar, então agir.

---

## 6. Elevação mínima (administrador)

- O app roda como usuário comum.
- Apenas ações que realmente exigem privilégios elevados pedem UAC.
- Cada ação declara `admin: true` no resultado, para a UI avisar antes.
- Nenhum módulo “escala” silenciosamente ou mantém um serviço privilegiado em
  segundo plano.
- O instalador grava somente em **HKCU** (usuário atual) e em
  `%LOCALAPPDATA%`, sem exigir elevação.

---

## 7. API local

- **Bind exclusivo em `127.0.0.1`** (loopback). Nenhuma interface externa.
- **POST exige o header `X-Carbon: 1`**, dificultando requisições acidentais
  disparadas por outras páginas.
- Validação de `payload` e tipos em cada módulo; nada é passado cru para um
  shell.
- Respostas em JSON `{"ok": bool, "message": str, ...dados}`.
- O servidor não expõe filesystem arbitrário: só serve a UI e as rotas
  registradas.

> Observação: qualquer processo local do mesmo usuário pode alcançar uma API em
> loopback. Por isso os módulos validam entradas e nunca permitem comandos
> arbitrários vindos do payload.

---

## 8. Execução de comandos do sistema

Ao chamar PowerShell/WMI/registro:

- Prefira APIs (`winreg`, `subprocess` com lista de argumentos) a concatenar
  strings de shell.
- Nunca interpole texto vindo da UI diretamente em uma linha de comando.
- Use caminhos absolutos e valide se estão dentro das pastas permitidas antes de
  ler, mover ou remover.
- PowerShell com `-NoProfile -NonInteractive` quando não houver interação.
- Timeout em todo subprocesso para evitar travamento da UI.

---

## 9. Instalador e desinstalador

`Installer\Instalar.ps1`:

- Instala em `%LOCALAPPDATA%\Programs\Carbon Pulse` (usuário atual).
- Cria atalhos e a chave HKCU
  `Software\Microsoft\Windows\CurrentVersion\Uninstall\CarbonPulse`.
- `DisplayName` = **Carbon Pulse**, `Publisher` = **@estais_bem_morto**,
  versão **0.15**.
- Não eleva, não grava em `Program Files`, não cria serviço ou tarefa
  agendada.
- Se o app estiver aberto, avisa; com `-Force`, encerra antes de copiar.

`Installer\Desinstalar.ps1`:

- **Guarda de caminho:** só remove a pasta se ela for exatamente
  `%LOCALAPPDATA%\Programs\Carbon Pulse` (caminho resolvido, sem `..`, sem
  raiz de disco, sem perfil do usuário).
- Remove apenas os atalhos criados pelo instalador e a chave HKCU exata.
- `-Force` encerra o app e não pede confirmação.
- `-KeepData` preserva o histórico em `%LOCALAPPDATA%\Carbon Pulse-Data`.
- Nunca toca em outras pastas, outros usuários ou `Program Files`.

---

## 10. Dados e privacidade

- Banco único local `data/carbonpulse.db` em SQLite (WAL).
- Backups em `BACKUP_DIR`; exportações em `EXPORT_DIR`.
- Sem conta, login, sincronização em nuvem ou envio de dados pessoais.
- O usuário pode apagar tudo desinstalando (ou removendo backups/exportações
  manualmente).

---

## 11. Boas práticas para quem desenvolve

- Use `src/core/db.py`, `src/core/paths.py` e `src/core/regutil.py`; não invente
  conexões ou caminhos paralelos.
- Escreva docstring PT-BR e teste em `Tests\test_<modulo>.py`.
- Testes não devem apagar dados reais nem alterar o sistema de verdade sem
  restauração; prefira pastas temporárias e chaves de teste.
- Rode `Tests\test_geral.py` antes de entregar.
- Se um dado não existe, retorne **“Não disponível”**; nunca estime.

---

## 12. Como reportar um problema de segurança

Guarde evidências (mensagem, arquivo, trecho do histórico) e informe **@estais_bem_morto**.
Não abra issues públicas com dados pessoais, caminhos do seu usuário ou conteúdo
de documentos.

**CARBON PULSE v0.15 • @estais_bem_morto**
