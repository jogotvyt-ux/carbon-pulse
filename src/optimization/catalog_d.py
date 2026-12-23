# -*- coding: utf-8 -*-
"""Catálogo de otimizações D do Carbon Pulse (Explorador e interface).

Itens focados no desempenho do Explorador de Arquivos e da interface do
Windows: menos animações, menos conteúdo dinâmico, menos extrações visuais e
diagnóstico somente leitura das extensões do menu de contexto.

Cada item é um dicionário declarativo consumido pelo motor de otimização:

- kind "reg":  aplica os valores de "pairs" no registro (com snapshot/desfazer).
- kind "ps":   executa o PowerShell de "script"; "undo_script" desfaz quando
               a ação é reversível.
- kind "info": conteúdo apenas informativo; não altera nada.

Regras seguidas por este catálogo:
- nada de desativar Defender, Firewall ou Windows Update;
- nenhum comando fictício: todos os valores são configurações reais do
  Windows, com o efeito descrito sem exagero;
- nenhum item apaga arquivos pessoais;
- itens de diagnóstico são somente leitura.
"""

ACTIONS = [
    # ------------------------------------------------------------------
    # Explorador - visual e animações (5)
    # ------------------------------------------------------------------
    {
        "id": "d_reg_explorer_thumbnails_off",
        "cat": "Explorador e interface",
        "title": "Mostrar só ícones no Explorador (sem miniaturas)",
        "desc": "Desliga as miniaturas de imagens, vídeos e PDFs nas pastas; cada arquivo passa a usar apenas o ícone do seu tipo.",
        "tech": r"Grava IconsOnly=1 em HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced, o mesmo valor da opção 'Sempre mostrar ícones, nunca miniaturas' das Opções de Pasta. O Explorador deixa de extrair e desenhar miniaturas ao abrir cada pasta.",
        "benefit": "Pastas com muitas fotos ou vídeos abrem mais rápido e o Explorador usa menos CPU e memória. Em troca, você perde a prévia visual dos arquivos.",
        "risk": "low",
        "admin": False,
        "compat": "Windows 10/11",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (normalmente 0 = miniaturas ativas).",
        "kind": "reg",
        "pairs": [
            {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "name": "IconsOnly", "value": 1, "type": "DWORD"},
        ],
        "status_check": {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "name": "IconsOnly", "expect": 1},
    },
    {
        "id": "d_reg_taskbar_animations_off",
        "cat": "Explorador e interface",
        "title": "Desativar animações da barra de tarefas",
        "desc": "Remove as animações de abertura, minimizar e agrupar janelas na barra de tarefas.",
        "tech": r"Grava TaskbarAnimations=0 em HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced (o padrão é 1). É o mesmo efeito da opção 'Animar a barra de tarefas' das Opções de Desempenho.",
        "benefit": "A barra de tarefas responde mais rápido em máquinas fracas ou com GPU integrada. No Windows 11 o efeito pode ser parcial, pois parte das animações é controlada pelo compositor.",
        "risk": "low",
        "admin": False,
        "compat": "Windows 10/11",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (normalmente 1 = animações ativas).",
        "kind": "reg",
        "pairs": [
            {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "name": "TaskbarAnimations", "value": 0, "type": "DWORD"},
        ],
        "status_check": {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "name": "TaskbarAnimations", "expect": 0},
    },
    {
        "id": "d_reg_listview_effects_off",
        "cat": "Explorador e interface",
        "title": "Desativar sombras e seleção translúcida",
        "desc": "Remove a sombra dos rótulos de ícones e o retângulo de seleção transparente do Explorador e da área de trabalho.",
        "tech": r"Grava ListviewShadow=0 e ListviewAlphaSelect=0 em HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced. São os mesmos valores de 'Mostrar sombras sob janelas' e 'Mostrar retângulo de seleção transparente' das Opções de Desempenho.",
        "benefit": "Menos trabalho de composição ao selecionar, arrastar e desenhar listas grandes de arquivos. O visual fica mais simples e chapado.",
        "risk": "low",
        "admin": False,
        "compat": "Windows 10/11",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (normalmente 1 nos dois valores).",
        "kind": "reg",
        "pairs": [
            {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "name": "ListviewShadow", "value": 0, "type": "DWORD"},
            {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "name": "ListviewAlphaSelect", "value": 0, "type": "DWORD"},
        ],
        "status_check": {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "name": "ListviewShadow", "expect": 0},
    },
    {
        "id": "d_reg_drag_full_windows_off",
        "cat": "Explorador e interface",
        "title": "Arrastar janela apenas pela moldura",
        "desc": "Enquanto você move ou redimensiona uma janela, mostra só o contorno em vez de redesenhar o conteúdo.",
        "tech": r"Grava DragFullWindows='0' (REG_SZ) em HKCU\Control Panel\Desktop. É o mesmo valor de 'Mostrar conteúdo da janela ao arrastar' nas Opções de Desempenho.",
        "benefit": "Arrastar e redimensionar fica mais fluido em telas grandes, com GPU fraca ou Remote Desktop. Em troca, você não vê o conteúdo durante o movimento.",
        "risk": "low",
        "admin": False,
        "compat": "Windows 10/11",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (normalmente '1' = conteúdo visível ao arrastar).",
        "kind": "reg",
        "pairs": [
            {"hive": "HKCU", "subkey": r"Control Panel\Desktop", "name": "DragFullWindows", "value": "0", "type": "SZ"},
        ],
        "status_check": {"hive": "HKCU", "subkey": r"Control Panel\Desktop", "name": "DragFullWindows", "expect": "0"},
    },
    {
        "id": "d_reg_aero_peek_off",
        "cat": "Explorador e interface",
        "title": "Desativar a espiada da área de trabalho (Aero Peek)",
        "desc": "Impede que o Windows prepare uma prévia da área de trabalho quando o mouse passa pelo botão 'Mostrar área de trabalho'.",
        "tech": r"Grava EnableAeroPeek=0 em HKCU\Software\Microsoft\Windows\DWM. O Gerenciador de Janelas deixa de compor a prévia em miniatura do desktop ao passar o mouse no canto da barra de tarefas.",
        "benefit": "Menos trabalho do compositor em cada passada de mouse pelo canto. Útil em máquinas com GPU integrada; o botão continua minimizando as janelas com clique.",
        "risk": "low",
        "admin": False,
        "compat": "Windows 10/11",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (normalmente 1 = espiada ativa).",
        "kind": "reg",
        "pairs": [
            {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\DWM", "name": "EnableAeroPeek", "value": 0, "type": "DWORD"},
        ],
        "status_check": {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\DWM", "name": "EnableAeroPeek", "expect": 0},
    },

    # ------------------------------------------------------------------
    # Explorador - resposta e conteúdo dinâmico (7)
    # ------------------------------------------------------------------
    {
        "id": "d_reg_mouse_hover_time_fast",
        "cat": "Explorador e interface",
        "title": "Resposta rápida ao passar o mouse (100 ms)",
        "desc": "Define em 100 ms a espera antes de dicas e prévias aparecerem sob o ponteiro (o padrão do Windows é 400 ms).",
        "tech": r"Grava MouseHoverTime='100' (REG_SZ) em HKCU\Control Panel\Mouse. O valor é o tempo, em milissegundos, que o ponteiro precisa ficar parado antes do shell disparar eventos de hover (dicas, prévias da barra de tarefas).",
        "benefit": "A interface parece responder na hora ao apontar para botões e itens da barra de tarefas. Não altera a velocidade nem a aceleração do ponteiro. Se o seu sistema já usa um valor menor que 100, não aplique este ajuste.",
        "risk": "low",
        "admin": False,
        "compat": "Windows 10/11",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (normalmente '400').",
        "kind": "reg",
        "pairs": [
            {"hive": "HKCU", "subkey": r"Control Panel\Mouse", "name": "MouseHoverTime", "value": "100", "type": "SZ"},
        ],
        "status_check": {"hive": "HKCU", "subkey": r"Control Panel\Mouse", "name": "MouseHoverTime", "expect": "100"},
    },
    {
        "id": "d_reg_explorer_infotips_off",
        "cat": "Explorador e interface",
        "title": "Desativar descrições pop-up do Explorador",
        "desc": "Deixa de exibir a caixa com nome, tipo, tamanho e data ao passar o mouse sobre arquivos e pastas.",
        "tech": r"Grava ShowInfoTip=0 em HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced. É o mesmo valor de 'Mostrar descrição pop-up para itens de pasta e área de trabalho' nas Opções de Pasta.",
        "benefit": "O shell deixa de montar a descrição a cada hover, o que pesa em pastas com muitos itens ou em unidades de rede. Em troca, você perde o resumo do arquivo.",
        "risk": "low",
        "admin": False,
        "compat": "Windows 10/11",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (normalmente 1 = descrições ativas).",
        "kind": "reg",
        "pairs": [
            {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "name": "ShowInfoTip", "value": 0, "type": "DWORD"},
        ],
        "status_check": {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "name": "ShowInfoTip", "expect": 0},
    },
    {
        "id": "d_reg_explorer_separate_process",
        "cat": "Explorador e interface",
        "title": "Abrir janelas do Explorador em processo separado",
        "desc": "Cada janela do Explorador passa a rodar no seu próprio processo, isolada da barra de tarefas e do desktop.",
        "tech": r"Grava SeparateProcess=1 em HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced. É o mesmo valor de 'Executar janelas do Explorador em processo separado' nas Opções de Pasta.",
        "benefit": "Uma pasta travada (HD lento, rede ou unidade desconectada) deixa de congelar a barra de tarefas e o desktop inteiros. Em troca, cada janela aberta consome um pouco mais de RAM.",
        "risk": "low",
        "admin": False,
        "compat": "Windows 10/11",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (normalmente 0 = um único processo do Explorador).",
        "kind": "reg",
        "pairs": [
            {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "name": "SeparateProcess", "value": 1, "type": "DWORD"},
        ],
        "status_check": {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "name": "SeparateProcess", "expect": 1},
    },
    {
        "id": "d_reg_windows_tips_off",
        "cat": "Explorador e interface",
        "title": "Desativar dicas de inicialização do Windows",
        "desc": "Impede que o Windows baixe e exiba dicas e sugestões enquanto você usa o sistema.",
        "tech": r"Grava SoftLandingEnabled=0 e SubscribedContent-310093Enabled=0 em HKCU\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager. São os valores de 'Obter dicas e sugestões ao usar o Windows'.",
        "benefit": "Menos conteúdo baixado em segundo plano e menos janelas de dica aparecendo depois do logon.",
        "risk": "low",
        "admin": False,
        "compat": "Windows 10/11",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (normalmente 1 nos dois valores).",
        "kind": "reg",
        "pairs": [
            {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager", "name": "SoftLandingEnabled", "value": 0, "type": "DWORD"},
            {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager", "name": "SubscribedContent-310093Enabled", "value": 0, "type": "DWORD"},
        ],
        "status_check": {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager", "name": "SoftLandingEnabled", "expect": 0},
    },
    {
        "id": "d_reg_lock_screen_tips_off",
        "cat": "Explorador e interface",
        "title": "Desativar dicas da tela de bloqueio",
        "desc": "Remove as dicas e o texto de curiosidades que o Windows Spotlight mostra sobre o papel de parede da tela de bloqueio.",
        "tech": r"Grava SubscribedContent-338387Enabled=0 e RotatingLockScreenOverlayEnabled=0 em HKCU\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager. O papel de parede do Spotlight continua, mas o overlay de dicas deixa de ser baixado e desenhado.",
        "benefit": "Menos conteúdo atualizado em segundo plano e uma tela de bloqueio mais limpa.",
        "risk": "low",
        "admin": False,
        "compat": "Windows 10/11 com Windows Spotlight na tela de bloqueio",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (normalmente 1 nos dois valores).",
        "kind": "reg",
        "pairs": [
            {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager", "name": "SubscribedContent-338387Enabled", "value": 0, "type": "DWORD"},
            {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager", "name": "RotatingLockScreenOverlayEnabled", "value": 0, "type": "DWORD"},
        ],
        "status_check": {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager", "name": "SubscribedContent-338387Enabled", "expect": 0},
    },
    {
        "id": "d_reg_start_recommendations_off",
        "cat": "Explorador e interface",
        "title": "Desativar recomendações do menu Iniciar",
        "desc": "Remove a seção de recomendações (dicas, apps promovidos e conteúdos) do menu Iniciar do Windows 11.",
        "tech": r"Grava Start_IrisRecommendations=0 em HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced. O menu Iniciar deixa de pedir e exibir os cartões de recomendação.",
        "benefit": "O Iniciar carrega menos conteúdo e abre mais direto para os apps fixados e a lista de programas.",
        "risk": "low",
        "admin": False,
        "compat": "Windows 11",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (normalmente 1 = recomendações ativas).",
        "kind": "reg",
        "pairs": [
            {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "name": "Start_IrisRecommendations", "value": 0, "type": "DWORD"},
        ],
        "status_check": {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "name": "Start_IrisRecommendations", "expect": 0},
    },
    {
        "id": "d_reg_balloon_tips_off",
        "cat": "Explorador e interface",
        "title": "Desativar balões de notificação do shell",
        "desc": "Impede o Explorador de exibir balões de aviso perto da bandeja do sistema.",
        "tech": r"Grava EnableBalloonTips=0 em HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced. O shell deixa de criar balões para avisos de cópia, conexão e erros leves.",
        "benefit": "Menos elementos sendo desenhados sobre a barra de tarefas e menos interrupções. No Windows 10/11 a maioria dos avisos já virou notificação central, então o efeito é parcial.",
        "risk": "low",
        "admin": False,
        "compat": "Windows 10/11 (efeito parcial)",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (normalmente 1 = balões ativos).",
        "kind": "reg",
        "pairs": [
            {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "name": "EnableBalloonTips", "value": 0, "type": "DWORD"},
        ],
        "status_check": {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "name": "EnableBalloonTips", "expect": 0},
    },

    # ------------------------------------------------------------------
    # Diagnóstico (1)
    # ------------------------------------------------------------------
    {
        "id": "d_ps_list_shell_extensions",
        "cat": "Explorador e interface",
        "title": "Listar extensões do menu de contexto",
        "desc": "Mostra as extensões registradas no clique direito, com nome, CLSID e onde atuam.",
        "tech": r"Lê as chaves ContextMenuHandlers de HKCR (arquivos, pastas e fundo de pasta) e cruza cada CLSID com a lista Shell Extensions\Approved, que guarda o nome amigável da extensão. Apenas leitura.",
        "benefit": "Ajuda a identificar a extensão de terceiros que deixa o clique direito lento antes de desinstalá-la.",
        "risk": "low",
        "admin": False,
        "compat": "Windows 10/11",
        "undoable": False,
        "undoHow": "N/A: apenas leitura, nada é alterado.",
        "kind": "ps",
        "script": r"""$approved = @{}
foreach ($path in @(
  'HKCU:\Software\Microsoft\Windows\CurrentVersion\Shell Extensions\Approved',
  'HKLM:\Software\Microsoft\Windows\CurrentVersion\Shell Extensions\Approved'
)) {
  if (Test-Path $path) {
    foreach ($prop in (Get-ItemProperty -Path $path).PSObject.Properties) {
      if ($prop.Name -match '^\{[0-9A-Fa-f-]{36}\}$') { $approved[$prop.Name] = $prop.Value }
    }
  }
}
$bases = @(
  'Registry::HKEY_CLASSES_ROOT\*\shellex\ContextMenuHandlers',
  'Registry::HKEY_CLASSES_ROOT\Directory\shellex\ContextMenuHandlers',
  'Registry::HKEY_CLASSES_ROOT\Directory\Background\shellex\ContextMenuHandlers',
  'Registry::HKEY_CLASSES_ROOT\Folder\shellex\ContextMenuHandlers'
)
$rows = foreach ($base in $bases) {
  if (Test-Path $base) {
    foreach ($child in Get-ChildItem -Path $base -ErrorAction SilentlyContinue) {
      $clsid = (Get-ItemProperty -Path $child.PSPath -ErrorAction SilentlyContinue).'(default)'
      [pscustomobject]@{
        Local = $base.Replace('Registry::HKEY_CLASSES_ROOT', 'HKCR')
        Extensao = $child.PSChildName
        CLSID = $clsid
        Nome = $approved[$clsid]
      }
    }
  }
}
if ($rows) {
  $rows | Sort-Object Local, Extensao | Format-Table -AutoSize
} else {
  Write-Output 'Nenhuma extensao de menu de contexto encontrada.'
}""",
    },
]
