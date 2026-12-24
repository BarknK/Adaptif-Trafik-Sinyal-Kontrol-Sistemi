#requires -Version 7.0
param(
    [string]$Python = 'python',
    [ValidateRange(1024,65535)][int]$KafkaPort = 19092,
    [ValidateRange(1024,65535)][int]$GrafanaPort = 13000
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$Project = "traffic-wp20-$([guid]::NewGuid().ToString('N').Substring(0,12))"
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$Work = Join-Path $Root ".local/$Project"
$null = New-Item -ItemType Directory -Path $Work
$Log = Join-Path $Work 'commands.log'
$EnvFile = Join-Path $Work 'compose.env'
$Results = [ordered]@{}
foreach ($Name in @('Onkosullar','Config','Derleme','Cekirdek','KafkaIc','KafkaHost',
                   'KafkaRestart','KafkaYenidenOlusturma','SUMO','ClickHouseSpark',
                   'GrafanaAPI','GrafanaTarayici','Kapatma')) {
    $Results[$Name] = 'CALISTIRILMADI'
}
$ComposeArgs = @('compose', '--env-file', $EnvFile, '-p', $Project, '-f', 'compose.yaml', '-f', 'compose.stack.yaml')
$Started = $false
$Phase = 'Onkosullar'
$SavedEnv = @{}

function Invoke-Checked([string]$Program, [string[]]$Arguments) {
    # Log output only. The environment and effective Compose model contain passwords.
    $Lines = @(& $Program @Arguments 2>&1 | ForEach-Object { "$_" })
    $Code = $LASTEXITCODE
    $Lines | Add-Content -Path $Log -Encoding utf8
    if ($Code -ne 0) { throw "$Phase failed (exit $Code). See commands.log." }
    return $Lines
}
function Invoke-Compose([string[]]$Arguments) {
    Invoke-Checked 'docker' ($ComposeArgs + $Arguments)
}
function Test-Database {
    $Query = @'
import os, sys, urllib.request
sql = "SELECT count(), uniqExact(intersection_id) FROM traffic_analytics.intersection_metrics_unique WHERE run_id=toUUID('" + sys.argv[1] + "')"
req = urllib.request.Request(os.environ["CLICKHOUSE_URL"], data=sql.encode(), headers={
    "X-ClickHouse-User":os.environ["CLICKHOUSE_USER"], "X-ClickHouse-Key":os.environ["CLICKHOUSE_PASSWORD"]})
with urllib.request.urlopen(req, timeout=6) as response:
    count, intersections = map(int, response.read().split())
print(count, intersections)
if count == 0 or intersections != 3:
    sys.exit(1)
'@
    for ($i = 0; $i -lt 20; $i++) {
        try {
            $null = Invoke-Compose @('exec','-T','ingest','python','-c',$Query,$RunId)
            return
        } catch {
            if ($i -eq 19) { throw }
            Start-Sleep -Seconds 2
        }
    }
}

Push-Location $Root
try {
    if ($KafkaPort -eq $GrafanaPort) { throw 'Choose two distinct host ports.' }
    foreach ($Path in @('compose.yaml','compose.stack.yaml','infrastructure/compose/Dockerfile')) {
        if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { throw "Missing $Path" }
    }
    $null = Get-Command $Python, docker -ErrorAction Stop
    $null = Invoke-Checked $Python @('-c','import sys, confluent_kafka; assert sys.version_info >= (3, 12)')
    $null = Invoke-Checked 'docker' @('compose','version')
    $Engine = Invoke-Checked 'docker' @('info','--format','{{.ServerVersion}} {{.OSType}}')
    if (($Engine -join ' ') -notmatch ' linux$') { throw 'Docker must use Linux containers.' }
    $null = Invoke-Checked $Python @('-m','infrastructure.compose.local_env','init','--file',$EnvFile)
    $Config = ConvertFrom-StringData -StringData (Get-Content -LiteralPath $EnvFile -Raw)
    $RunId = ([guid]$Config.TRAFFIC_RUN_ID).ToString()
    $Overrides = [ordered]@{KAFKA_HOST_PORT="$KafkaPort"; GRAFANA_HOST_PORT="$GrafanaPort"
                          TRAFFIC_RUNS_DIR="./.local/$Project/runs"}
    $null = New-Item -ItemType Directory -Path (Join-Path $Work 'runs')
    foreach ($Key in (@($Config.Keys) + @($Overrides.Keys) + @('COMPOSE_PROFILES','KAFKA_CLUSTER_ID','CLICKHOUSE_KAFKA_GROUP'))) {
        if (-not $SavedEnv.ContainsKey($Key)) {
            $SavedEnv[$Key] = [Environment]::GetEnvironmentVariable($Key,'Process')
            [Environment]::SetEnvironmentVariable($Key,$null,'Process')
        }
    }
    foreach ($Key in $Overrides.Keys) {
        [Environment]::SetEnvironmentVariable($Key,$Overrides[$Key],'Process')
    }
    $Results[$Phase] = 'BASARILI'
    $Phase = 'Config'
    $null = Invoke-Compose @('--profile','baseline','--profile','adaptive','config','--quiet')
    $Results[$Phase] = 'BASARILI'
    $Phase = 'Derleme'
    $null = Invoke-Compose @('--profile','baseline','--profile','adaptive','build','spark','ingest','baseline','adaptive')
    $Results[$Phase] = 'BASARILI'
    $Phase = 'Cekirdek'
    $Started = $true
    $null = Invoke-Compose @('up','-d','--wait','--wait-timeout','180','spark','ingest')
    $null = Invoke-Compose @('ps','-a')
    $Results[$Phase] = 'BASARILI'
    $Phase = 'KafkaIc'
    $null = Invoke-Compose @('run','--rm','-T','--no-deps','kafka-init','python','-m','infrastructure.kafka.smoke_test','--internal')
    $Results[$Phase] = 'BASARILI'
    $Phase = 'KafkaHost'
    $Endpoint = "localhost:$KafkaPort"
    $HostProbe = @('-m','infrastructure.kafka.smoke_test','--bootstrap-servers',$Endpoint)
    $ProbeOutput = Invoke-Checked $Python ($HostProbe + @('--keep-probe'))
    $Match = [regex]::Match(($ProbeOutput -join ' '),'Probe retained for restart verification: ([0-9a-f-]{36})')
    if (-not $Match.Success) { throw 'Kafka probe UUID missing.' }
    $ProbeId = $Match.Groups[1].Value
    $Results[$Phase] = 'BASARILI'
    $Phase = 'KafkaRestart'
    $null = Invoke-Compose @('restart','kafka')
    $null = Invoke-Compose @('up','-d','--wait','--wait-timeout','150','kafka')
    $null = Invoke-Checked $Python ($HostProbe + @('--verify-probe',$ProbeId))
    $Results[$Phase] = 'BASARILI'
    $Phase = 'KafkaYenidenOlusturma'
    $null = Invoke-Compose @('down')
    $null = Invoke-Compose @('up','-d','--wait','--wait-timeout','180','spark','ingest')
    $null = Invoke-Checked $Python ($HostProbe + @('--verify-probe',$ProbeId))
    $Results[$Phase] = 'BASARILI'
    $Phase = 'SUMO'
    $From = [DateTimeOffset]::UtcNow.ToString('o')
    $null = Invoke-Compose @('--profile','baseline','run','--rm','-T','baseline')
    if (-not (Test-Path (Join-Path $Work "runs/$RunId/raw.jsonl") -PathType Leaf)) {
        throw 'Baseline raw.jsonl missing.'
    }
    $Results[$Phase] = 'BASARILI'
    $Phase = 'ClickHouseSpark'
    Test-Database
    $Results[$Phase] = 'BASARILI'
    $Phase = 'GrafanaAPI'
    $null = Invoke-Compose @('up','-d','--wait','--wait-timeout','180','grafana')
    $To = [DateTimeOffset]::UtcNow.ToString('o')
    $SavedEnv['GF_SECURITY_ADMIN_USER'] = [Environment]::GetEnvironmentVariable('GF_SECURITY_ADMIN_USER','Process')
    $env:GF_SECURITY_ADMIN_USER = 'admin'
    $env:GF_SECURITY_ADMIN_PASSWORD = $Config.GF_SECURITY_ADMIN_PASSWORD
    $null = Invoke-Checked $Python @('-m','infrastructure.grafana.smoke','--url',"http://127.0.0.1:$GrafanaPort",
        '--run-id',$RunId,'--from',$From,'--to',$To,'--intersection','1625834504',
        '--intersection','5553356464','--intersection','donanma_joined','--expect-no-applied')
    $Results[$Phase] = 'BASARILI'
} catch {
    $Results[$Phase] = 'BASARISIZ'
    Add-Content -Path $Log -Value $_.Exception.Message -Encoding utf8
} finally {
    if ($Started) {
        $Phase = 'Kapatma'
        try {
            $null = Invoke-Compose @('ps','-a')
            $null = Invoke-Compose @('logs','--tail','80','kafka','spark','ingest','grafana')
        } catch { Add-Content -Path $Log -Value $_.Exception.Message -Encoding utf8 }
        try {
            $null = Invoke-Compose @('down')
            $Results[$Phase] = 'BASARILI'
        } catch { $Results[$Phase] = 'BASARISIZ' }
    }
    foreach ($Key in $SavedEnv.Keys) {
        [Environment]::SetEnvironmentVariable($Key,$SavedEnv[$Key],'Process')
    }
    Pop-Location
    $Results | ConvertTo-Json | Set-Content -Path (Join-Path $Work 'results.json') -Encoding utf8
    $Results.GetEnumerator() | Format-Table -AutoSize
    Write-Host "Results: $Work"
}
if ($Results.Values -contains 'BASARISIZ') { exit 1 }
