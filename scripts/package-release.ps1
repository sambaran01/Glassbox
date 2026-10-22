[CmdletBinding()]
param(
    [Parameter()]
    [string]$Commit = "HEAD"
)

$ErrorActionPreference = "Stop"
$scriptDirectory = Split-Path -Parent $MyInvocation.MyCommand.Path
$repositoryRoot = (Resolve-Path (Join-Path $scriptDirectory "..")).Path
$archivePath = Join-Path $repositoryRoot "infra/terraform/aws/.build/glassbox-source.zip"
$archiveDirectory = Split-Path -Parent $archivePath
New-Item -ItemType Directory -Force -Path $archiveDirectory | Out-Null

$resolvedCommit = (& git -C $repositoryRoot rev-parse --verify "$Commit^{commit}").Trim()
if ($LASTEXITCODE -ne 0 -or $resolvedCommit -notmatch '^[0-9a-f]{40}$') {
    throw "Could not resolve '$Commit' to a full Git commit SHA."
}

& git -C $repositoryRoot archive --format=zip --output=$archivePath $resolvedCommit
if ($LASTEXITCODE -ne 0) {
    throw "git archive failed for $resolvedCommit."
}

Write-Output "Commit:  $resolvedCommit"
Write-Output "Archive: $archivePath"
Write-Output "Set app_release_ref to the exact commit above before planning or applying."
