# Check a completed two-client run before the next start rotates the logs.
param([Parameter(Mandatory=$true)][string]$Root,
      [ValidateRange(2,100)][int]$MaxPlayers=32)
$ErrorActionPreference='Stop'
function Read-GameLog([string]$role) {
    $file=Get-ChildItem "$Root\$role\appdata\logs\xray*.log" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (!$file) {throw "Missing $role log"}
    Get-Content -LiteralPath $file.FullName
}
$server=Read-GameLog 'server'
if (!($server -match 'hidden window visible=0 foreground=0 active=1')) {throw 'Server window visible or active in foreground'}
$messages=$server -match '\[s3server\]'
if (!($messages -match 'audio gain=0\.00 ')) {throw 'Expected silent server listener'}
if (!($messages -match 'anchor id=0 online=1 body=0 enabled=0 visible=0 ai=0')) {throw 'Expected only a script anchor'}
if (!($messages -match "admission players=2 cap=$MaxPlayers ")) {throw 'Second player admission missing or cap mismatch'}
if ($server -match 'host-actor wire id minted|send_full to peer=|short grant|pool DRY') {throw 'Unexpected server avatar traffic or id shortage'}
$frames=$messages -match 'render world_ticks='
if (!$frames -or ($frames -match 'submitted=[1-9]') -or !($frames -match 'visible=0') -or ($frames -match 'visible=1')) {
    throw 'Server render or window suppression not confirmed'
}
if (!($frames -match 'paused=1') -or !($frames -match 'paused=0')) {throw 'No evidence of idle and active simulation'}
$active=$false
$start=0
$end=0
foreach ($line in $messages) {
    if ($line -match 'connected 2$') {$active=$true}
    if ($line -match 'connected [01]$') {$active=$false}
    if ($line -match 'render world_ticks=(\d+) .*submitted=0 paused=0') {
        if (!$active) {$start=[int]$Matches[1]}
        else {$end=[int]$Matches[1];break}
    }
}
if ($end -le $start) {throw 'Missing a live tick sample with both clients connected'}
foreach ($role in 'peer1','peer2') {
    $client=Read-GameLog $role
    if (!($client -match 'hidden window visible=0 foreground=0 active=1')) {throw "$role test window not hidden"}
    if (!($client -match 'send_full to host \(reliable\)')) {throw "$role did not seed equipment"}
    if (!($client -match 'S3_ROSTER other_players=1 host_avatar=0') -or !($client -match 'DONE ok failures=0')) {
        throw "$role roster or gameplay check failed"
    }
}
$frames | Select-Object -Last 4
"PASS server and roster checks, configured cap $MaxPlayers, two connected clients"
