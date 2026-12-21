# One encounter per fresh --role load --combat-qa world. Start World.ps1
# -Benchmark first. When Others > 0, start S3Load after the full client is ready.
param([Parameter(Mandatory=$true)][string]$Root,
      [ValidateRange(0,99)][int]$Others=0,
      [switch]$RequireTarget)
$ErrorActionPreference='Stop'
$root=(Resolve-Path -LiteralPath $Root).Path
if ($root -match '\s' -or $PSScriptRoot -match '\s') {throw 'Use paths without spaces'}
$peer="$root\peer1"
$app="$root\server\appdata"
foreach ($role in 'server','peer1') {
    $marker=Get-Content -LiteralPath "$root\$role\s3-instance.txt"
    if ($marker[0] -ne $role -or $marker[1] -ne 'qa') {throw 'Use --role load --combat-qa instances'}
    $installed=(Get-FileHash -LiteralPath "$root\$role\gamedata\scripts\modxml_s3_combat.script").Hash
    if ($installed -ne (Get-FileHash -LiteralPath "$PSScriptRoot\modxml_s3_combat.script").Hash) {
        throw "Combat script differs on $role"
    }
}
$events=Get-Content -LiteralPath "$app\s3-status.txt"
if ($events -notcontains 'starting new' -or $events -notcontains 'ready' -or
    ($events -match '^connected [1-9]|^saved |^stopping|^error ') -or
    (Get-ChildItem -LiteralPath "$app\savedgames" -Filter 's3_world.*') -or
    (Test-Path -LiteralPath "$app\s3-combat.txt")) {
    throw 'Use an unused QA world immediately after World.ps1 -Benchmark reports ready'
}
$pidServer=Get-Process -Name Squad3Server -ErrorAction SilentlyContinue |
    Where-Object Path -eq "$root\server\bin\Squad3Server.exe"
if (!$pidServer) {throw 'No local server running for this fixture'}
if (Get-Process -Name AnomalyDX11AVX -ErrorAction SilentlyContinue | Where-Object Path -eq "$peer\bin\AnomalyDX11AVX.exe") {
    throw 'This QA client is already running'
}
$port=[int](Select-String '^xrr_host_lan_port (\d+)' -Path "$app\user.ltx" | Select-Object -Last 1).Matches[0].Groups[1].Value
$limit=[int](Select-String '^xrr_max_players (\d+)' -Path "$app\user.ltx" | Select-Object -Last 1).Matches[0].Groups[1].Value
if ($port -lt 1024 -or $port -gt 65535 -or $Others+1 -gt $limit) {throw 'Invalid port or insufficient server slots'}
$run=[Guid]::NewGuid().ToString('N').Substring(0,16)
if ($Others -gt 0 -and !(Test-Path -LiteralPath "$root\server\bin\S3Load.exe")) {
    throw 'Build S3Load first'
}
$witness="$app\s3-combat-$run.log"
$profile="$root\combat-profile.log"
$flags="-nointro -no_focus -silent_error_mode -s3_hidden -xrr_role peer1 -xrr_peers 1 -xrr_connect 127.0.0.1:$port -xrr_test $PSScriptRoot\combat.lua -s3_others $Others -s3_combat $run"
[IO.File]::WriteAllText("$app\s3-combat.txt","$run $Others",[Text.Encoding]::ASCII)
$oldDriver=$env:ALSOFT_DRIVERS
try {
    $env:ALSOFT_DRIVERS='null'
    $p=Start-Process -FilePath "$peer\bin\AnomalyDX11AVX.exe" -WorkingDirectory "$peer\bin" -WindowStyle Hidden -ArgumentList $flags -PassThru
} finally {
    $env:ALSOFT_DRIVERS=$oldDriver
}
"Full client PID $($p.Id) run=$run others=$Others witness=$witness"
$ready=$false
$driverError=$null
$deadline=[DateTime]::UtcNow.AddMinutes(15)
while (!$p.WaitForExit(500)) {
    if ([DateTime]::UtcNow -gt $deadline) {throw 'Combat client timeout'}
    if (!$ready) {
        $file=Get-ChildItem "$peer\appdata\logs\xray*.log" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
        if ($file -and (Select-String -LiteralPath $file.FullName -SimpleMatch "S3_COMBAT ready run=$run" -Quiet)) {
            Copy-Item -LiteralPath $file.FullName -Destination $profile -Force
            "S3_COMBAT ready run=$run port=$port others=$Others profile=$profile"
            $ready=$true
            if ($Others -gt 0) {
                try {
                    & "$PSScriptRoot\Run.ps1" -Root $root -Players ($Others+1) -Observers 1 -Combat -Label "combat-$run" -Seconds 60 -Scenario idle -Stagger 300 -Drain 150
                } catch {
                    $driverError=$_
                    Write-Warning $_
                }
            }
        }
    }
}
$file=Get-ChildItem "$peer\appdata\logs\xray*.log" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
$checks=($file | Select-String -SimpleMatch '[xrr_test]').Line
$checks | Select-Object -Last 15
if (!(Test-Path -LiteralPath $witness)) {throw 'No server witness log. Check -Benchmark and server state.'}
$proof=Get-Content -LiteralPath $witness
$proof
if ($driverError) {throw $driverError}
$hostLog=Get-ChildItem "$app\logs\xray*.log" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
$firstJoin=Select-String -LiteralPath $hostLog.FullName -SimpleMatch 'JoinPlayerItems:' | Select-Object -First 1
if (!$firstJoin -or $firstJoin.Line -notmatch 'JoinPlayerItems: 0 items across 0 players' -or
    (Select-String -LiteralPath $file.FullName -Quiet -Pattern 'parent=65533 never landed')) {
    throw 'The first dedicated join advertised equipment for an absent host avatar'
}
if ($RequireTarget -and (!($proof -match '^TARGET before_fire=1 ms=\d+$') -or
                         !($proof -match '^SIGHT before_fire=1 ms=\d+$') -or
                         !($checks -match 'NPC targeted before fire=true'))) {
    throw 'The server and client did not confirm both sight and enemy selection before fire'
}
$result=$proof | Select-String "^PASS count=$($Others+1) item=(\d+) owner=(\d+) section=(\S+)$"
if ($p.ExitCode -ne 0 -or !$ready -or !$result -or ($proof -match '^FAIL ') -or
    !(Select-String -LiteralPath $file.FullName -Quiet -SimpleMatch '[s3server] leave confirmed=1') -or
    !($proof -match '^KILL .* shots=[1-9]\d* hits=[1-9]\d* deaths=1 ') -or
    !($checks -match 'DONE ok failures=0')) {
    throw 'Combat QA failed. Inspect both logs.'
}
$id=$result.Matches[0].Groups[1].Value
$section=$result.Matches[0].Groups[3].Value
if (!($checks -like "*S3_COMBAT PASS run=$run others=$Others item=$id section=$section")) {
    throw 'Client and server did not confirm the same loot'
}
"Combat verified run=$run others=$Others item=$id section=$section"
