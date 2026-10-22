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
$commitTimestampText = (& git -C $repositoryRoot show -s --format=%ct $resolvedCommit).Trim()
if ($LASTEXITCODE -ne 0 -or $commitTimestampText -notmatch '^\d+$') {
    throw "Could not read the commit timestamp for $resolvedCommit."
}
$commitTimestamp = [DateTimeOffset]::FromUnixTimeSeconds([long]$commitTimestampText)
$reservedPath = ((& git -C $repositoryRoot ls-tree -r --name-only $resolvedCommit -- GLASSBOX_RELEASE_COMMIT) -join "").Trim()
if ($LASTEXITCODE -ne 0) {
    throw "Could not inspect the tree for $resolvedCommit."
}
if ($reservedPath) {
    throw "Commit $resolvedCommit already contains the reserved GLASSBOX_RELEASE_COMMIT path."
}

& git -C $repositoryRoot archive --format=zip --output=$archivePath $resolvedCommit
if ($LASTEXITCODE -ne 0) {
    throw "git archive failed for $resolvedCommit."
}

Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [System.IO.Compression.ZipFile]::Open(
    $archivePath,
    [System.IO.Compression.ZipArchiveMode]::Update
)
try {
    $entry = $zip.CreateEntry(
        "GLASSBOX_RELEASE_COMMIT",
        [System.IO.Compression.CompressionLevel]::NoCompression
    )
    $entry.LastWriteTime = $commitTimestamp
    $stream = $entry.Open()
    try {
        $writer = [System.IO.StreamWriter]::new(
            $stream,
            [System.Text.UTF8Encoding]::new($false)
        )
        try {
            $writer.Write($resolvedCommit)
        }
        finally {
            $writer.Dispose()
        }
    }
    finally {
        $stream.Dispose()
    }
}
finally {
    $zip.Dispose()
}

Write-Output "Commit:  $resolvedCommit"
Write-Output "Archive: $archivePath"
Write-Output "Set app_release_ref to the exact commit above before planning or applying."
