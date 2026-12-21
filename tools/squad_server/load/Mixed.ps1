# Join with a full client first, then verify every lightweight player's
# in-world avatar for ten seconds. Keep this separate from timed pure runs.
param([Parameter(Mandatory=$true)][string]$Root,
      [ValidateRange(2,100)][int]$Players=32,
      [ValidateSet('idle','loose','move','spread','cross','split','patrol')][string]$Scenario='idle',
      [ValidateRange(100,10000)][int]$Stagger=400,
      [ValidateRange(100,5000)][int]$Drain=150,
      [ValidateRange(15,120)][int]$Seconds=30,
      [ValidatePattern('^[a-zA-Z0-9_-]+$')][string]$Label='mixed')
$ErrorActionPreference='Stop'
$Root=(Resolve-Path $Root).Path
if ($Root -match '\s' -or $PSScriptRoot -match '\s') {throw 'Use paths without spaces'}
$dir="$Root\results\$Label-$Players"
if (Test-Path $dir) {throw "Existing results at $dir"}
if (!(Test-Path "$Root\profile.log")) {throw 'Run Observe.ps1 first'}
$expected=$Players-1
$started=Get-Date
$shell=if ($PSVersionTable.PSEdition -eq 'Core') {"$PSHOME\pwsh.exe"} else {"$PSHOME\powershell.exe"}
$observer=Start-Process -FilePath $shell -WindowStyle Hidden -PassThru -ArgumentList "-NoProfile -File $PSScriptRoot\Observe.ps1 -Root $Root -Others $expected" -RedirectStandardOutput "$Root\$Label-observer.txt" -RedirectStandardError "$Root\$Label-error.txt"
$ready=$false
do {
    Start-Sleep -Seconds 1
    $log=Get-ChildItem "$Root\peer1\appdata\logs\xray*.log" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($log -and $log.LastWriteTime -gt $started) {
        $ready=Select-String -Quiet -Path $log.FullName -SimpleMatch 'S3_OBSERVER ready'
    }
    if ($observer.HasExited -or (Get-Date) -gt $started.AddMinutes(3)) {throw "Full client failed to join. Check $Label-error.txt"}
} until ($ready)
# Keep the full client's independent evidence even if the server failed
# the strict send check while draining the lightweight clients.
$runError=$null
try {
    & "$PSScriptRoot\Run.ps1" -Root $Root -Players $Players -Observers 1 -Label $Label -Seconds $Seconds -Stagger $Stagger -Drain $Drain -Scenario $Scenario
} catch {
    if (!(Test-Path "$dir\server.log")) {throw}
    $runError=$_
}
if (!$observer.WaitForExit(60000) -or $observer.ExitCode -ne 0) {throw "Check $Label-error.txt"}
$log=Get-ChildItem "$Root\peer1\appdata\logs\xray*.log" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
$proof=($log | Select-String -SimpleMatch "S3_OBSERVER others=$expected ").Line
$proof | Set-Content "$dir\observer.txt" -Encoding ASCII
if (@($proof).Count -lt 10) {throw 'Roster not confirmed'}
if (!(Select-String -Path "$dir\server.log" -SimpleMatch "peers=$Players ready=$Players alive=$Players " -Quiet)) {throw 'No server confirmation'}
"Full client observed $expected live avatars"
if ($runError) {throw $runError}
"PASS mixed test"
