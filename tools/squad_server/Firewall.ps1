# Lets players reach the maps of an online world. Run it once as administrator, after
# provision.py and before the first start. Windows blocks a program whose first
# question about the network nobody has answered, and a block is stronger than any permission.
param([Parameter(Mandatory=$true)][string]$World)
$ErrorActionPreference='Stop'
$World=(Resolve-Path -LiteralPath $World).ProviderPath
$config=Get-Content -LiteralPath "$World\world.json" -Raw | ConvertFrom-Json
$port=$config.port
foreach ($map in $config.maps) {
    $exe="$World\maps\$($map.level)\bin\Squad3Server.exe"
    if (!(Test-Path -LiteralPath $exe)) {throw "Missing $exe"}
    # Only the rules for this very file.
    Get-NetFirewallApplicationFilter -Program $exe -ErrorAction SilentlyContinue | Get-NetFirewallRule | Remove-NetFirewallRule
    [void](New-NetFirewallRule -DisplayName "Squad3 $($map.level) UDP $port" -Direction Inbound -Action Allow -Protocol UDP -LocalPort $port -Program $exe)
    "$($map.level)  UDP $port"
    $port++
}
