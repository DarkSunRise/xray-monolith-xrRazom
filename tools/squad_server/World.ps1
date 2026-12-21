# Windows 10+ x64. Start stays in the foreground so the server can be supervised.
param([Parameter(Mandatory=$true)][string]$Root, [switch]$Benchmark, [switch]$AllPoses, [switch]$ShortPrediction, [switch]$Lighting,
      [switch]$Bar, [ValidateSet('start','save','stop','status')][string]$Action='start')
$ErrorActionPreference='Stop'
$root=(Resolve-Path -LiteralPath $Root).Path
if ((Get-Content "$root\s3-instance.txt" -First 1) -ne 'server') {throw 'Select a provisioned server folder.'}
if ((Get-Content "$root\s3-instance.txt")[2] -eq 'travel' -and $Action -eq 'start') {
    throw 'Travel hosts require the travel coordinator and its admission gate.'
}
if ($Benchmark -and (Get-Content "$root\s3-instance.txt")[1] -ne 'qa') {throw 'Use a disposable QA server for load tests.'}
if (($AllPoses -or $ShortPrediction -or $Lighting -or $Bar) -and !$Benchmark) {throw 'QA flags require -Benchmark'}
$app="$root\appdata"
$status="$app\s3-status.txt"
$cmd="$app\s3-command.txt"
$exe="$root\bin\Squad3Server.exe"
$proc=Get-Process -Name Squad3Server -ErrorAction SilentlyContinue | Where-Object Path -eq $exe
if ($Action -eq 'status') {
    if ($proc) { "Running PID $($proc.Id)" } else { 'Stopped' }
    if (Test-Path -LiteralPath $status) {Get-Content -LiteralPath $status -Tail 10}
    return
}
if ($Action -ne 'start') {
    if (!$proc) {throw 'Server is not running'}
    if ((Test-Path -LiteralPath $cmd) -and (Get-Item -LiteralPath $cmd).Length) {throw 'A previous command is pending'}
    [IO.File]::WriteAllText($cmd,$Action,[Text.Encoding]::ASCII)
    "Queued $Action. Check status for confirmation."
    return
}
if ($proc) {throw 'Server is already running'}
$slot="$app\savedgames\s3_world"
$roster="$app\s3-has-players.txt"
$boot='-s3_new'
if ((Test-Path "$slot.scop") -or (Test-Path "$slot.scoc") -or (Test-Path "$slot.xrr_peers") -or (Test-Path $roster)) {
    if ($Bar) {throw 'Use -Bar only when creating a fresh benchmark world'}
    foreach ($ext in 'scop','scoc') {
        if (!(Test-Path "$slot.$ext") -or !(Get-Item "$slot.$ext").Length) {throw 'Incomplete world. Restore the complete save set first.'}
    }
    if ((Test-Path $roster) -or (Test-Path "$slot.xrr_peers")) {
        $reader=[IO.BinaryReader]::new([IO.File]::OpenRead("$slot.xrr_peers"))
        try { $bytes=$reader.ReadBytes(12) } finally { $reader.Dispose() }
        if ($bytes.Length -lt 12 -or [Text.Encoding]::ASCII.GetString($bytes,0,4) -ne 'XPRR') {
            throw 'Invalid player database header. Restore the complete save set first.'
        }
        $version=[BitConverter]::ToUInt32($bytes,4)
        if ($version -lt 12 -or $version -gt 20) {
            throw 'Unsupported player database version. Use the matching engine build.'
        }
        # Match XrrPeerDb::profile_limit before touching any runtime files.
        if ([BitConverter]::ToUInt32($bytes,8) -gt 256) {
            throw 'The player database exceeds the 256-profile load limit. Preserve this checkpoint and restore a complete supported backup.'
        }
        [IO.File]::WriteAllText($roster,'1')
    }
    $boot='-s3_load s3_world'
}
if (Test-Path $status) {
    $old="$app\logs\s3-status-$([DateTime]::UtcNow.Ticks).txt"
    Move-Item -LiteralPath $status -Destination $old
}
[IO.File]::WriteAllText($cmd,'')
$argsGame="-nointro -no_focus -silent_error_mode -s3_server $boot"
if ($Benchmark) {$argsGame+=' -s3_bench'}
if ($AllPoses) {$argsGame+=' -s3_all_poses'}
if ($ShortPrediction) {$argsGame+=' -s3_short_prediction'}
if ($Lighting) {$argsGame+=' -s3_lighting'}
if ($Bar) {$argsGame+=' -s3_bar'}
$oldDriver=$env:ALSOFT_DRIVERS
try {
    $env:ALSOFT_DRIVERS='null'
    $p=Start-Process -FilePath $exe -WorkingDirectory "$root\bin" -ArgumentList $argsGame -WindowStyle Hidden -PassThru
} finally {
    $env:ALSOFT_DRIVERS=$oldDriver
}
"Server PID $($p.Id) $boot"
if ($Benchmark) {
    # Bind comparison flags to a particular process, even if a PID is reused.
    $stamp=$p.StartTime.ToUniversalTime().Ticks
    $metadata="$($p.Id) $stamp short_prediction=$([int]$ShortPrediction.IsPresent) all_poses=$([int]$AllPoses.IsPresent)"
    if ($Lighting) {$metadata+=' lighting=1'}
    [IO.File]::WriteAllText("$app\s3-benchmark.txt",$metadata,[Text.Encoding]::ASCII)
}
$n=0
do {
    $done=$p.WaitForExit(1000)
    if (Test-Path -LiteralPath $status) {
        $events=@(Get-Content -LiteralPath $status)
        while ($n -lt $events.Count) {
            if ($events[$n] -eq 'saved s3_world' -and (Test-Path "$slot.xrr_peers")) {
                [IO.File]::WriteAllText($roster,'1')
            }
            Write-Output $events[$n]
            $n++
        }
    }
} while (!$done)
if ($p.ExitCode -ne 0 -or !$n -or $events[-1] -ne 'stopping') {
    throw "Server exited without a confirmed shutdown (exit $($p.ExitCode)). See $app\logs"
}
