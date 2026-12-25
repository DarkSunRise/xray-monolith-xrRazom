$ErrorActionPreference='Stop'
$server="$(Get-Content -LiteralPath "$PSScriptRoot\server.txt" -TotalCount 1 -ErrorAction SilentlyContinue)".Trim()
if ($server -notmatch '^([A-Za-z0-9.-]+?)(?::(\d+))?$') {throw 'Write the address of the server into server.txt: ADDRESS or ADDRESS:PORT'}
$name,$port=$Matches[1],$Matches[2]
if (!$port) {$port=28780}
$ip=[Net.Dns]::GetHostAddresses($name) | Where-Object AddressFamily -eq InterNetwork | Select-Object -First 1
if (!$ip) {throw "Unknown address $name"}
# A new number for every start: the game remembers its route between maps by it.
$run=[guid]::NewGuid().ToString('N')
Start-Process "$PSScriptRoot\bin\AnomalyDX11AVX.exe" -WorkingDirectory "$PSScriptRoot\bin" -ArgumentList "-nointro -s3_ingame -s3_online ${ip}:$port -s3_run $run"
