param([Parameter(Mandatory=$true)][string]$Root,
      [Parameter(Mandatory=$true)][ValidateSet('seed','resume')][string]$Phase,
      [ValidatePattern('^[a-z0-9_]+$')][string]$Run='ds01',
      [int]$Port=28751)
$ErrorActionPreference='Stop'
$Root=(Resolve-Path -LiteralPath $Root).Path
if ($Root -match '\s' -or $PSScriptRoot -match '\s') {throw 'Use paths without spaces'}
$sync="$Root\sync"
[void][IO.Directory]::CreateDirectory($sync)
$app="$Root\server\appdata"
$status="$app\s3-status.txt"
if ((Get-Content "$Root\server\s3-instance.txt")[1] -ne 'qa') {throw 'Expected a QA server'}
$events=@(Get-Content $status)
$expected=if ($Phase -eq 'seed') {'starting new'} else {'loading s3_world'}
if ($events[0] -ne $expected -or $events[-1] -ne 'connected 0') {
    throw "Start the server and wait for '$expected', 'ready' and 'connected 0' first."
}
$token="$Run $Phase"
$processes=@()
$dirs=@()
foreach ($i in 1,2) {
    $dir="$Root\peer$i"
    if ((Get-Content "$dir\s3-instance.txt")[1] -ne 'qa') {throw 'Expected QA clients'}
    $log="$dir\appdata\logs"
    $dirs+=$log
    foreach ($signal in 'ready','release') {[IO.File]::WriteAllText("$log\s3-$signal.txt",'')}
    $flags="-nointro -no_focus -silent_error_mode -xrr_role peer$i -xrr_peers 2 -xrr_connect 127.0.0.1:$Port -xrr_test $PSScriptRoot\clients.lua -s3_phase $Phase -s3_run $Run -s3_other SquadQA$(3-$i) -s3_sync $sync"
    $oldDriver=$env:ALSOFT_DRIVERS
    try {
        $env:ALSOFT_DRIVERS='null'
        $p=Start-Process -FilePath "$dir\bin\AnomalyDX11AVX.exe" -WorkingDirectory "$dir\bin" -WindowStyle Hidden -ArgumentList "$flags -s3_hidden" -PassThru
    } finally {
        $env:ALSOFT_DRIVERS=$oldDriver
    }
    "peer$i PID $($p.Id)"
    $processes+=$p
    if ($i -eq 1) {Start-Sleep -Seconds 10}
}
$deadline=[DateTime]::UtcNow.AddMinutes(10)
do {
    Start-Sleep -Seconds 1
    if ($processes.Where({$_.HasExited}).Count) {throw 'Peer exited early, see game logs'}
    if ([DateTime]::UtcNow -gt $deadline) {throw 'Timed out waiting for peers'}
} until ($dirs.Where({(Get-Content "$_\s3-ready.txt" -First 1) -eq $token}).Count -eq 2)
foreach ($log in $dirs) {Get-Content "$log\s3-snapshot.txt"}
$before=@(Get-Content $status).Count
& "$PSScriptRoot\..\World.ps1" -Root "$Root\server" -Action save
$deadline=[DateTime]::UtcNow.AddSeconds(50)
do {
    Start-Sleep -Seconds 1
    if ([DateTime]::UtcNow -gt $deadline) {throw 'Save timeout'}
} until ((Get-Content $status | Select-Object -Skip $before) -contains 'saved s3_world')
foreach ($ext in 'scop','scoc','xrr_peers') {
    if (!(Get-Item "$app\savedgames\s3_world.$ext").Length) {throw "Missing $ext"}
}
foreach ($log in $dirs) {
    [IO.File]::WriteAllText("$log\s3-release.txt",$token,[Text.Encoding]::ASCII)
    Start-Sleep -Seconds 2
}
foreach ($p in $processes) {
    if (!$p.WaitForExit(60000) -or $p.ExitCode -ne 0) {throw 'Client shutdown failed'}
}
foreach ($log in $dirs) {
    $file=Get-ChildItem "$log\xray*.log" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    $lines=($file | Select-String -SimpleMatch '[xrr_test]').Line
    $lines | Set-Content "$log\s3-$Run-$Phase.txt"
    if (!($lines -match 'DONE ok failures=0') -or !($lines -match 'S3_SEES ') -or
        !($lines -match "S3_READY $Phase") -or ($Phase -eq 'seed' -and !($lines -match 'S3_TRANSFER '))) {
        throw "Check $file"
    }
}
$deadline=[DateTime]::UtcNow.AddSeconds(50)
do {
    Start-Sleep -Seconds 1
    $events=@(Get-Content $status)
    if ([DateTime]::UtcNow -gt $deadline) {throw 'Missing last-disconnect save'}
} until ($events -contains 'connected 2' -and ($events[-3..-1] -join ',') -eq 'connected 0,saving s3_world,saved s3_world')
"PASS $token"
