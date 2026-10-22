[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$repositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$terraformDirectory = Join-Path $repositoryRoot "infra\terraform\aws"
$variableFile = Join-Path $terraformDirectory "terraform.tfvars"
$planFile = Join-Path $terraformDirectory "destroy.tfplan"

function Invoke-Terraform {
    param([Parameter(Mandatory)][string[]]$Arguments)
    & terraform @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "terraform $($Arguments -join ' ') failed with exit code $LASTEXITCODE."
    }
}

if (-not (Test-Path -LiteralPath $variableFile -PathType Leaf)) {
    throw "Missing $variableFile. Destroy needs the same variable values used to create this stack."
}
if (-not (Test-Path -LiteralPath (Join-Path $terraformDirectory "terraform.tfstate") -PathType Leaf)) {
    throw "Local Terraform state was not found; refusing to destroy without the state for this stack."
}

Write-Warning "Destroy permanently deletes the Terraform-managed EC2 data volume, datasets, jobs, and artifacts. The separate PostgreSQL password SSM parameter is not managed by this stack."
Push-Location $terraformDirectory
try {
    Invoke-Terraform @("init", "-input=false", "-lockfile=readonly")
    Invoke-Terraform @(
        "plan",
        "-destroy",
        "-input=false",
        "-var-file=terraform.tfvars",
        "-out=destroy.tfplan"
    )
    Invoke-Terraform @("show", "destroy.tfplan")

    $confirmation = Read-Host "Review the destroy plan. Type DESTROY to permanently delete its listed resources"
    if ($confirmation -cne "DESTROY") {
        Write-Host "Destruction cancelled; the saved plan remains at $planFile"
        return
    }
    Invoke-Terraform @("apply", "-input=false", "destroy.tfplan")
    Write-Host "Destroy completed. Terraform state was retained for verification."
}
finally {
    Pop-Location
}
