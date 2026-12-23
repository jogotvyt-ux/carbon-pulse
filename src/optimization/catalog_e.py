# -*- coding: utf-8 -*-
"""Catálogo de otimizações E do Carbon Pulse (rede e latência).

Itens focados em rede e latência, todos reversíveis: os ajustes de registro
usam o snapshot do motor (core.regutil + histórico no banco) e os scripts
salvam o estado anterior em %TEMP%\\CarbonPulse antes de qualquer mudança,
restaurando-o no Desfazer.

Regras seguidas por este catálogo:
- nada de desativar Defender, Firewall ou Windows Update;
- nada de desativar o auto-tuning da janela TCP (só restaurá-lo para Normal);
- o IPv6 nativo é preservado; apenas tecnologias de transição (Teredo,
  ISATAP e 6to4) são desligadas;
- nada de mexer em placas sem suporte: quando o driver não expõe a opção, o
  script não altera nada e informa isso;
- nenhuma promessa de FPS ou de velocidade de internet: os benefícios
  descrevem o efeito real da configuração.

Cada item segue o formato do catalog_b: dicionário declarativo com
id/cat/title/desc/tech/benefit/risk/admin/compat/undoable/undoHow/kind e,
conforme o tipo, pairs + status_check (reg) ou script + undo_script (ps).
"""

ACTIONS = [
    # ------------------------------------------------------------------
    # Rede e latência (13)
    # ------------------------------------------------------------------
    {
        "id": "e_ps_tcp_autotuning_normal",
        "cat": "Rede e latência",
        "title": "Restaurar o auto-tuning da janela TCP (Normal)",
        "desc": "Volta o ajuste automático da janela de recepção TCP para Normal, sem nunca desativá-lo.",
        "tech": "Set-NetTCPSetting -SettingName Internet -AutoTuningLevelLocal Normal. O auto-tuning dimensiona a janela de recepção ao produto largura de banda x latência; com ele desativado, conexões em links rápidos e distantes ficam presas a uma janela fixa. O nível anterior é salvo em %TEMP%\\CarbonPulse antes da mudança.",
        "benefit": "Pode recuperar vazão em conexões de alta latência (downloads, streaming, jogos) que foram limitadas por tweaks antigos que desativaram o auto-tuning.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10/11; aplica ao modelo TCP 'Internet'",
        "undoable": True,
        "undoHow": "Restaura o nível anterior salvo em %TEMP%\\CarbonPulse\\tcp-autotuning-before.txt.",
        "kind": "ps",
        "script": r"""$dir = Join-Path $env:TEMP 'CarbonPulse'
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$state = Join-Path $dir 'tcp-autotuning-before.txt'
$current = [string](Get-NetTCPSetting -SettingName Internet -ErrorAction Stop).AutoTuningLevelLocal
if (-not (Test-Path -LiteralPath $state)) {
  $current | Out-File -FilePath $state -Encoding ascii
}
if ($current -eq 'Normal') {
  Write-Output 'O ajuste automatico da janela TCP ja esta em Normal.'
} else {
  Set-NetTCPSetting -SettingName Internet -AutoTuningLevelLocal Normal -ErrorAction Stop
  Write-Output ('Ajuste automatico da janela TCP: {0} -> Normal.' -f $current)
}""",
        "undo_script": r"""$state = Join-Path (Join-Path $env:TEMP 'CarbonPulse') 'tcp-autotuning-before.txt'
if (-not (Test-Path -LiteralPath $state)) { throw 'Estado anterior do ajuste automatico nao encontrado.' }
$previous = (Get-Content -LiteralPath $state -Raw).Trim()
Set-NetTCPSetting -SettingName Internet -AutoTuningLevelLocal $previous -ErrorAction Stop
Remove-Item -LiteralPath $state -Force
Write-Output ('Ajuste automatico da janela TCP restaurado para {0}.' -f $previous)""",
    },
    {
        "id": "e_ps_tcp_heuristics_off",
        "cat": "Rede e latência",
        "title": "Desativar as heurísticas de escala da janela TCP",
        "desc": "Impede o Windows de limitar a janela TCP por suspeitar de equipamentos antigos.",
        "tech": "Set-NetTCPSetting -SettingName Internet -ScalingHeuristics Disabled. Quando ativas, as heurísticas do Windows reduzem a escala da janela para certos aplicativos/portas, o que limita a taxa em links de alta latência. O valor anterior é salvo em %TEMP%\\CarbonPulse.",
        "benefit": "Permite que a janela negociada escale conforme a capacidade real do link, sem o limite heurístico. Em redes muito antigas o ganho pode não aparecer.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10/11",
        "undoable": True,
        "undoHow": "Restaura o valor anterior salvo em %TEMP%\\CarbonPulse\\tcp-heuristics-before.txt.",
        "kind": "ps",
        "script": r"""$dir = Join-Path $env:TEMP 'CarbonPulse'
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$state = Join-Path $dir 'tcp-heuristics-before.txt'
$current = [string](Get-NetTCPSetting -SettingName Internet -ErrorAction Stop).ScalingHeuristics
if (-not (Test-Path -LiteralPath $state)) {
  $current | Out-File -FilePath $state -Encoding ascii
}
if ($current -eq 'Disabled') {
  Write-Output 'As heuristicas de escala da janela TCP ja estao desativadas.'
} else {
  Set-NetTCPSetting -SettingName Internet -ScalingHeuristics Disabled -ErrorAction Stop
  Write-Output ('Heuristicas de escala da janela TCP: {0} -> Disabled.' -f $current)
}""",
        "undo_script": r"""$state = Join-Path (Join-Path $env:TEMP 'CarbonPulse') 'tcp-heuristics-before.txt'
if (-not (Test-Path -LiteralPath $state)) { throw 'Estado anterior das heuristicas nao encontrado.' }
$previous = (Get-Content -LiteralPath $state -Raw).Trim()
Set-NetTCPSetting -SettingName Internet -ScalingHeuristics $previous -ErrorAction Stop
Remove-Item -LiteralPath $state -Force
Write-Output ('Heuristicas de escala da janela TCP restauradas para {0}.' -f $previous)""",
    },
    {
        "id": "e_ps_tcp_ecn_on",
        "cat": "Rede e latência",
        "title": "Ativar o ECN (notificação explícita de congestionamento)",
        "desc": "Permite que roteadores sinalizem congestionamento em vez de descartar pacotes.",
        "tech": "Set-NetTCPSetting -SettingName Internet -EcnCapability Enabled. Com ECN, roteadores marcam pacotes (ECT) em vez de descartá-los, e o emissor reduz a taxa sem esperar timeout. O valor anterior é salvo em %TEMP%\\CarbonPulse.",
        "benefit": "Menos retransmissões e timeouts em links congestionados; a latência de pico pode cair. Equipamentos antigos que descartam pacotes marcados podem atrapalhar - o Windows desliga o ECN naquela conexão ao detectar isso.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10/11; o benefício depende dos roteadores do caminho",
        "undoable": True,
        "undoHow": "Restaura o valor anterior salvo em %TEMP%\\CarbonPulse\\tcp-ecn-before.txt.",
        "kind": "ps",
        "script": r"""$dir = Join-Path $env:TEMP 'CarbonPulse'
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$state = Join-Path $dir 'tcp-ecn-before.txt'
$current = [string](Get-NetTCPSetting -SettingName Internet -ErrorAction Stop).EcnCapability
if (-not (Test-Path -LiteralPath $state)) {
  $current | Out-File -FilePath $state -Encoding ascii
}
if ($current -eq 'Enabled') {
  Write-Output 'O ECN ja esta ativado.'
} else {
  Set-NetTCPSetting -SettingName Internet -EcnCapability Enabled -ErrorAction Stop
  Write-Output ('ECN: {0} -> Enabled.' -f $current)
}""",
        "undo_script": r"""$state = Join-Path (Join-Path $env:TEMP 'CarbonPulse') 'tcp-ecn-before.txt'
if (-not (Test-Path -LiteralPath $state)) { throw 'Estado anterior do ECN nao encontrado.' }
$previous = (Get-Content -LiteralPath $state -Raw).Trim()
Set-NetTCPSetting -SettingName Internet -EcnCapability $previous -ErrorAction Stop
Remove-Item -LiteralPath $state -Force
Write-Output ('ECN restaurado para {0}.' -f $previous)""",
    },
    {
        "id": "e_ps_tcp_cubic",
        "cat": "Rede e latência",
        "title": "Usar o controle de congestionamento CUBIC",
        "desc": "Troca o algoritmo de congestionamento TCP pelo CUBIC, mais estável em alta latência.",
        "tech": "Set-NetTCPSetting -SettingName Internet -CongestionProvider CUBIC. O CUBIC cresce a janela em função do tempo desde a última perda, em vez de depender só do RTT como o CTCP. O provedor anterior é salvo em %TEMP%\\CarbonPulse.",
        "benefit": "Melhor uso de banda e recuperação mais estável após perdas em links de alta latência. Em links curtos e sem perda a diferença pode ser pequena.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10 recente/Windows 11; em versões sem CUBIC o comando falha sem alterar nada",
        "undoable": True,
        "undoHow": "Restaura o provedor anterior salvo em %TEMP%\\CarbonPulse\\tcp-cubic-before.txt.",
        "kind": "ps",
        "script": r"""$dir = Join-Path $env:TEMP 'CarbonPulse'
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$state = Join-Path $dir 'tcp-cubic-before.txt'
$current = [string](Get-NetTCPSetting -SettingName Internet -ErrorAction Stop).CongestionProvider
if (-not (Test-Path -LiteralPath $state)) {
  $current | Out-File -FilePath $state -Encoding ascii
}
if ($current -eq 'CUBIC') {
  Write-Output 'O controle de congestionamento ja e CUBIC.'
} else {
  Set-NetTCPSetting -SettingName Internet -CongestionProvider CUBIC -ErrorAction Stop
  Write-Output ('Controle de congestionamento: {0} -> CUBIC.' -f $current)
}""",
        "undo_script": r"""$state = Join-Path (Join-Path $env:TEMP 'CarbonPulse') 'tcp-cubic-before.txt'
if (-not (Test-Path -LiteralPath $state)) { throw 'Estado anterior do controle de congestionamento nao encontrado.' }
$previous = (Get-Content -LiteralPath $state -Raw).Trim()
Set-NetTCPSetting -SettingName Internet -CongestionProvider $previous -ErrorAction Stop
Remove-Item -LiteralPath $state -Force
Write-Output ('Controle de congestionamento restaurado para {0}.' -f $previous)""",
    },
    {
        "id": "e_reg_tcp_timed_wait",
        "cat": "Rede e latência",
        "title": "Reduzir o tempo em TIME_WAIT (30 s)",
        "desc": "Faz conexões fechadas liberarem a porta em 30 s em vez dos ~120 s padrão.",
        "tech": r"TcpTimedWaitDelay=30 (DWORD) em HKLM\SYSTEM\CurrentControlSet\Services\Tcpip\Parameters. O valor aceito vai de 30 a 300 segundos e controla quanto tempo um socket fechado fica em TIME_WAIT antes de a porta efêmera ser reutilizada.",
        "benefit": "A sobrecarga de portas efêmeras diminui quando o PC abre e fecha muitas conexões curtas (navegador, jogos, teste de velocidade). Não altera a velocidade da internet.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10/11; vale após reiniciar o TCP/IP (ou o PC)",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (valor original; ausente = padrão, normalmente 120 s).",
        "kind": "reg",
        "pairs": [
            {"hive": "HKLM", "subkey": r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters", "name": "TcpTimedWaitDelay", "value": 30, "type": "DWORD"},
        ],
        "status_check": {"hive": "HKLM", "subkey": r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters", "name": "TcpTimedWaitDelay", "expect": 30},
    },
    {
        "id": "e_ps_rsc_on",
        "cat": "Rede e latência",
        "title": "Garantir a RSC (coalescência de segmentos de recepção)",
        "desc": "Religa a coalescência de recepção, que entrega vários segmentos em um único buffer.",
        "tech": "Set-NetOffloadGlobalSetting -ReceiveSegmentCoalescing Enabled. A RSC junta segmentos recebidos antes de entregá-los ao stack, reduzindo interrupções e o custo de CPU por pacote. O estado anterior é salvo em %TEMP%\\CarbonPulse.",
        "benefit": "Menos CPU por pacote em links rápidos, ajudando a manter a vazão estável. Alguns cenários de depuração de rede preferem a RSC desativada.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10/11; depende do suporte do driver da placa",
        "undoable": True,
        "undoHow": "Restaura o estado anterior salvo em %TEMP%\\CarbonPulse\\rsc-before.txt.",
        "kind": "ps",
        "script": r"""$dir = Join-Path $env:TEMP 'CarbonPulse'
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$state = Join-Path $dir 'rsc-before.txt'
$current = [string](Get-NetOffloadGlobalSetting -ErrorAction Stop).ReceiveSegmentCoalescing
if (-not (Test-Path -LiteralPath $state)) {
  $current | Out-File -FilePath $state -Encoding ascii
}
if ($current -eq 'Enabled') {
  Write-Output 'A RSC ja esta ativada.'
} else {
  Set-NetOffloadGlobalSetting -ReceiveSegmentCoalescing Enabled -ErrorAction Stop
  Write-Output ('RSC: {0} -> Enabled.' -f $current)
}""",
        "undo_script": r"""$state = Join-Path (Join-Path $env:TEMP 'CarbonPulse') 'rsc-before.txt'
if (-not (Test-Path -LiteralPath $state)) { throw 'Estado anterior da RSC nao encontrado.' }
$previous = (Get-Content -LiteralPath $state -Raw).Trim()
Set-NetOffloadGlobalSetting -ReceiveSegmentCoalescing $previous -ErrorAction Stop
Remove-Item -LiteralPath $state -Force
Write-Output ('RSC restaurada para {0}.' -f $previous)""",
    },
    {
        "id": "e_ps_packet_coalescing_off",
        "cat": "Rede e latência",
        "title": "Desativar a coalescência de pacotes (latência de interrupção)",
        "desc": "Remove o agrupamento de interrupções de rede feito para economizar energia.",
        "tech": "Set-NetOffloadGlobalSetting -PacketCoalescingFilter Disabled. Com o filtro ativo, o NDIS agrupa interrupções de vários pacotes; desativado, cada lote é entregue antes ao processador. O estado anterior é salvo em %TEMP%\\CarbonPulse.",
        "benefit": "Pode reduzir a latência de pico da rede em troca de mais interrupções e consumo de CPU. Em links já saturados a diferença é pequena.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10/11; depende do suporte do driver da placa",
        "undoable": True,
        "undoHow": "Restaura o estado anterior salvo em %TEMP%\\CarbonPulse\\packet-coalescing-before.txt.",
        "kind": "ps",
        "script": r"""$dir = Join-Path $env:TEMP 'CarbonPulse'
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$state = Join-Path $dir 'packet-coalescing-before.txt'
$current = [string](Get-NetOffloadGlobalSetting -ErrorAction Stop).PacketCoalescingFilter
if (-not (Test-Path -LiteralPath $state)) {
  $current | Out-File -FilePath $state -Encoding ascii
}
if ($current -eq 'Disabled') {
  Write-Output 'A coalescencia de pacotes ja esta desativada.'
} else {
  Set-NetOffloadGlobalSetting -PacketCoalescingFilter Disabled -ErrorAction Stop
  Write-Output ('Coalescencia de pacotes: {0} -> Disabled.' -f $current)
}""",
        "undo_script": r"""$state = Join-Path (Join-Path $env:TEMP 'CarbonPulse') 'packet-coalescing-before.txt'
if (-not (Test-Path -LiteralPath $state)) { throw 'Estado anterior da coalescencia de pacotes nao encontrado.' }
$previous = (Get-Content -LiteralPath $state -Raw).Trim()
Set-NetOffloadGlobalSetting -PacketCoalescingFilter $previous -ErrorAction Stop
Remove-Item -LiteralPath $state -Force
Write-Output ('Coalescencia de pacotes restaurada para {0}.' -f $previous)""",
    },
    {
        "id": "e_ps_nic_interrupt_moderation_off",
        "cat": "Rede e latência",
        "title": "Desativar a moderação de interrupções da placa de rede",
        "desc": "Faz a placa interromper a CPU a cada pacote em vez de agrupar para poupar CPU.",
        "tech": r"Lê os parâmetros avançados de moderação (*InterruptModeration/*IModeration) de cada adaptador físico ativo com Get-NetAdapterAdvancedProperty, salva o valor original em %TEMP% e grava 0 (desativado) com Set-NetAdapterAdvancedProperty.",
        "benefit": "Menor latência e jitter de rede, útil para jogos e VoIP. Aumenta o uso de CPU e o consumo de energia; em CPUs fracas pode reduzir a vazão máxima.",
        "risk": "med",
        "admin": True,
        "compat": "Windows 10/11; depende do driver expor a opção (sem ela nada é alterado)",
        "undoable": True,
        "undoHow": "Restaura cada valor original salvo em %TEMP%\\CarbonPulse\\nic-interrupt-moderation-before.json.",
        "kind": "ps",
        "script": r"""$dir = Join-Path $env:TEMP 'CarbonPulse'
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$state = Join-Path $dir 'nic-interrupt-moderation-before.json'
$saved = @()
$changed = @()
foreach ($adapter in (Get-NetAdapter -Physical -ErrorAction SilentlyContinue | Where-Object { $_.Status -eq 'Up' })) {
  $props = Get-NetAdapterAdvancedProperty -Name $adapter.Name -ErrorAction SilentlyContinue |
    Where-Object { $_.RegistryKeyword -match 'InterruptModeration|^IModeration$' }
  foreach ($prop in $props) {
    $value = ($prop.RegistryValue -join ',')
    $saved += [pscustomobject]@{
      Adapter = [string]$adapter.Name
      Keyword = [string]$prop.RegistryKeyword
      Value   = [string]$value
    }
    if ($value -ne '0') {
      try {
        Set-NetAdapterAdvancedProperty -Name $adapter.Name -RegistryKeyword $prop.RegistryKeyword -RegistryValue 0 -ErrorAction Stop
        $changed += ('{0} ({1})' -f $adapter.Name, $prop.RegistryKeyword)
      } catch { }
    }
  }
}
if (-not (Test-Path -LiteralPath $state)) {
  ConvertTo-Json -InputObject @($saved) -Depth 3 | Out-File -FilePath $state -Encoding utf8
}
if ($changed.Count -gt 0) {
  Write-Output ('Moderacao de interrupcao desativada em: ' + ($changed -join '; '))
} else {
  Write-Output 'Nenhuma moderacao de interrupcao ativa encontrada nos adaptadores ativos.'
}""",
        "undo_script": r"""$state = Join-Path (Join-Path $env:TEMP 'CarbonPulse') 'nic-interrupt-moderation-before.json'
if (-not (Test-Path -LiteralPath $state)) { throw 'Estado anterior da moderacao de interrupcao nao encontrado.' }
$entries = Get-Content -LiteralPath $state -Raw | ConvertFrom-Json
foreach ($entry in $entries) {
  Set-NetAdapterAdvancedProperty -Name $entry.Adapter -RegistryKeyword $entry.Keyword -RegistryValue $entry.Value -ErrorAction SilentlyContinue
}
Remove-Item -LiteralPath $state -Force
Write-Output 'Moderacao de interrupcao restaurada nos adaptadores.'
""",
    },
    {
        "id": "e_ps_nic_eee_off",
        "cat": "Rede e latência",
        "title": "Desativar a Ethernet eficiente em energia (EEE/Green Ethernet)",
        "desc": "Impede a placa de entrar em modo de baixo consumo entre pacotes.",
        "tech": r"Procura parâmetros avançados de EEE/Green Ethernet no driver (*EEE, *EnergyEfficientEthernet, *GreenEthernet, EEELinkAdvertisement), salva os originais em %TEMP% e grava 0 quando o driver expõe a opção.",
        "benefit": "Evita o atraso de acordar a PHY a cada rajada, reduzindo jitter de latência. Consome um pouco mais de energia.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10/11; depende do driver expor EEE (comum em Ethernet Intel/Realtek)",
        "undoable": True,
        "undoHow": "Restaura cada valor original salvo em %TEMP%\\CarbonPulse\\nic-eee-before.json.",
        "kind": "ps",
        "script": r"""$dir = Join-Path $env:TEMP 'CarbonPulse'
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$state = Join-Path $dir 'nic-eee-before.json'
$saved = @()
$changed = @()
foreach ($adapter in (Get-NetAdapter -Physical -ErrorAction SilentlyContinue | Where-Object { $_.Status -eq 'Up' })) {
  $props = Get-NetAdapterAdvancedProperty -Name $adapter.Name -ErrorAction SilentlyContinue |
    Where-Object { $_.RegistryKeyword -match '^\*EEE$|EnergyEfficient|GreenEthernet|EEELinkAdvertisement' }
  foreach ($prop in $props) {
    $value = ($prop.RegistryValue -join ',')
    $saved += [pscustomobject]@{
      Adapter = [string]$adapter.Name
      Keyword = [string]$prop.RegistryKeyword
      Value   = [string]$value
    }
    if ($value -ne '0') {
      try {
        Set-NetAdapterAdvancedProperty -Name $adapter.Name -RegistryKeyword $prop.RegistryKeyword -RegistryValue 0 -ErrorAction Stop
        $changed += ('{0} ({1})' -f $adapter.Name, $prop.RegistryKeyword)
      } catch { }
    }
  }
}
if (-not (Test-Path -LiteralPath $state)) {
  ConvertTo-Json -InputObject @($saved) -Depth 3 | Out-File -FilePath $state -Encoding utf8
}
if ($changed.Count -gt 0) {
  Write-Output ('EEE/Green Ethernet desativado em: ' + ($changed -join '; '))
} else {
  Write-Output 'Nenhum parametro de EEE/Green Ethernet encontrado nos adaptadores ativos.'
}""",
        "undo_script": r"""$state = Join-Path (Join-Path $env:TEMP 'CarbonPulse') 'nic-eee-before.json'
if (-not (Test-Path -LiteralPath $state)) { throw 'Estado anterior do EEE nao encontrado.' }
$entries = Get-Content -LiteralPath $state -Raw | ConvertFrom-Json
foreach ($entry in $entries) {
  Set-NetAdapterAdvancedProperty -Name $entry.Adapter -RegistryKeyword $entry.Keyword -RegistryValue $entry.Value -ErrorAction SilentlyContinue
}
Remove-Item -LiteralPath $state -Force
Write-Output 'EEE/Green Ethernet restaurado nos adaptadores.'
""",
    },
    {
        "id": "e_ps_wifi_power_saving_off",
        "cat": "Rede e latência",
        "title": "Wi-Fi em desempenho máximo de energia",
        "desc": "Impede o adaptador sem fio de economizar energia na tomada e na bateria.",
        "tech": r"Lê os índices atuais do plano ativo com powercfg /query SCHEME_CURRENT 19cbb8fa-5279-450e-9fac-8a3d5fedd0c1 12bbebe6-58d6-4636-95bb-3217ef867c1a, salva em %TEMP% e aplica 0 (Desempenho Máximo) com powercfg /setacvalueindex e /setdcvalueindex, reativando o plano.",
        "benefit": "Reduz o atraso de acordar a placa Wi-Fi entre pacotes, melhorando ping e estabilidade. Gasta mais bateria.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10/11 com Wi-Fi; o efeito depende do driver",
        "undoable": True,
        "undoHow": "Restaura os índices CA/DC anteriores salvos em %TEMP%\\CarbonPulse\\wifi-power-before.txt.",
        "kind": "ps",
        "script": r"""$dir = Join-Path $env:TEMP 'CarbonPulse'
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$state = Join-Path $dir 'wifi-power-before.txt'
$sub = '19cbb8fa-5279-450e-9fac-8a3d5fedd0c1'
$setting = '12bbebe6-58d6-4636-95bb-3217ef867c1a'
$out = powercfg /query SCHEME_CURRENT $sub $setting
$hex = @($out | Select-String -Pattern '0x[0-9a-fA-F]{8}' -AllMatches |
  ForEach-Object { $_.Matches } | ForEach-Object { $_.Value })
if ($hex.Count -ge 2) {
  $ac = [Convert]::ToInt32($hex[$hex.Count - 2], 16)
  $dc = [Convert]::ToInt32($hex[$hex.Count - 1], 16)
  if (-not (Test-Path -LiteralPath $state)) {
    ('{0},{1}' -f $ac, $dc) | Out-File -FilePath $state -Encoding ascii
  }
  powercfg /setacvalueindex SCHEME_CURRENT $sub $setting 0
  powercfg /setdcvalueindex SCHEME_CURRENT $sub $setting 0
  powercfg /setactive SCHEME_CURRENT
  if ($LASTEXITCODE -ne 0) { throw 'powercfg nao conseguiu aplicar as configuracoes.' }
  Write-Output ('Adaptador sem fio em Desempenho Maximo (valores lidos: CA={0}, DC={1}).' -f $ac, $dc)
} else {
  Write-Output 'Configuracao de economia de energia do Wi-Fi nao encontrada neste plano.'
}""",
        "undo_script": r"""$state = Join-Path (Join-Path $env:TEMP 'CarbonPulse') 'wifi-power-before.txt'
if (-not (Test-Path -LiteralPath $state)) { throw 'Estado anterior da energia do Wi-Fi nao encontrado.' }
$parts = (Get-Content -LiteralPath $state -Raw).Trim().Split(',')
$sub = '19cbb8fa-5279-450e-9fac-8a3d5fedd0c1'
$setting = '12bbebe6-58d6-4636-95bb-3217ef867c1a'
powercfg /setacvalueindex SCHEME_CURRENT $sub $setting $parts[0]
powercfg /setdcvalueindex SCHEME_CURRENT $sub $setting $parts[1]
powercfg /setactive SCHEME_CURRENT
if ($LASTEXITCODE -ne 0) { throw 'powercfg nao conseguiu restaurar as configuracoes.' }
Remove-Item -LiteralPath $state -Force
Write-Output 'Economia de energia do Wi-Fi restaurada.'
""",
    },
    {
        "id": "e_ps_ipv6_transition_off",
        "cat": "Rede e latência",
        "title": "Desativar tecnologias de transição IPv6 (Teredo/ISATAP/6to4)",
        "desc": "Desliga os túneis IPv6 automáticos antigos, preservando o IPv6 nativo.",
        "tech": "Set-NetTeredoConfiguration -Type Disabled, Set-NetIsatapConfiguration -State Disabled e Set-Net6to4Configuration -State Disabled. Os estados originais são salvos em %TEMP%\\CarbonPulse antes da mudança.",
        "benefit": "Evita interfaces de túnel que confundem a escolha de rota e DNS e podem adicionar latência. IPv6 nativo e IPv4 continuam funcionando.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10/11",
        "undoable": True,
        "undoHow": "Restaura os estados anteriores salvos em %TEMP%\\CarbonPulse\\ipv6-transition-before.json.",
        "kind": "ps",
        "script": r"""$dir = Join-Path $env:TEMP 'CarbonPulse'
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$state = Join-Path $dir 'ipv6-transition-before.json'
$teredo = 'Default'
$isatap = 'Default'
$six2four = 'Default'
try { $teredo = [string](Get-NetTeredoConfiguration -ErrorAction Stop).Type } catch { }
try { $isatap = [string](Get-NetIsatapConfiguration -ErrorAction Stop).State } catch { }
try { $six2four = [string](Get-Net6to4Configuration -ErrorAction Stop).State } catch { }
if (-not (Test-Path -LiteralPath $state)) {
  [pscustomobject]@{ Teredo = $teredo; Isatap = $isatap; SixToFour = $six2four } |
    ConvertTo-Json | Out-File -FilePath $state -Encoding utf8
}
Set-NetTeredoConfiguration -Type Disabled -ErrorAction SilentlyContinue
Set-NetIsatapConfiguration -State Disabled -ErrorAction SilentlyContinue
Set-Net6to4Configuration -State Disabled -ErrorAction SilentlyContinue
$t = [string](Get-NetTeredoConfiguration -ErrorAction SilentlyContinue).Type
$i = [string](Get-NetIsatapConfiguration -ErrorAction SilentlyContinue).State
$s = [string](Get-Net6to4Configuration -ErrorAction SilentlyContinue).State
Write-Output ('Estados agora: Teredo={0}, ISATAP={1}, 6to4={2} (IPv6 nativo preservado).' -f $t, $i, $s)""",
        "undo_script": r"""$state = Join-Path (Join-Path $env:TEMP 'CarbonPulse') 'ipv6-transition-before.json'
if (-not (Test-Path -LiteralPath $state)) { throw 'Estado anterior das tecnologias de transicao nao encontrado.' }
$data = Get-Content -LiteralPath $state -Raw | ConvertFrom-Json
Set-NetTeredoConfiguration -Type $data.Teredo -ErrorAction SilentlyContinue
Set-NetIsatapConfiguration -State $data.Isatap -ErrorAction SilentlyContinue
Set-Net6to4Configuration -State $data.SixToFour -ErrorAction SilentlyContinue
Remove-Item -LiteralPath $state -Force
Write-Output 'Estados de Teredo, ISATAP e 6to4 restaurados.'
""",
    },
    {
        "id": "e_reg_dns_smart_multihomed_off",
        "cat": "Rede e latência",
        "title": "Desativar a resolução DNS multi-homed inteligente",
        "desc": "Faz o DNS consultar os adaptadores na ordem do sistema em vez de todos ao mesmo tempo.",
        "tech": r"DisableSmartNameResolution=1 (política 'Desativar resolução de nomes multi-homed inteligente') em HKLM\SOFTWARE\Policies\Microsoft\Windows NT\DNSClient. Sem a política, o Windows envia a mesma consulta a todas as interfaces e aceita a primeira resposta.",
        "benefit": "Evita consultas duplicadas e respostas vindas do adaptador errado quando há VPN ou várias placas; pode reduzir o tempo de resolução. O comportamento passa a seguir a ordem das interfaces.",
        "risk": "low",
        "admin": True,
        "compat": "Windows 10/11 (Windows 8+)",
        "undoable": True,
        "undoHow": "Restaura o snapshot do registro (valor original; ausente = resolução multi-homed ativa).",
        "kind": "reg",
        "pairs": [
            {"hive": "HKLM", "subkey": r"SOFTWARE\Policies\Microsoft\Windows NT\DNSClient", "name": "DisableSmartNameResolution", "value": 1, "type": "DWORD"},
        ],
        "status_check": {"hive": "HKLM", "subkey": r"SOFTWARE\Policies\Microsoft\Windows NT\DNSClient", "name": "DisableSmartNameResolution", "expect": 1},
    },
    {
        "id": "e_ps_netbios_off",
        "cat": "Rede e latência",
        "title": "Desativar o NetBIOS sobre TCP/IP",
        "desc": "Impede o uso do serviço de nomes legado em todas as placas ativas.",
        "tech": r"Para cada adaptador com IP, lê TcpipNetbiosOptions via Win32_NetworkAdapterConfiguration, salva em %TEMP% e chama SetTcpipNetbios(2), que desativa o NetBIOS sobre TCP/IP. O valor 0 usa DHCP/padrão e 1 mantém ativo.",
        "benefit": "Reduz broadcasts e consultas de nome antigas na rede local, diminuindo ruído e atrasos de resolução. Compartilhamentos e impressoras que só respondem por nome NetBIOS deixam de ser encontrados até reativar.",
        "risk": "med",
        "admin": True,
        "compat": "Windows 10/11; pode afetar compartilhamentos legados identificados só por NetBIOS",
        "undoable": True,
        "undoHow": "Restaura o valor original de cada adaptador salvo em %TEMP%\\CarbonPulse\\netbios-before.json.",
        "kind": "ps",
        "script": r"""$dir = Join-Path $env:TEMP 'CarbonPulse'
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$state = Join-Path $dir 'netbios-before.json'
$saved = @()
$changed = @()
foreach ($nic in (Get-CimInstance Win32_NetworkAdapterConfiguration | Where-Object { $_.IPEnabled })) {
  $original = [int]$nic.TcpipNetbiosOptions
  $saved += [pscustomobject]@{
    Id    = [string]$nic.SettingID
    Name  = [string]$nic.Description
    Value = $original
  }
  if ($original -ne 2) {
    $result = Invoke-CimMethod -InputObject $nic -MethodName SetTcpipNetbios -Arguments @{ TcpipNetbiosOptions = 2 }
    if ($result.ReturnValue -eq 0) { $changed += $nic.Description }
  }
}
if (-not (Test-Path -LiteralPath $state)) {
  ConvertTo-Json -InputObject @($saved) -Depth 3 | Out-File -FilePath $state -Encoding utf8
}
if ($changed.Count -gt 0) {
  Write-Output ('NetBIOS sobre TCP/IP desativado em: ' + ($changed -join '; '))
} else {
  Write-Output 'O NetBIOS sobre TCP/IP ja estava desativado nas placas ativas.'
}""",
        "undo_script": r"""$state = Join-Path (Join-Path $env:TEMP 'CarbonPulse') 'netbios-before.json'
if (-not (Test-Path -LiteralPath $state)) { throw 'Estado anterior do NetBIOS nao encontrado.' }
$entries = Get-Content -LiteralPath $state -Raw | ConvertFrom-Json
foreach ($entry in $entries) {
  $nic = Get-CimInstance Win32_NetworkAdapterConfiguration | Where-Object { $_.SettingID -eq $entry.Id } | Select-Object -First 1
  if ($nic) {
    Invoke-CimMethod -InputObject $nic -MethodName SetTcpipNetbios -Arguments @{ TcpipNetbiosOptions = [int]$entry.Value } | Out-Null
  }
}
Remove-Item -LiteralPath $state -Force
Write-Output 'Configuracao original do NetBIOS restaurada.'
""",
    },
]
