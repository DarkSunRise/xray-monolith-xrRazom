# Windows 10+ x64. Start stays in the foreground so the server can be supervised.
param([Parameter(Mandatory=$true)][string]$Root, [switch]$Benchmark,
      [ValidateSet('start','save','stop','status')][string]$Action='start')
$ErrorActionPreference='Stop'
$root=(Resolve-Path -LiteralPath $Root).Path
if ((Get-Content "$root\s3-instance.txt" -First 1) -ne 'server') {throw 'Select a provisioned server folder.'}
if ($Benchmark -and (Get-Content "$root\s3-instance.txt")[1] -ne 'qa') {throw 'Use a disposable QA server for load tests.'}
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
    foreach ($ext in 'scop','scoc') {
        if (!(Test-Path "$slot.$ext") -or !(Get-Item "$slot.$ext").Length) {throw 'Incomplete world. Restore the complete save set first.'}
    }
    if ((Test-Path $roster) -or (Test-Path "$slot.xrr_peers")) {
        $bytes=[IO.File]::ReadAllBytes("$slot.xrr_peers")
        if ($bytes.Length -lt 12 -or [Text.Encoding]::ASCII.GetString($bytes,0,4) -ne 'XPRR') {
            throw 'Invalid player database header. Restore the complete save set first.'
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
$oldDriver=$env:ALSOFT_DRIVERS
try {
    $env:ALSOFT_DRIVERS='null'
    $p=Start-Process -FilePath $exe -WorkingDirectory "$root\bin" -ArgumentList $argsGame -WindowStyle Hidden -PassThru
} finally {
    $env:ALSOFT_DRIVERS=$oldDriver
}
"Server PID $($p.Id) $boot"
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
