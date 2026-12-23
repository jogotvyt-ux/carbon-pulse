"""Catálogo de otimizações F do Carbon Pulse (manutenção e limpeza segura).

Itens de manutenção focados em ajustes reversíveis e limpezas que o próprio
Windows recria ou descarta, sem tocar em Defender, Firewall, Windows Update ou
no serviço SysMain.

Cada item é um dicionário declarativo consumido pelo motor de otimização:

- kind "reg":  aplica os valores de "pairs" no registro (com snapshot/desfazer).
- kind "ps":   executa o PowerShell de "script"; "undo_script" desfaz quando
               a ação é reversível.
- kind "info": conteúdo apenas informativo; não altera nada.

Regras seguidas por este catálogo:
- ids prefixados com "f_" e exclusivos deste catálogo;
- nada de desativar Defender, Firewall, Windows Update ou o SysMain;
- nada de desligar a Restauração do Sistema;
- limpezas declaram undoable=false com o motivo honesto quando o conteúdo
  removido é descartável (caches e filas), e ajustes declaram snapshot/undo;
- relatórios de diagnóstico são somente leitura;
- nenhum ganho é prometido: o texto descreve o que o ajuste realmente faz.
"""

ACTIONS = [
    # ------------------------------------------------------------------
    # Manutenção do shell e do sistema
    # ------------------------------------------------------------------
    {
        "id": "f_reg_icon_cache_size",
        "cat": "Ajustes avançados e manutenção",
        "title": "Aumentar o cache de ícones do Explorer",
        "desc": "Eleva o limite de ícones que o shell mantém em cache, reduzindo a extração repetida dos ícones dos executáveis.",
        "tech": r"Grava Max Cached Icons='4096' (REG_SZ) em HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer. O shell lê esse limite ao montar o cache de ícones; o valor histórico padrão é 500. No Windows 10/11 o cache também usa os arquivos iconcache_*.db, então o efeito varia conforme a versão.",
        "benefit": "Com muitos programas instalados, o Explorer deixa de descartar e reextrair ícones o tempo todo. O ganho real depende da versão do Windows.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10/11",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (valor original, normalmente 500 ou ausente).",
        "kind": "reg",
        "pairs": [
            {"hive": "HKLM", "subkey": r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer", "name": "Max Cached Icons", "value": "4096", "type": "SZ"},
        ],
        "status_check": {"hive": "HKLM", "subkey": r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer", "name": "Max Cached Icons", "expect": "4096"},
    },
    {
        "id": "f_reg_services_pipe_timeout",
        "cat": "Ajustes avançados e manutenção",
        "title": "Aumentar o tempo limite de início dos serviços",
        "desc": "Dá mais tempo para serviços lentos sinalizarem que iniciaram, evitando falsas falhas na inicialização.",
        "tech": r"Grava ServicesPipeTimeout=60000 (ms) em HKLM\SYSTEM\CurrentControlSet\Control. É o tempo que o gerenciador de serviços espera pelo sinal de 'iniciado' de cada serviço; o padrão é 30000 ms.",
        "benefit": "Serviços lentos (antivírus de terceiros, drivers) têm mais chance de iniciar sem serem marcados como falha. Em compensação, o boot pode demorar mais quando um serviço trava de verdade.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10/11",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (valor original, normalmente 30000).",
        "kind": "reg",
        "pairs": [
            {"hive": "HKLM", "subkey": r"SYSTEM\CurrentControlSet\Control", "name": "ServicesPipeTimeout", "value": 60000, "type": "DWORD"},
        ],
        "status_check": {"hive": "HKLM", "subkey": r"SYSTEM\CurrentControlSet\Control", "name": "ServicesPipeTimeout", "expect": 60000},
    },
    {
        "id": "f_reg_wer_dont_show_ui",
        "cat": "Privacidade e manutenção",
        "title": "Ocultar a janela de erro de programa",
        "desc": "Impede o aviso 'O programa parou de funcionar' de interromper o uso, sem desligar a coleta de relatórios.",
        "tech": r"DontShowUI=1 em HKCU\Software\Microsoft\Windows\Windows Error Reporting. A interface do Windows Error Reporting deixa de aparecer; a coleta dos relatórios continua, a menos que o WER também seja desativado em outro ajuste.",
        "benefit": "Menos interrupções quando um app fecha inesperadamente. Os relatórios continuam sendo gerados para diagnóstico.",
        "risk": "low",
        "admin": False,
        "compat": "Windows 10/11",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (normalmente valor ausente = janela exibida).",
        "kind": "reg",
        "pairs": [
            {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\Windows Error Reporting", "name": "DontShowUI", "value": 1, "type": "DWORD"},
        ],
        "status_check": {"hive": "HKCU", "subkey": r"Software\Microsoft\Windows\Windows Error Reporting", "name": "DontShowUI", "expect": 1},
    },
    {
        "id": "f_reg_long_paths_on",
        "cat": "Ajustes avançados e manutenção",
        "title": "Habilitar caminhos longos acima de 260 caracteres",
        "desc": "Remove o limite legado de 260 caracteres para aplicativos que declaram suporte a caminhos longos.",
        "tech": r"LongPathsEnabled=1 em HKLM\SYSTEM\CurrentControlSet\Control\FileSystem. O limite clássico MAX_PATH continua para programas antigos; só apps com manifesto ou chamada de API compatível aproveitam.",
        "benefit": "Evita erros ao copiar, mover ou apagar pastas com caminhos profundos em programas compatíveis.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10 1607+ / Windows 11 (o app precisa ser compatível)",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (normalmente 0 = limite clássico).",
        "kind": "reg",
        "pairs": [
            {"hive": "HKLM", "subkey": r"SYSTEM\CurrentControlSet\Control\FileSystem", "name": "LongPathsEnabled", "value": 1, "type": "DWORD"},
        ],
        "status_check": {"hive": "HKLM", "subkey": r"SYSTEM\CurrentControlSet\Control\FileSystem", "name": "LongPathsEnabled", "expect": 1},
    },
    {
        "id": "f_reg_ceip_policy_off",
        "cat": "Privacidade e manutenção",
        "title": "Desativar o CEIP por política",
        "desc": "Desliga a coleta do Programa de Experiência do Cliente onde a política é respeitada.",
        "tech": r"CEIPEnable=0 em HKLM\SOFTWARE\Policies\Microsoft\SQMClient\Windows. O CEIP coleta dados de uso e qualidade do Windows; a política zera a participação.",
        "benefit": "Menos coleta e envio de dados de uso em segundo plano.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10/11 (políticas podem ser ignoradas em edições Home)",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (normalmente valor ausente = CEIP conforme a edição).",
        "kind": "reg",
        "pairs": [
            {"hive": "HKLM", "subkey": r"SOFTWARE\Policies\Microsoft\SQMClient\Windows", "name": "CEIPEnable", "value": 0, "type": "DWORD"},
        ],
        "status_check": {"hive": "HKLM", "subkey": r"SOFTWARE\Policies\Microsoft\SQMClient\Windows", "name": "CEIPEnable", "expect": 0},
    },
    {
        "id": "f_ps_ceip_tasks_disable",
        "cat": "Privacidade e manutenção",
        "title": "Desativar tarefas agendadas do CEIP",
        "desc": "Desliga as tarefas periódicas do Programa de Experiência do Cliente.",
        "tech": r"Get-ScheduledTask filtra a pasta \Microsoft\Windows\Customer Experience Improvement Program\ e Disable-ScheduledTask desativa tudo que existir nela (Consolidator, UsbCeip, KernelCeipTask etc.).",
        "benefit": "Impede execuções periódicas de coleta em segundo plano.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10/11",
        "undoable": True,
        "undoHow": "O undo_script reativa as mesmas tarefas com Enable-ScheduledTask.",
        "kind": "ps",
        "script": r"""Get-ScheduledTask -TaskPath '\Microsoft\Windows\Customer Experience Improvement Program\' -ErrorAction SilentlyContinue |
  Disable-ScheduledTask -ErrorAction SilentlyContinue | Out-Null
Write-Output 'Tarefas do CEIP desativadas (se existiam).'""",
        "undo_script": r"""Get-ScheduledTask -TaskPath '\Microsoft\Windows\Customer Experience Improvement Program\' -ErrorAction SilentlyContinue |
  Enable-ScheduledTask -ErrorAction SilentlyContinue | Out-Null
Write-Output 'Tarefas do CEIP reativadas (se existiam).'""",
    },

    # ------------------------------------------------------------------
    # Limpeza segura de filas e caches
    # ------------------------------------------------------------------
    {
        "id": "f_ps_clear_print_queue",
        "cat": "Ajustes avançados e manutenção",
        "title": "Limpar a fila de impressão",
        "desc": "Remove trabalhos travados na fila e reinicia o spooler de impressão.",
        "tech": r"Para o serviço Spooler, apaga o conteúdo de %WINDIR%\System32\spool\PRINTERS (arquivos .shd/.spl dos trabalhos pendentes) e inicia o spooler de novo.",
        "benefit": "Resolve impressões presas que bloqueiam a impressora ou o painel de impressoras.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10/11 com spooler ativo",
        "undoable": False,
        "undoHow": "N/A: trabalhos removidos não voltam; a fila e o spooler são reiniciados.",
        "kind": "ps",
        "script": r"""$spool = Join-Path $env:WINDIR 'System32\spool\PRINTERS'
Stop-Service -Name Spooler -Force -ErrorAction SilentlyContinue
if (Test-Path -LiteralPath $spool) {
  Get-ChildItem -LiteralPath $spool -Force -ErrorAction SilentlyContinue |
    Remove-Item -Force -ErrorAction SilentlyContinue
}
Start-Service -Name Spooler -ErrorAction SilentlyContinue
Write-Output 'Fila de impressao limpa e spooler reiniciado.'""",
    },
    {
        "id": "f_ps_delivery_optimization_cleanup",
        "cat": "Ajustes avançados e manutenção",
        "title": "Limpar o cache do Delivery Optimization",
        "desc": "Apaga o cache de conteúdo de atualizações compartilhado entre PCs.",
        "tech": "Delete-DeliveryOptimizationCache -Force remove os arquivos que o serviço DOSvc guarda para compartilhar downloads. O cmdlet existe no Windows 10 1809+; se não estiver disponível, o script não altera nada.",
        "benefit": "Libera espaço em disco de downloads antigos. O conteúdo é baixado de novo quando necessário.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10/11",
        "undoable": False,
        "undoHow": "N/A: o cache é recriado baixando conteúdo de atualização quando necessário.",
        "kind": "ps",
        "script": r"""if (Get-Command Delete-DeliveryOptimizationCache -ErrorAction SilentlyContinue) {
  Delete-DeliveryOptimizationCache -Force -ErrorAction SilentlyContinue
  Write-Output 'Cache do Delivery Optimization removido.'
} else {
  Write-Output 'Cmdlet do Delivery Optimization indisponivel neste Windows; nada foi alterado.'
}""",
    },
    {
        "id": "f_ps_font_cache_rebuild",
        "cat": "Ajustes avançados e manutenção",
        "title": "Reconstruir o cache de fontes",
        "desc": "Apaga os arquivos de cache do serviço de fontes, que o Windows recria automaticamente.",
        "tech": r"Para o serviço FontCache, remove os arquivos *.dat de %WINDIR%\ServiceProfiles\LocalService\AppData\Local\FontCache e inicia o serviço de novo. O cache é reconstruído sob demanda.",
        "benefit": "Pode corrigir fontes exibidas erradas, travadas ou com cache corrompido e libera o espaço dos arquivos antigos. As primeiras renderizações ficam mais lentas até o cache ser refeito.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10/11",
        "undoable": False,
        "undoHow": "N/A: o serviço recria o cache automaticamente; nada é perdido.",
        "kind": "ps",
        "script": r"""Stop-Service -Name FontCache -Force -ErrorAction SilentlyContinue
$cache = Join-Path $env:WINDIR 'ServiceProfiles\LocalService\AppData\Local\FontCache'
if (Test-Path -LiteralPath $cache) {
  Get-ChildItem -LiteralPath $cache -Filter '*.dat' -Force -ErrorAction SilentlyContinue |
    Remove-Item -Force -ErrorAction SilentlyContinue
}
Start-Service -Name FontCache -ErrorAction SilentlyContinue
Write-Output 'Cache de fontes removido; o servico recria os arquivos automaticamente.'""",
    },
    {
        "id": "f_ps_flush_arp_cache",
        "cat": "Diagnóstico e recuperação",
        "title": "Limpar o cache ARP",
        "desc": "Descarta a tabela de endereços MAC/IP vizinhos guardada na rede.",
        "tech": "netsh interface ip delete arpcache limpa o cache ARP do Windows; o sistema repovoa a tabela com novas consultas na rede local.",
        "benefit": "Resolve conflitos de endereço na rede local após trocar de roteador, placa ou IP.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10/11",
        "undoable": False,
        "undoHow": "N/A: o Windows repovoa o cache ARP em segundos.",
        "kind": "ps",
        "script": "netsh interface ip delete arpcache | Out-Null\nWrite-Output 'Cache ARP limpo.'",
    },
    {
        "id": "f_ps_cleanup_old_setup_logs",
        "cat": "Ajustes avançados e manutenção",
        "title": "Limpar logs antigos de manutenção do Windows",
        "desc": "Remove arquivos de log do CBS, DISM e Panther com mais de 30 dias.",
        "tech": r"Percorre %WINDIR%\Logs\CBS, %WINDIR%\Logs\DISM e %WINDIR%\Panther e apaga arquivos com LastWriteTime maior que 30 dias. Arquivos em uso falham silenciosamente e são preservados.",
        "benefit": "Recupera espaço de logs de atualização e instalação que acumulam anos de arquivos.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10/11",
        "undoable": False,
        "undoHow": "N/A: logs antigos não são recuperáveis; o Windows gera novos continuamente.",
        "kind": "ps",
        "script": r"""$paths = @(
  (Join-Path $env:WINDIR 'Logs\CBS'),
  (Join-Path $env:WINDIR 'Logs\DISM'),
  (Join-Path $env:WINDIR 'Panther')
)
$cutoff = (Get-Date).AddDays(-30)
foreach ($p in $paths) {
  if (Test-Path -LiteralPath $p) {
    Get-ChildItem -LiteralPath $p -Recurse -File -Force -ErrorAction SilentlyContinue |
      Where-Object { $_.LastWriteTime -lt $cutoff } |
      Remove-Item -Force -ErrorAction SilentlyContinue
  }
}
Write-Output 'Logs de manutencao com mais de 30 dias removidos (arquivos em uso foram preservados).'""",
    },

    # ------------------------------------------------------------------
    # Diagnóstico somente leitura
    # ------------------------------------------------------------------
    {
        "id": "f_ps_analyze_component_store",
        "cat": "Diagnóstico e recuperação",
        "title": "Analisar o armazenamento de componentes",
        "desc": "Mostra quanto espaço o WinSxS ocupa e quanto pode ser recuperado com limpeza segura.",
        "tech": "Dism /Online /Cleanup-Image /AnalyzeComponentStore examina o WinSxS e informa tamanho real, backups, componentes não utilizados e se a limpeza é recomendada. Apenas leitura.",
        "benefit": "Permite decidir com dados reais se vale executar a limpeza de componentes, sem apagar nada agora.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10/11",
        "undoable": False,
        "undoHow": "N/A: apenas análise, nada é alterado.",
        "kind": "ps",
        "script": "Dism /Online /Cleanup-Image /AnalyzeComponentStore",
    },
    {
        "id": "f_ps_list_largest_event_logs",
        "cat": "Diagnóstico e recuperação",
        "title": "Listar os maiores logs de eventos",
        "desc": "Mostra os 15 logs de eventos que mais ocupam espaço em disco.",
        "tech": "Get-WinEvent -ListLog * retorna FileSize, RecordCount e IsEnabled de cada log; a saída ordena pelo tamanho. Apenas leitura.",
        "benefit": "Identifica logs inchados que podem ser exportados ou configurados com tamanho menor antes de crescerem mais.",
        "risk": "low",
        "admin": False,
        "compat": "Windows 10/11",
        "undoable": False,
        "undoHow": "N/A: apenas leitura, nada é alterado.",
        "kind": "ps",
        "script": r"""Get-WinEvent -ListLog * -ErrorAction SilentlyContinue |
  Sort-Object FileSize -Descending |
  Select-Object -First 15 LogName, RecordCount, IsEnabled,
    @{n='Tamanho (MB)';e={[math]::Round($_.FileSize/1MB,1)}} |
  Format-Table -AutoSize""",
    },
]
