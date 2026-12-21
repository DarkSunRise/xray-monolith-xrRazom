param([Parameter(Mandatory=$true)][string]$Root,
      [ValidateRange(1,100)][int[]]$Players=@(8,16,32),
      [ValidateSet('idle','loose','move','spread','cross','split','patrol')][string]$Scenario='idle',
      [switch]$Tags, [switch]$Shots, [switch]$Abrupt, [switch]$Refill,
      [switch]$RefillBurst, [ValidateRange(0,9)][int]$Cohort=0,
      [ValidateRange(10,600)][int]$Seconds=60,
      [ValidateRange(100,10000)][int]$Stagger=650,
      [ValidateRange(100,5000)][int]$Drain=250,
      [ValidateRange(0,2)][int]$Observers=0,
      [switch]$Combat,
      [ValidatePattern('^[a-zA-Z0-9_-]+$')][string]$Label='series')
$ErrorActionPreference='Stop'
if ($Scenario -eq 'cross' -and $Seconds -lt 40) {throw 'Use at least 40 seconds to cross groups'}
if ($Scenario -eq 'patrol' -and ($Seconds -lt 25 -or ($Players | Where-Object {$_ -lt 2}))) {throw 'Patrol requires two groups for at least 25 seconds'}
$Root=(Resolve-Path $Root).Path
$s="$Root\server"
$app="$s\appdata"
if ((Get-Content "$s\s3-instance.txt")[1] -ne 'qa') {throw 'Expected disposable server'}
$hostProcess=Get-Process Squad3Server | Where-Object Path -eq "$s\bin\Squad3Server.exe"
if (!$hostProcess -or @($hostProcess).Count -ne 1) {throw 'Start the QA host first'}
$comparison=''
if (Test-Path -LiteralPath "$app\s3-benchmark.txt") {
    $stamp=$hostProcess.StartTime.ToUniversalTime().Ticks
    $metadata=[IO.File]::ReadAllText("$app\s3-benchmark.txt")
    if ($metadata -match "^$($hostProcess.Id) $stamp (short_prediction=[01] all_poses=[01](?: lighting=1)?)$") {
        $comparison=' '+$Matches[1]
    }
}
$port=(Select-String '^xrr_host_lan_port (\d+)' -Path "$app\user.ltx" | Select-Object -Last 1).Matches[0].Groups[1].Value
$log=Get-ChildItem "$app\logs\xray*.log" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (!(Select-String -Quiet -SimpleMatch "[s3bench] loopback 127.0.0.1:$port" -Path $log.FullName)) {throw 'Start with -Benchmark'}
if ($Combat -and $Observers -lt 1) {throw 'Combat requires at least one full client'}
$profileName=if ($Combat) {'combat-profile.log'} else {'profile.log'}
if ($Root -match '\s' -or !(Test-Path "$Root\$profileName")) {throw "Use a path without spaces and capture $profileName first"}
function Get-TickMs {return [Environment]::TickCount -band 0xffffffffL}
foreach ($n in $Players) {
    $peers=$n-$Observers
    if ($peers -lt 1) {throw 'Expected at least one load peer'}
    $events=@(Get-Content "$app\s3-status.txt")
    $last=($events -match '^connected ' | Select-Object -Last 1)
    if ($last -ne "connected $Observers") {throw "Unexpected server state before run ($last)"}
    $dir="$Root\results\$Label-$n"
    if (Test-Path $dir) {throw "Use a fresh label. Existing results at $dir"}
    [void][IO.Directory]::CreateDirectory($dir)
    $log.Refresh()
    $offset=$log.Length
    $flags="--profile $Root\$profileName --port $port --players $peers --observers $Observers --seconds $Seconds --stagger $Stagger --drain $Drain --timeout 60"
    $flags+=" --scenario $Scenario --tags $([int]$Tags.IsPresent) --shots $([int]$Shots.IsPresent) --abrupt $([int]$Abrupt.IsPresent)"
    if ($Refill) {$flags+=' --refill 1'}
    if ($RefillBurst) {$flags+=' --refill-burst 1'}
    if ($Cohort) {$flags+=" --cohort $Cohort"}
    "ms,cpu_ms,working_bytes,private_bytes,driver_ms,driver_bytes" | Set-Content "$dir\usage.csv" -Encoding ASCII
    $t=Get-TickMs
    "start_ms=$t total=$n bots=$peers seconds=$Seconds stagger=$Stagger drain=$Drain scenario=$Scenario tags=$([int]$Tags.IsPresent) shots=$([int]$Shots.IsPresent) abrupt=$([int]$Abrupt.IsPresent) refill=$([int]($Refill -or $RefillBurst)) refill_burst=$([int]$RefillBurst.IsPresent) cohort=$Cohort$comparison" | Set-Content "$dir\run.txt" -Encoding ASCII
    "Starting $n players ($peers load clients), $Seconds seconds at full count in $Scenario"
    $p=Start-Process -FilePath "$s\bin\S3Load.exe" -WorkingDirectory "$s\bin" -WindowStyle Hidden -ArgumentList $flags -PassThru -RedirectStandardOutput "$dir\client.log" -RedirectStandardError "$dir\errors.log"
    do {
        if ($hostProcess.HasExited) {throw 'Server exited during the run'}
        $hostProcess.Refresh()
        $p.Refresh()
        if (!$p.HasExited) {
            $cpu=[long]$hostProcess.TotalProcessorTime.TotalMilliseconds
            $botCpu=[long]$p.TotalProcessorTime.TotalMilliseconds
            "$(Get-TickMs),$cpu,$($hostProcess.WorkingSet64),$($hostProcess.PrivateMemorySize64),$botCpu,$($p.PrivateMemorySize64)" | Add-Content "$dir\usage.csv" -Encoding ASCII
        }
    } while (!$p.WaitForExit(500))
    $p.WaitForExit()
    $finish=[DateTime]::UtcNow.AddSeconds(35)
    do {
        Start-Sleep -Seconds 1
        $after=@(Get-Content "$app\s3-status.txt" | Select-Object -Skip $events.Count)
        $saved=($after.Count -ge 3 -and ($after[-3..-1] -join ',') -eq 'connected 0,saving s3_world,saved s3_world')
    } until ($saved -or [DateTime]::UtcNow -gt $finish -or $hostProcess.HasExited)
    Start-Sleep -Seconds 1
    $after | Set-Content "$dir\status.txt" -Encoding ASCII
    $fs=[IO.File]::Open($log.FullName,'Open','Read','ReadWrite')
    try {
        $fs.Position=$offset
        $dst=[IO.File]::Create("$dir\server.log")
        try {$fs.CopyTo($dst)} finally {$dst.Dispose()}
    } finally {$fs.Dispose()}
    Get-Content "$dir\client.log" -Tail 3
    if ($p.ExitCode -ne 0 -or !$saved -or !($after -contains "connected $n")) {
        throw "Run incomplete. See $dir"
    }
    if (Select-String -Path "$dir\server.log" -Quiet -Pattern 'RELIABLE SEND FAILED|Malformed message|short grant|pool DRY|FATAL ERROR') {
        throw "Server reported a protocol or capacity error. See $dir"
    }
    "Finished $n players, server checkpoint confirmed"
}
