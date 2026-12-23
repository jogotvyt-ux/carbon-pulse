"""Catálogo de otimizações C do Carbon Pulse (privacidade e telemetria).

Itens que reduzem coleta de dados, anúncios, sugestões e rastreamento do
Windows, com snapshot do registro e desfazer quando possível.

Cada item é um dicionário declarativo consumido pelo motor de otimização:

- kind "reg":  aplica os valores de "pairs" no registro (com snapshot/desfazer).
- kind "ps":   executa o PowerShell de "script"; "undo_script" desfaz quando
               a ação é reversível.
- kind "info": conteúdo apenas informativo; não altera nada.

Regras seguidas por este catálogo:
- nada de desativar Defender, Firewall ou Windows Update;
- nada de apagar arquivos pessoais;
- todo ajuste de registro tem status_check para o motor validar o estado;
- os textos descrevem só o efeito real da configuração, sem promessa
  inventada de ganho.
"""

ACTIONS = [
    # ------------------------------------------------------------------
    # Privacidade e telemetria (13)
    # ------------------------------------------------------------------
    {
        "id": "c_reg_recall_ai_off",
        "cat": "Privacidade e telemetria",
        "title": "Desativar o Recall (histórico visual por IA)",
        "desc": "Impede o Recall de guardar capturas da tela e analisá-las com IA.",
        "tech": r"DisableAIDataAnalysis=1 nas políticas de máquina e de usuário de WindowsAI desliga a análise de dados por IA que alimenta o Recall, recurso que tira capturas periódicas da tela para um histórico pesquisável.",
        "benefit": "Nenhuma captura da tela é guardada nem indexada pelo Recall. O recurso deixa de estar disponível, inclusive para busca no histórico.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 11 24H2+ com Recall; em versões sem o recurso a política não tem efeito",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (normalmente valor ausente = política não definida).",
        "kind": "reg",
        "pairs": [
            {"hive": "HKLM", "subkey": r"SOFTWARE\Policies\Microsoft\Windows\WindowsAI", "name": "DisableAIDataAnalysis", "value": 1, "type": "DWORD"},
            {"hive": "HKCU", "subkey": r"Software\Policies\Microsoft\Windows\WindowsAI", "name": "DisableAIDataAnalysis", "value": 1, "type": "DWORD"},
        ],
        "status_check": {"hive": "HKLM", "subkey": r"SOFTWARE\Policies\Microsoft\Windows\WindowsAI", "name": "DisableAIDataAnalysis", "expect": 1},
    },
    {
        "id": "c_reg_tailored_experiences_off",
        "cat": "Privacidade e telemetria",
        "title": "Desativar experiências personalizadas por diagnóstico",
        "desc": "Impede a Microsoft de usar dados de diagnóstico para personalizar dicas e anúncios.",
        "tech": r"TailoredExperiencesWithDiagnosticDataEnabled=0 em HKCU\Software\Microsoft\Windows\CurrentVersion\Privacy desliga as experiências personalizadas do usuário; a política DisableTailoredExperiencesWithDiagnosticData=1 força o mesmo para a máquina inteira.",
        "benefit": "Os dados de diagnóstico deixam de ser usados para personalizar conteúdo promocional, dicas e recomendações.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10/11",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (normalmente 1 no usuário e valor ausente na política).",
        "kind": "reg",
        "pairs": [
            {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\CurrentVersion\Privacy", "name": "TailoredExperiencesWithDiagnosticDataEnabled", "value": 0, "type": "DWORD"},
            {"hive": "HKLM", "subkey": r"SOFTWARE\Policies\Microsoft\Windows\Privacy", "name": "DisableTailoredExperiencesWithDiagnosticData", "value": 1, "type": "DWORD"},
        ],
        "status_check": {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\CurrentVersion\Privacy", "name": "TailoredExperiencesWithDiagnosticDataEnabled", "expect": 0},
    },
    {
        "id": "c_reg_inking_typing_off",
        "cat": "Privacidade e telemetria",
        "title": "Desativar personalização de escrita e digitação",
        "desc": "Impede a coleta de texto, tinta e contatos para o dicionário personalizado.",
        "tech": r"RestrictImplicitTextCollection=1 e RestrictImplicitInkCollection=1 em HKCU\Software\Microsoft\InputPersonalization bloqueiam a coleta implícita de texto e tinta; TrainedDataStore\HarvestContacts=0 impede o uso dos nomes da agenda no reconhecimento.",
        "benefit": "Menos dados sobre o que você digita e escreve ficam guardados. A correção e a sugestão de palavras ficam menos adaptadas ao seu uso.",
        "risk": "low",
        "admin": False,
        "compat": "Windows 10/11",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (normalmente 0 nas restrições e 1 em HarvestContacts).",
        "kind": "reg",
        "pairs": [
            {"hive": "HKCU", "subkey": r"Software\Microsoft\InputPersonalization", "name": "RestrictImplicitTextCollection", "value": 1, "type": "DWORD"},
            {"hive": "HKCU", "subkey": r"Software\Microsoft\InputPersonalization", "name": "RestrictImplicitInkCollection", "value": 1, "type": "DWORD"},
            {"hive": "HKCU", "subkey": r"Software\Microsoft\InputPersonalization\TrainedDataStore", "name": "HarvestContacts", "value": 0, "type": "DWORD"},
        ],
        "status_check": {"hive": "HKCU", "subkey": r"Software\Microsoft\InputPersonalization", "name": "RestrictImplicitTextCollection", "expect": 1},
    },
    {
        "id": "c_reg_typing_insights_off",
        "cat": "Privacidade e telemetria",
        "title": "Desativar insights de digitação (TIPC)",
        "desc": "Desliga a coleta de dados de digitação usada para melhorar sugestões de texto.",
        "tech": r"Enabled=0 em HKCU\Software\Microsoft\Input\TIPC desliga o processamento de insights de digitação, que registra padrões de uso do teclado para aprimorar sugestões.",
        "benefit": "O Windows deixa de coletar dados sobre o que é digitado. As sugestões de texto ficam menos ajustadas ao seu estilo.",
        "risk": "low",
        "admin": False,
        "compat": "Windows 10/11",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (normalmente 1 = insights ativos).",
        "kind": "reg",
        "pairs": [
            {"hive": "HKCU", "subkey": r"Software\Microsoft\Input\TIPC", "name": "Enabled", "value": 0, "type": "DWORD"},
        ],
        "status_check": {"hive": "HKCU", "subkey": r"Software\Microsoft\Input\TIPC", "name": "Enabled", "expect": 0},
    },
    {
        "id": "c_reg_online_speech_off",
        "cat": "Privacidade e telemetria",
        "title": "Desativar reconhecimento de fala online",
        "desc": "Impede o envio de áudio de voz para reconhecimento na nuvem.",
        "tech": r"HasAccepted=0 em HKCU\Software\Microsoft\Speech_OneCore\Settings\OnlineSpeechPrivacy equivale a recusar o reconhecimento de fala online, em que o áudio é enviado aos serviços da Microsoft em vez de ser processado só no PC.",
        "benefit": "Áudio de voz deixa de ser enviado para a nuvem. Ditado e comandos de voz integrados passam a depender do que existe localmente.",
        "risk": "low",
        "admin": False,
        "compat": "Windows 10/11",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (normalmente 1 = fala online aceita).",
        "kind": "reg",
        "pairs": [
            {"hive": "HKCU", "subkey": r"Software\Microsoft\Speech_OneCore\Settings\OnlineSpeechPrivacy", "name": "HasAccepted", "value": 0, "type": "DWORD"},
        ],
        "status_check": {"hive": "HKCU", "subkey": r"Software\Microsoft\Speech_OneCore\Settings\OnlineSpeechPrivacy", "name": "HasAccepted", "expect": 0},
    },
    {
        "id": "c_reg_consumer_content_policy_off",
        "cat": "Privacidade e telemetria",
        "title": "Bloquear conteúdo promocional do Windows por política",
        "desc": "Desliga apps promovidos, Spotlight, sugestões de terceiros e a tela de boas-vindas.",
        "tech": r"As políticas de CloudContent (DisableWindowsConsumerFeatures, DisableWindowsSpotlightFeatures, DisableThirdPartySuggestions e DisableSoftLanding) definem em nível de máquina o que o Windows 10/11 pode baixar e exibir: apps promovidos, conteúdo do Spotlight, sugestões de terceiros e a apresentação após atualizações.",
        "benefit": "Menos anúncios, dicas e apps empurrados pelo sistema, inclusive para outros usuários do PC.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10/11 Pro/Enterprise (edições Home podem ignorar políticas)",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (normalmente valores ausentes = conteúdo permitido).",
        "kind": "reg",
        "pairs": [
            {"hive": "HKLM", "subkey": r"SOFTWARE\Policies\Microsoft\Windows\CloudContent", "name": "DisableWindowsConsumerFeatures", "value": 1, "type": "DWORD"},
            {"hive": "HKLM", "subkey": r"SOFTWARE\Policies\Microsoft\Windows\CloudContent", "name": "DisableWindowsSpotlightFeatures", "value": 1, "type": "DWORD"},
            {"hive": "HKLM", "subkey": r"SOFTWARE\Policies\Microsoft\Windows\CloudContent", "name": "DisableThirdPartySuggestions", "value": 1, "type": "DWORD"},
            {"hive": "HKLM", "subkey": r"SOFTWARE\Policies\Microsoft\Windows\CloudContent", "name": "DisableSoftLanding", "value": 1, "type": "DWORD"},
        ],
        "status_check": {"hive": "HKLM", "subkey": r"SOFTWARE\Policies\Microsoft\Windows\CloudContent", "name": "DisableWindowsConsumerFeatures", "expect": 1},
    },
    {
        "id": "c_reg_lock_screen_spotlight_off",
        "cat": "Privacidade e telemetria",
        "title": "Desativar o Spotlight da tela de bloqueio",
        "desc": "Para o download de imagens, dicas e fatos da Microsoft na tela de bloqueio.",
        "tech": r"RotatingLockScreenEnabled=0 e RotatingLockScreenOverlayEnabled=0 em HKCU\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager desligam o Windows Spotlight da tela de bloqueio, que baixa conteúdo da internet.",
        "benefit": "Tela de bloqueio sem conteúdo baixado da rede e sem dicas promocionais; pode usar uma imagem fixa.",
        "risk": "low",
        "admin": False,
        "compat": "Windows 10/11",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (normalmente 1 = Spotlight ativo).",
        "kind": "reg",
        "pairs": [
            {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager", "name": "RotatingLockScreenEnabled", "value": 0, "type": "DWORD"},
            {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager", "name": "RotatingLockScreenOverlayEnabled", "value": 0, "type": "DWORD"},
        ],
        "status_check": {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager", "name": "RotatingLockScreenEnabled", "expect": 0},
    },
    {
        "id": "c_reg_start_recommendations_off",
        "cat": "Privacidade e telemetria",
        "title": "Remover recomendações do menu Iniciar",
        "desc": "Desliga a área de recomendações de dicas, atalhos e apps novos do Iniciar.",
        "tech": r"Start_IrisRecommendations=0 em HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced desliga as recomendações do menu Iniciar do Windows 11.",
        "benefit": "Menu Iniciar mais limpo, sem sugestões promovidas de apps e serviços.",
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
        "id": "c_reg_location_user_deny",
        "cat": "Privacidade e telemetria",
        "title": "Negar localização ao usuário e aos apps",
        "desc": "Bloqueia a localização no escopo do usuário e força a negação por política.",
        "tech": r"Value='Deny' em HKCU\Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\location nega o acesso do usuário; LetAppsAccessLocation=2 em HKLM\SOFTWARE\Policies\Microsoft\Windows\AppPrivacy é a política 'Forçar negação' para apps.",
        "benefit": "Apps não recebem a sua posição. Encontre meu dispositivo, ajuste automático de fuso e clima por localização podem deixar de funcionar.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10/11",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (normalmente 'Allow' no usuário e valor ausente na política).",
        "kind": "reg",
        "pairs": [
            {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\location", "name": "Value", "value": "Deny", "type": "SZ"},
            {"hive": "HKLM", "subkey": r"SOFTWARE\Policies\Microsoft\Windows\AppPrivacy", "name": "LetAppsAccessLocation", "value": 2, "type": "DWORD"},
        ],
        "status_check": {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\location", "name": "Value", "expect": "Deny"},
    },
    {
        "id": "c_reg_background_apps_policy_off",
        "cat": "Privacidade e telemetria",
        "title": "Bloquear apps em segundo plano por política",
        "desc": "Impede apps da Store de continuarem rodando em segundo plano para todos os usuários.",
        "tech": r"LetAppsRunInBackground=2 em HKLM\SOFTWARE\Policies\Microsoft\Windows\AppPrivacy é a política 'Forçar negação' do acesso de apps em segundo plano; é diferente do ajuste por usuário em BackgroundAccessApplications.",
        "benefit": "Menos apps residentes consumindo RAM, CPU e rede quando você não os usa. Notificações de apps em segundo plano param.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10/11 (apps UWP/MSIX)",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (normalmente 0 = controle do usuário).",
        "kind": "reg",
        "pairs": [
            {"hive": "HKLM", "subkey": r"SOFTWARE\Policies\Microsoft\Windows\AppPrivacy", "name": "LetAppsRunInBackground", "value": 2, "type": "DWORD"},
        ],
        "status_check": {"hive": "HKLM", "subkey": r"SOFTWARE\Policies\Microsoft\Windows\AppPrivacy", "name": "LetAppsRunInBackground", "expect": 2},
    },
    {
        "id": "c_reg_setting_sync_off",
        "cat": "Privacidade e telemetria",
        "title": "Desativar sincronização de configurações",
        "desc": "Impede o envio e o download de ajustes e credenciais pela conta Microsoft.",
        "tech": r"DisableSettingSync=2 em HKLM\SOFTWARE\Policies\Microsoft\Windows\SettingSync desliga a sincronização (tema, idioma, senhas, preferências); DisableSettingSyncUserOverride=1 impede reativar nas Configurações.",
        "benefit": "Seus ajustes e credenciais salvos deixam de subir para a conta Microsoft e de ser baixados em outros PCs. Você perde a conveniência da sincronização.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10/11 Pro/Enterprise (edições Home podem ignorar políticas)",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (normalmente valores ausentes = sincronização permitida).",
        "kind": "reg",
        "pairs": [
            {"hive": "HKLM", "subkey": r"SOFTWARE\Policies\Microsoft\Windows\SettingSync", "name": "DisableSettingSync", "value": 2, "type": "DWORD"},
            {"hive": "HKLM", "subkey": r"SOFTWARE\Policies\Microsoft\Windows\SettingSync", "name": "DisableSettingSyncUserOverride", "value": 1, "type": "DWORD"},
        ],
        "status_check": {"hive": "HKLM", "subkey": r"SOFTWARE\Policies\Microsoft\Windows\SettingSync", "name": "DisableSettingSync", "expect": 2},
    },
    {
        "id": "c_ps_compat_appraiser_task_off",
        "cat": "Privacidade e telemetria",
        "title": "Desativar tarefas de compatibilidade e telemetria",
        "desc": "Desliga as tarefas Microsoft Compatibility Appraiser e ProgramDataUpdater.",
        "tech": r"Disable-ScheduledTask nas tarefas agendadas \Microsoft\Windows\Application Experience\Microsoft Compatibility Appraiser e ProgramDataUpdater, que coletam dados de compatibilidade de programas e os enviam ao serviço de telemetria.",
        "benefit": "Interrompe uma fonte real de coleta e o uso de CPU/disco em segundo plano. A avaliação automática de compatibilidade de apps antigos deixa de rodar.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10/11",
        "undoable": True,
        "undoHow": "O undo_script reabilita as tarefas agendadas.",
        "kind": "ps",
        "script": r"""$tasks = @(
  @{ Path = '\Microsoft\Windows\Application Experience\'; Name = 'Microsoft Compatibility Appraiser' },
  @{ Path = '\Microsoft\Windows\Application Experience\'; Name = 'ProgramDataUpdater' }
)
foreach ($t in $tasks) {
  Disable-ScheduledTask -TaskPath $t.Path -TaskName $t.Name -ErrorAction SilentlyContinue | Out-Null
}
Write-Output 'Tarefas de compatibilidade/telemetria desativadas.'""",
        "undo_script": r"""$tasks = @(
  @{ Path = '\Microsoft\Windows\Application Experience\'; Name = 'Microsoft Compatibility Appraiser' },
  @{ Path = '\Microsoft\Windows\Application Experience\'; Name = 'ProgramDataUpdater' }
)
foreach ($t in $tasks) {
  Enable-ScheduledTask -TaskPath $t.Path -TaskName $t.Name -ErrorAction SilentlyContinue | Out-Null
}
Write-Output 'Tarefas de compatibilidade/telemetria reativadas.'""",
    },
    {
        "id": "c_ps_ceip_tasks_off",
        "cat": "Privacidade e telemetria",
        "title": "Desativar tarefas do CEIP",
        "desc": "Desliga as tarefas Consolidator e UsbCeip do programa de experiência do usuário.",
        "tech": r"Disable-ScheduledTask nas tarefas \Microsoft\Windows\Customer Experience Improvement Program\Consolidator e UsbCeip, que consolidam dados de uso e de dispositivos USB para envio à Microsoft. Se a tarefa não existir na edição, nada é alterado.",
        "benefit": "Menos coleta e envio de dados de uso em segundo plano.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10/11 (as tarefas podem não existir em todas as edições)",
        "undoable": True,
        "undoHow": "O undo_script reabilita as tarefas agendadas.",
        "kind": "ps",
        "script": r"""$tasks = @(
  @{ Path = '\Microsoft\Windows\Customer Experience Improvement Program\'; Name = 'Consolidator' },
  @{ Path = '\Microsoft\Windows\Customer Experience Improvement Program\'; Name = 'UsbCeip' }
)
foreach ($t in $tasks) {
  Disable-ScheduledTask -TaskPath $t.Path -TaskName $t.Name -ErrorAction SilentlyContinue | Out-Null
}
Write-Output 'Tarefas do CEIP desativadas.'""",
        "undo_script": r"""$tasks = @(
  @{ Path = '\Microsoft\Windows\Customer Experience Improvement Program\'; Name = 'Consolidator' },
  @{ Path = '\Microsoft\Windows\Customer Experience Improvement Program\'; Name = 'UsbCeip' }
)
foreach ($t in $tasks) {
  Enable-ScheduledTask -TaskPath $t.Path -TaskName $t.Name -ErrorAction SilentlyContinue | Out-Null
}
Write-Output 'Tarefas do CEIP reativadas.'""",
    },
]
