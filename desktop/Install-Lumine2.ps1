# Requires Git, uv, an NVIDIA GPU and the official weights.
[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$ModelPath)
$ErrorActionPreference = "Stop"
$weights = (Resolve-Path -LiteralPath $ModelPath).ProviderPath
if (!(Test-Path -LiteralPath (Join-Path $weights "config.json") -PathType Leaf)) {
    throw "Choose a downloaded LumineResearch/Lumine2 checkpoint directory."
}
Get-Command git,uv -CommandType Application -ErrorAction Stop | Out-Null
$revision = "0faaf2ad8dc688fd5b193726e64d4433900103c0"
$homeDir = Join-Path $env:LOCALAPPDATA "HSR-Assistant\Lumine2-$revision"
if (!(Test-Path -LiteralPath $homeDir)) {
    git clone --no-checkout https://github.com/LumineResearch/Lumine2.git $homeDir
    if ($LASTEXITCODE) { throw "Lumine2 clone failed" }
    git -C $homeDir checkout --detach $revision
    if ($LASTEXITCODE) { throw "Lumine2 checkout failed" }
}
$head = git -C $homeDir rev-parse HEAD
if ($LASTEXITCODE -or $head -ne $revision) { throw "Unexpected Lumine2 version" }
git -C $homeDir diff --quiet HEAD -- server
if ($LASTEXITCODE) { throw "Local server source has changed" }
$installer = Join-Path $homeDir "server\install.ps1"
& powershell.exe -NoProfile -File $installer -ModelPath $weights
if ($LASTEXITCODE) { throw "Lumine2 installation or GPU test failed" }
Write-Host "Ready. Restart HSR-Assistant."
