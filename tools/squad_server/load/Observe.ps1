param([Parameter(Mandatory=$true)][string]$Root,
      [ValidateRange(0,99)][int]$Others=0)
$ErrorActionPreference='Stop'
$root=(Resolve-Path $Root).Path
if ($root -match '\s' -or $PSScriptRoot -match '\s') {throw 'Use paths without spaces'}
$peer="$root\peer1"
if ((Get-Content "$peer\s3-instance.txt")[1] -ne 'qa') {throw 'Use a QA profile'}
$port=(Select-String '^xrr_host_lan_port (\d+)' -Path "$root\server\appdata\user.ltx" | Select-Object -Last 1).Matches[0].Groups[1].Value
$flags="-nointro -no_focus -silent_error_mode -s3_hidden -xrr_role peer1 -xrr_peers 1 -xrr_connect 127.0.0.1:$port -xrr_test $PSScriptRoot\observer.lua -s3_others $Others"
$oldDriver=$env:ALSOFT_DRIVERS
try {
    $env:ALSOFT_DRIVERS='null'
    $p=Start-Process -FilePath "$peer\bin\AnomalyDX11AVX.exe" -WorkingDirectory "$peer\bin" -WindowStyle Hidden -ArgumentList $flags -PassThru
} finally {
    $env:ALSOFT_DRIVERS=$oldDriver
}
"Full client PID $($p.Id)"
if (!$p.WaitForExit(360000)) {throw 'Observer timeout'}
$file=Get-ChildItem "$peer\appdata\logs\xray*.log" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
$checks=($file | Select-String -SimpleMatch '[xrr_test]').Line
$checks | Select-Object -Last 4
if ($p.ExitCode -ne 0 -or !($checks -match 'DONE ok failures=0') -or !($checks -match "S3_OBSERVER others=$Others ")) {
    throw 'Observer failed. Check client log.'
}
if (!(Select-String -LiteralPath $file.FullName -Quiet -SimpleMatch '[s3server] leave confirmed=1')) {
    throw 'Observer left without a host acknowledgement'
}
if ($Others -eq 0) {Copy-Item $file.FullName "$root\profile.log" -Force}
