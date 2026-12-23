# Makes a separate copy of an installed Squad3 for the online world. The game that
# you already have is only read: media are linked, everything else is copied.
# Run it again to update. Characters live on the server, the key to them in this copy.
param([string]$Game, [string]$Destination, [string]$Name)
$ErrorActionPreference='Stop'
$package=$PSScriptRoot
function Test-Game([string]$Path) {
    $Path -and (Test-Path -LiteralPath "$Path\db\files.db0") -and
        (Test-Path -LiteralPath "$Path\gamedata\scripts\zcc_casual_coop.script")
}
if (!$Game) {
    foreach ($near in "$package\..","$package\..\Game","$package\..\build\mt\Game","$package\..\GAMMA-MT\Game") {if (Test-Game $near) {$Game=$near;break}}
}
if (!$Game) {
    Add-Type -AssemblyName System.Windows.Forms
    $dialog=[Windows.Forms.FolderBrowserDialog]::new()
    $dialog.Description='Squad3: Game (db, bin, gamedata)'
    if ($dialog.ShowDialog() -ne 'OK') {return}
    $Game=$dialog.SelectedPath
}
if (!(Test-Game $Game)) {throw "Not the Game folder of an installed Squad3: $Game"}
$Game=(Resolve-Path -LiteralPath $Game).ProviderPath.TrimEnd('\')
$dest=if ($Destination) {[IO.Path]::GetFullPath($Destination)} else {"$(Split-Path $Game -Parent)\Squad3-Online"}
if (Get-Process AnomalyDX11AVX -ErrorAction SilentlyContinue | Where-Object Path -eq "$dest\bin\AnomalyDX11AVX.exe") {throw 'Close the online game first'}

if (!(Test-Path -LiteralPath "$dest\s3-online.txt")) {
    # Our own interrupted copy: there is no character in it yet, so start over.
    if (Test-Path -LiteralPath "$dest\s3-copying.txt") {[IO.Directory]::Delete($dest,$true)}
    if (Test-Path -LiteralPath $dest) {throw "Foreign folder, check and remove it first: $dest"}
    [void][IO.Directory]::CreateDirectory($dest)
    [IO.File]::WriteAllText("$dest\s3-copying.txt",'')
    Add-Type -Namespace S3 -Name Disk -MemberDefinition '[DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)] public static extern bool CreateHardLinkW(string link, string file, System.IntPtr zero);'
    $linked=[Collections.Generic.HashSet[string]]::new([string[]]('.dds','.ogf','.omf','.ogg','.wav','.thm','.geom','.geomx','.cform','.avi','.ogm'),[StringComparer]::OrdinalIgnoreCase)
    'Copying, this takes a few minutes'
    $done=0
    foreach ($sub in 'bin','db','gamedata') {
        [void][IO.Directory]::CreateDirectory("$dest\$sub")
        foreach ($folder in [IO.Directory]::EnumerateDirectories("$Game\$sub",'*','AllDirectories')) {
            [void][IO.Directory]::CreateDirectory($dest+$folder.Substring($Game.Length))
        }
        foreach ($file in [IO.Directory]::EnumerateFiles("$Game\$sub",'*','AllDirectories')) {
            if ([IO.Path]::GetFileName($file) -eq 'xrrazom_lan_id.bin') {continue}
            $to=$dest+$file.Substring($Game.Length)
            if ($sub -eq 'db' -or $linked.Contains([IO.Path]::GetExtension($file))) {
                if (![S3.Disk]::CreateHardLinkW($to,$file,[IntPtr]::Zero)) {throw "Cannot link $file. Squad3 has to be on an NTFS disk."}
            } else {[IO.File]::Copy($file,$to)}
            if (++$done % 10000 -eq 0) {"  $done files"}
        }
    }
    foreach ($plain in 'fsgame.ltx','default-44100.mhr','default-48000.mhr') {Copy-Item -LiteralPath "$Game\$plain" "$dest\$plain"}
    foreach ($sub in 'logs','savedgames','screenshots') {[void][IO.Directory]::CreateDirectory("$dest\appdata\$sub")}
    Get-ChildItem -LiteralPath "$Game\appdata" -Filter *.ltx -File | Copy-Item -Destination "$dest\appdata"
    # The server decides these. Everything else stays as the player has it.
    $settings=@([IO.File]::ReadAllLines("$dest\appdata\user.ltx",[Text.Encoding]::GetEncoding(1251)) |
        Where-Object {$_ -notmatch '^(xrr_host_session|xrr_host_steam|xrr_skip_mod_check) '})
    $settings+='xrr_host_session off','xrr_host_steam off','xrr_skip_mod_check off'
    [IO.File]::WriteAllLines("$dest\appdata\user.ltx",$settings,[Text.Encoding]::GetEncoding(1251))
}
foreach ($file in Get-ChildItem -LiteralPath "$package\files" -Recurse -File) {
    $to="$dest"+$file.FullName.Substring("$package\files".Length)
    [void][IO.Directory]::CreateDirectory((Split-Path $to -Parent))
    # Never write into a file that the original game may share.
    if (Test-Path -LiteralPath $to) {Remove-Item -LiteralPath $to -Force}
    Copy-Item -LiteralPath $file.FullName $to
}
if (Test-Path -LiteralPath "$package\server.txt") {Copy-Item -LiteralPath "$package\server.txt" "$dest\server.txt" -Force}
Get-ChildItem -LiteralPath $dest -Recurse -File -Include *.ps1,*.cmd,*.script | Unblock-File
# The server knows a character by this name, so it cannot stay the default one.
$cp1251=[Text.Encoding]::GetEncoding(1251)
$settings=@([IO.File]::ReadAllLines("$dest\appdata\user.ltx",$cp1251))
$valid='^(?!player$)[A-Za-z0-9_]{1,20}$'
$current=$settings | Where-Object {$_ -match '^xrr_player_name (.+)$'} | ForEach-Object {$Matches[1].Trim()} | Select-Object -Last 1
if (!$Name) {$Name=$current}
while ($Name -notmatch $valid) {$Name=Read-Host 'Your name in the Zone (1 to 20 Latin letters, digits or _)'}
if ($Name -ne $current) {
    $settings=@($settings | Where-Object {$_ -notmatch '^xrr_player_name '})+"xrr_player_name $Name"
    [IO.File]::WriteAllLines("$dest\appdata\user.ltx",$settings,$cp1251)
}
# The co-op leaves the chat without a key, and squads are made there.
if (!($settings -match '^bind(_sec)? (xrr_chat .*|\S+ kRETURN\s*)$')) {
    $settings+='bind xrr_chat kRETURN'
    [IO.File]::WriteAllLines("$dest\appdata\user.ltx",$settings,$cp1251)
}
[IO.File]::WriteAllText("$dest\s3-online.txt",'installed')
[IO.File]::Delete("$dest\s3-copying.txt")
"Ready, $Name. Start $dest\Play.cmd"
