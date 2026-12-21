# One run per fresh --combat-qa world. Others counts everyone except peer1.
# For two full clients and 98 load clients use -Split -Others 99.
param([Parameter(Mandatory=$true)][string]$Root,
      [ValidateRange(0,99)][int]$Others=0,
      [switch]$RequireTarget, [switch]$Split)
$ErrorActionPreference='Stop'
$root=(Resolve-Path -LiteralPath $Root).Path
if ($root -match '\s' -or $PSScriptRoot -match '\s') {throw 'Use paths without spaces'}
if ($Split -and !$PSBoundParameters.ContainsKey('Others')) {$Others=1}
$clients=@('peer1')
if ($Split) {$clients+='peer2'}
$full=$clients.Count
$bots=$Others+1-$full
if ($bots -lt 0) {throw 'For -Split use at least one other player'}
$app="$root\server\appdata"
foreach ($role in (@('server')+$clients)) {
    $marker=Get-Content -LiteralPath "$root\$role\s3-instance.txt"
    if ($marker[0] -ne $role -or $marker[1] -ne 'qa') {throw 'Expected isolated --combat-qa instances'}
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
$stamp=$pidServer.StartTime.ToUniversalTime().Ticks
if (!(Test-Path -LiteralPath "$app\s3-benchmark.txt") -or
    [IO.File]::ReadAllText("$app\s3-benchmark.txt") -notlike "$($pidServer.Id) $stamp *") {throw 'Expected a benchmark host'}
$paths=$clients | ForEach-Object {"$root\$_\bin\AnomalyDX11AVX.exe"}
if (Get-Process -Name AnomalyDX11AVX -ErrorAction SilentlyContinue | Where-Object Path -in $paths) {
    throw 'This QA client is already running'
}
$port=[int](Select-String '^xrr_host_lan_port (\d+)' -Path "$app\user.ltx" | Select-Object -Last 1).Matches[0].Groups[1].Value
$limit=[int](Select-String '^xrr_max_players (\d+)' -Path "$app\user.ltx" | Select-Object -Last 1).Matches[0].Groups[1].Value
if ($port -lt 1024 -or $port -gt 65535 -or $Others+1 -gt $limit) {throw 'Invalid port or insufficient server slots'}
$run=[Guid]::NewGuid().ToString('N').Substring(0,16)
if ($bots -gt 0 -and !(Test-Path -LiteralPath "$root\server\bin\S3Load.exe")) {
    throw 'Build S3Load first'
}
$profile="$root\combat-profile.log"
$command="$run $Others"
if ($Split) {$command+=' 2'}
[IO.File]::WriteAllText("$app\s3-combat.txt",$command,[Text.Encoding]::ASCII)
$processes=@{}
$oldDriver=$env:ALSOFT_DRIVERS
try {
    $env:ALSOFT_DRIVERS='null'
    foreach ($role in $clients) {
        $bin="$root\$role\bin"
        $flags="-nointro -no_focus -silent_error_mode -s3_hidden -xrr_role $role -xrr_peers $full -xrr_connect 127.0.0.1:$port -xrr_test $PSScriptRoot\combat.lua -s3_others $Others -s3_combat $run"
        if ($Split) {$flags+=' -s3_dual 1'}
        $processes[$role]=Start-Process -FilePath "$bin\AnomalyDX11AVX.exe" -WorkingDirectory $bin -WindowStyle Hidden -ArgumentList $flags -PassThru
        "Full client $role PID $($processes[$role].Id) run=$run others=$Others"
    }
} finally {
    $env:ALSOFT_DRIVERS=$oldDriver
}
function Get-CombatLog([string]$role) {
    Get-ChildItem "$root\$role\appdata\logs\xray*.log" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
}
$deadline=[DateTime]::UtcNow.AddMinutes(15)
foreach ($role in $clients) {
    do {
        $file=Get-CombatLog $role
        $ready=$file -and (Select-String -LiteralPath $file.FullName -SimpleMatch "S3_COMBAT ready run=$run" -Quiet)
        if (!$ready -and ($processes[$role].WaitForExit(500) -or [DateTime]::UtcNow -gt $deadline)) {
            throw "Combat client $role did not become ready"
        }
    } until ($ready)
    if ($role -eq 'peer1') {Copy-Item -LiteralPath $file.FullName -Destination $profile -Force}
    "S3_COMBAT ready run=$run port=$port role=$role"
}
if ($bots -gt 0) {
    $layout=if ($Split) {'split'} else {'idle'}
    $hold=if ($Split) {90} else {60}
    & "$PSScriptRoot\Run.ps1" -Root $root -Players ($Others+1) -Observers $full -Combat -Label "combat-$run" -Seconds $hold -Scenario $layout -Stagger 300 -Drain 150
}
foreach ($p in $processes.Values) {
    while (!$p.WaitForExit(500)) {
        if ([DateTime]::UtcNow -gt $deadline) {throw 'Combat client timeout'}
    }
}
$hostLog=Get-ChildItem "$app\logs\xray*.log" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
$firstJoin=Select-String -LiteralPath $hostLog.FullName -SimpleMatch 'JoinPlayerItems:' | Select-Object -First 1
if (!$firstJoin -or $firstJoin.Line -notmatch 'JoinPlayerItems: 0 items across 0 players') {
    throw 'The first dedicated join advertised equipment for an absent host avatar'
}
if (Select-String -LiteralPath $hostLog.FullName -Quiet -Pattern 'RELIABLE SEND FAILED|Malformed message|short grant|pool DRY|FATAL ERROR') {
    throw 'Protocol or capacity error in the host log'
}
if ($Split -and $bots -gt 0) {
    # Keep one independent on-host sample of both populations at capacity.
    # Each tuple is player count, live NPCs, online objects and exclusive NPCs.
    $sizes=@([int][Math]::Floor(($Others+1)/2),[int][Math]::Ceiling(($Others+1)/2))
    $evidence=Select-String -LiteralPath $hostLog.FullName -Pattern (
        "\[s3pop\] .*alive=$($Others+1) groups=2 .*populated=2 distinct=2 .*clusters (\d+)(?:/[1-9]\d*){3} (\d+)(?:/[1-9]\d*){3}\s*$") |
        Where-Object {
            $a=[int]$_.Matches[0].Groups[1].Value
            $b=[int]$_.Matches[0].Groups[2].Value
            $a+$b -eq $Others+1 -and $a -in $sizes -and $b -in $sizes
        } | Select-Object -First 1
    if (!$evidence) {throw 'No server sample with two populated, evenly split groups'}
    $evidence.Line
}
$seen=@{}
foreach ($role in $clients) {
    $p=$processes[$role]
    $file=Get-CombatLog $role
    $witness=if ($Split) {"$app\s3-combat-$run-$role.log"} else {"$app\s3-combat-$run.log"}
    if (Select-String -LiteralPath $file.FullName -Quiet -Pattern 'parent=65533 never landed') {
        throw "$role received equipment for an absent host avatar"
    }
    $checks=($file | Select-String -SimpleMatch '[xrr_test]').Line
    $checks | Select-Object -Last 15
    if (!(Test-Path -LiteralPath $witness)) {throw 'No server witness log. Check -Benchmark and server state.'}
    $proof=Get-Content -LiteralPath $witness
    $proof
    if ($Split) {
        $splitProof=$proof | Select-String '^SPLIT distance=([\d.]+)$'
        if (!$splitProof -or [double]$splitProof.Matches[0].Groups[1].Value -le 850) {throw 'Combat zones too close'}
    }
    if ($RequireTarget -and (!($proof -match '^TARGET before_fire=1 ms=\d+$') -or
                             !($proof -match '^SIGHT before_fire=1 ms=\d+$') -or
                             !($checks -match 'NPC targeted before fire=true'))) {
        throw 'The server and client did not confirm both sight and enemy selection before fire'
    }
    $result=$proof | Select-String "^PASS count=$($Others+1) item=(\d+) owner=(\d+) section=(\S+)$"
    if ($p.ExitCode -ne 0 -or @($result).Count -ne 1 -or ($proof -match '^FAIL ') -or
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
    if ($seen.ContainsKey($id)) {throw 'Same loot claimed twice'}
    $seen[$id]=$true
    "Combat verified role=$role run=$run others=$Others item=$id section=$section"
}
$limitSave=[DateTime]::UtcNow.AddSeconds(40)
do {
    $saved=(Get-Content "$app\s3-status.txt" -Tail 3) -join ','
    if ($saved -eq 'connected 0,saving s3_world,saved s3_world') {break}
    if ([DateTime]::UtcNow -gt $limitSave) {throw 'Missing final checkpoint'}
    Start-Sleep -Seconds 1
} while ($true)
"Combat checkpoint complete run=$run clients=$full bots=$bots"
