[CmdletBinding()]
param(
    [Parameter()]
    [string]$BaseUrl = "http://127.0.0.1:4173",

    [Parameter()]
    [int]$TimeoutSeconds = 10
)

$ErrorActionPreference = "Stop"
$base = $BaseUrl.TrimEnd("/")

function Get-StatusCode([string]$Uri) {
    try {
        $response = Invoke-WebRequest -Uri $Uri -TimeoutSec $TimeoutSeconds -UseBasicParsing
        return [int]$response.StatusCode
    }
    catch {
        if ($_.Exception.Response) {
            return [int]$_.Exception.Response.StatusCode
        }
        throw
    }
}

$webStatus = Get-StatusCode "$base/healthz"
if ($webStatus -ne 200) {
    throw "Frontend health endpoint returned HTTP $webStatus."
}

$ready = Invoke-RestMethod -Uri "$base/api/v1/ready" -TimeoutSec $TimeoutSeconds
if ($ready.status -ne "ready" -or $ready.queue -ne "postgresql") {
    throw "API readiness was not PostgreSQL-backed and ready: $($ready | ConvertTo-Json -Compress)"
}

$health = Invoke-RestMethod -Uri "$base/api/v1/health" -TimeoutSec $TimeoutSeconds
if ($health.status -ne "ok") {
    throw "API health endpoint returned an unexpected response: $($health | ConvertTo-Json -Compress)"
}

Write-Output "PASS frontend /healthz: HTTP $webStatus"
Write-Output "PASS API /api/v1/ready: status=$($ready.status), queue=$($ready.queue)"
Write-Output "PASS API /api/v1/health: status=$($health.status)"
Write-Output "These endpoint checks do not exercise upload, EDA, training, or artifact workflows."
