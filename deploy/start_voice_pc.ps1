param([string]$RobotHost = 'oculix.local')
$ErrorActionPreference = 'Stop'
# Electron tools can inherit this flag from a parent terminal/agent.
Remove-Item Env:ELECTRON_RUN_AS_NODE -ErrorAction SilentlyContinue
$settingsPath = Join-Path $env:USERPROFILE '.lmstudio/.internal/app-install-location.json'
$lmInstall = Get-Content -LiteralPath $settingsPath -Raw | ConvertFrom-Json
if (-not (Get-Process -Name 'LM Studio' -ErrorAction SilentlyContinue)) {
    Start-Process -FilePath $lmInstall.path -WindowStyle Hidden
}
$lmsCommand = Join-Path $env:USERPROFILE '.lmstudio/bin/lms.exe'
for ($attempt = 0; $attempt -lt 20; $attempt++) {
    try {
        Invoke-RestMethod 'http://127.0.0.1:1234/v1/models' -TimeoutSec 2 | Out-Null
        break
    } catch { Start-Sleep -Milliseconds 500 }
}
& $lmsCommand server stop
& $lmsCommand server start --port 1234 --bind 127.0.0.1
if ($LASTEXITCODE -ne 0) { throw 'Nie udało się uruchomić serwera LM Studio.' }
$robotModel = 'google/gemma-2-9b'
$loadedModels = & $lmsCommand ps --json | ConvertFrom-Json
if (-not ($loadedModels | Where-Object { $_.identifier -eq $robotModel })) {
    foreach ($legacyModel in @('bielik-4.5b-v3-istruct-ungated-i1')) {
        if ($loadedModels | Where-Object { $_.identifier -eq $legacyModel }) {
            & $lmsCommand unload $legacyModel
            if ($LASTEXITCODE -ne 0) { throw 'Nie udało się zwolnić poprzedniego modelu robota.' }
        }
    }
    & $lmsCommand load $robotModel --context-length 4096 --parallel 1 --identifier $robotModel -y
    if ($LASTEXITCODE -ne 0) { throw 'Nie udało się wczytać modelu robota do pamięci.' }
}
$taskRoot = Split-Path $PSScriptRoot -Parent
$stateDir = Join-Path $taskRoot 'build'
New-Item -ItemType Directory -Path $stateDir -Force | Out-Null
$tunnelStatePath = Join-Path $stateDir 'voice-tunnel.json'
$tunnelRevision = 2
$running = $false
$previous = $null
$existing = $null
if (Test-Path -LiteralPath $tunnelStatePath) {
    $previous = Get-Content -LiteralPath $tunnelStatePath -Raw | ConvertFrom-Json
    $existing = Get-Process -Id $previous.pid -ErrorAction SilentlyContinue
    $running = $existing -and $existing.ProcessName -eq 'plink' -and
        $previous.host -eq $RobotHost -and $previous.revision -eq $tunnelRevision -and
        $existing.StartTime.ToUniversalTime().ToString('o') -eq $previous.started
}
if (-not $running) {
    # Replace only the exact process previously created by this script.
    if ($existing -and $existing.ProcessName -eq 'plink' -and
            $existing.StartTime.ToUniversalTime().ToString('o') -eq $previous.started) {
        Stop-Process -Id $existing.Id
        Wait-Process -Id $existing.Id -ErrorAction SilentlyContinue
    }
    $plinkPath = (Get-Command plink.exe).Source
    $tunnel = Start-Process -FilePath $plinkPath -ArgumentList @('-batch', '-agent', '-ssh', '-N', '-R', '127.0.0.1:12345:127.0.0.1:1234', "oculix@$RobotHost") -WindowStyle Hidden -PassThru -RedirectStandardError (Join-Path $stateDir 'voice-tunnel.log')
    if ($tunnel.WaitForExit(1500)) {
        throw "Tunel SSH nie uruchomił się. Sprawdź Pageant i build/voice-tunnel.log."
    }
    @{revision=$tunnelRevision;pid=$tunnel.Id;started=$tunnel.StartTime.ToUniversalTime().ToString('o');host=$RobotHost} | ConvertTo-Json | Set-Content -LiteralPath $tunnelStatePath -Encoding UTF8
}
Write-Output 'LM Studio działa na PC. Robot łączy się przez tunel SSH: http://127.0.0.1:12345/v1.'
Write-Output 'Pozostaw PC, LM Studio i połączenie SSH uruchomione. Po restarcie PC lub utracie sieci uruchom ten skrypt ponownie.'
