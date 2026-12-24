param([Parameter(Mandatory=$true)][string]$Sdk)
$ErrorActionPreference='Stop'
$root=(Resolve-Path "$PSScriptRoot\..\..").Path
$Sdk=(Resolve-Path -LiteralPath $Sdk).Path
Push-Location $root
try {
    git submodule update --init --recursive
    if ($LASTEXITCODE) {throw 'Could not fetch the pinned Optick submodule'}
    & .\tools\setup_steamworks.ps1 -Sdk $Sdk
    $msbuild=& "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe" -prerelease -latest -products '*' -version '[18.0,19.0)' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -find 'MSBuild\**\Bin\amd64\MSBuild.exe' | Select-Object -First 1
    if (!$msbuild) {throw "Install Visual Studio 2026 with C++ x64 and Windows SDK 26100"}
    $gameTag=(Get-Content -Raw -LiteralPath "$PSScriptRoot\native\build-tag.txt").Trim()
    if ($gameTag -cnotmatch '^-[a-zA-Z0-9._-]+$') {throw 'Invalid Squad3 game tag'}
    & $msbuild 'src\engine.sln' /p:Configuration=DX11-AVX /p:Platform=x64 /p:WindowsTargetPlatformVersion=10.0.26100.0 /p:PlatformToolset=v145 "/p:XrrBuildTag=$gameTag" /m:3 /p:CL_MPCount=10 /nologo /nodeReuse:false /v:m /clp:ErrorsOnly
    if ($LASTEXITCODE) {throw 'MSBuild failed'}
    Get-ChildItem _build -Filter AnomalyDX11AVX.exe -Recurse|Select-Object FullName,Length,LastWriteTime
} finally {
    Pop-Location
}
