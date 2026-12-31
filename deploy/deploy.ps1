param(
    [Parameter(Mandatory = $true)][string]$HostIp,
    [string]$User = "root",
    [int]$Port = 22,
    [string]$KeyPath = ""
)

$ErrorActionPreference = "Stop"
$dir = Split-Path -Parent $PSScriptRoot
$stage = Join-Path $env:TEMP "sanyarcobot_deploy"

New-Item -ItemType Directory -Force -Path $stage | Out-Null
Get-ChildItem $stage -Force | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item "$dir\bot.py","$dir\requirements.txt","$dir\.env","$dir\Dockerfile","$dir\docker-compose.yml","$dir\deploy\server_setup.sh","$dir\deploy\sanyarcobot.service" $stage -Force

$sshOpts = @("-p", "$Port", "-o", "StrictHostKeyChecking=accept-new")
$scpOpts = @("-P", "$Port", "-o", "StrictHostKeyChecking=accept-new")
if ($KeyPath) {
    $sshOpts += @("-i", $KeyPath)
    $scpOpts += @("-i", $KeyPath)
}

$target = "$User@$HostIp"

Write-Host "==> Uploading project to $target:/opt/sanyarcobot_src"
& scp @scpOpts "$stage\." "$target`:/opt/sanyarcobot_src/"
if ($LASTEXITCODE -ne 0) { throw "Upload failed" }

Write-Host "==> Running server setup"
& ssh @sshOpts $target "bash /opt/sanyarcobot_src/server_setup.sh"
if ($LASTEXITCODE -ne 0) { throw "Setup failed" }
Write-Host "DONE"
