param([Parameter(Mandatory=$true)][string]$Game)
$ErrorActionPreference='Stop'
$Game=(Resolve-Path -LiteralPath $Game).Path
if (((Get-Content -LiteralPath "$Game\s3-instance.txt" -TotalCount 2) -join ',') -notin 'server,qa','server,online') {
    throw 'Build against an isolated --role load server'
}
if (!(Test-Path -LiteralPath "$Game\bin\GameNetworkingSockets.dll")) {throw 'Missing GameNetworkingSockets.dll'}
$vswhere=Join-Path ([Environment]::GetFolderPath('ProgramFilesX86')) 'Microsoft Visual Studio\Installer\vswhere.exe'
$msbuild=& $vswhere -prerelease -latest -products '*' -version '[18.0,19.0)' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -find 'MSBuild\**\Bin\amd64\MSBuild.exe' | Select-Object -First 1
if (!$msbuild) {throw 'Install Visual Studio 2026 with C++ x64 and Windows SDK 26100'}
& $msbuild "$PSScriptRoot\S3Load.vcxproj" "/p:QAPath=$Game" /p:Configuration=Release /p:Platform=x64 /nologo /nodeReuse:false /v:m
if ($LASTEXITCODE) {throw 'Failed to build S3Load'}
Get-Item -LiteralPath "$Game\bin\S3Load.exe" | Select-Object FullName,Length,LastWriteTime
