[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$repositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$terraformDirectory = Join-Path $repositoryRoot "infra\terraform\aws"
$variableFile = Join-Path $terraformDirectory "terraform.tfvars"
$planFile = Join-Path $terraformDirectory "deploy.tfplan"

function Invoke-Terraform {
    param([Parameter(Mandatory)][string[]]$Arguments)
    & terraform @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "terraform $($Arguments -join ' ') failed with exit code $LASTEXITCODE."
    }
}

if (-not (Test-Path -LiteralPath $variableFile -PathType Leaf)) {
    throw "Missing $variableFile. Create it from terraform.tfvars.example and set the deployment values."
}
$branch = (& git -C $repositoryRoot branch --show-current).Trim()
if ($LASTEXITCODE -ne 0 -or $branch -ne "main") {
    throw "Deploy only from local main; current branch is '$branch'."
}
$commit = (& git -C $repositoryRoot rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0 -or $commit -notmatch '^[0-9a-f]{40}$') {
    throw "Could not resolve HEAD to a full Git commit SHA."
}
$variables = [System.IO.File]::ReadAllText($variableFile)
$updatedVariables = [regex]::Replace(
    $variables,
    '(?m)^app_release_ref\s*=\s*"[0-9a-f]{40}"',
    ('app_release_ref = "' + $commit + '"')
)
if ($variables -eq $updatedVariables) {
    throw "Could not update app_release_ref in $variableFile. Check that it has a full 40-character SHA value."
}
[System.IO.File]::WriteAllText(
    $variableFile,
    $updatedVariables,
    [System.Text.UTF8Encoding]::new($false)
)

Write-Host "Packaging application commit $commit"
& (Join-Path $repositoryRoot "scripts\package-release.ps1") -Commit $commit
if ($LASTEXITCODE -ne 0) {
    throw "Release packaging failed."
}

Push-Location $terraformDirectory
try {
    Invoke-Terraform @("fmt", "-check", "-recursive")
    Invoke-Terraform @("init", "-input=false", "-lockfile=readonly")
    Invoke-Terraform @("validate")
    Invoke-Terraform @(
        "plan",
        "-input=false",
        "-var-file=terraform.tfvars",
        "-var=app_release_ref=$commit",
        "-out=deploy.tfplan"
    )
    Invoke-Terraform @("show", "deploy.tfplan")

    $confirmation = Read-Host "Review the plan above. Type APPLY to create or update AWS resources"
    if ($confirmation -cne "APPLY") {
        Write-Host "Deployment cancelled; the saved plan remains at $planFile"
        return
    }
    Invoke-Terraform @("apply", "-input=false", "deploy.tfplan")
    Invoke-Terraform @("output", "-raw", "public_url")
}
finally {
    Pop-Location
}
