[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [ValidatePattern('^i-[0-9a-f]{8,17}$')]
    [string]$InstanceId,
    [string]$Region = "ap-south-2",
    [string]$ExpectedAccountId = "876982715945",
    [string]$AwsExecutable
)

$ErrorActionPreference = "Stop"

if (-not $AwsExecutable) {
    $awsCommand = Get-Command aws.exe -ErrorAction SilentlyContinue
    if (-not $awsCommand) {
        $awsCommand = Get-Command aws -ErrorAction SilentlyContinue
    }
    if (-not $awsCommand) {
        throw "AWS CLI was not found. Pass -AwsExecutable with the full path to aws.exe."
    }
    $AwsExecutable = $awsCommand.Source
}
if (-not (Test-Path -LiteralPath $AwsExecutable -PathType Leaf)) {
    throw "AWS CLI executable not found: $AwsExecutable"
}
if ($Region -ne "ap-south-2") {
    throw "This recovery helper is restricted to ap-south-2."
}

$identityText = & $AwsExecutable sts get-caller-identity --region $Region --output json
if ($LASTEXITCODE -ne 0) {
    throw "AWS identity verification failed with exit code $LASTEXITCODE."
}
$identity = ($identityText -join "`n") | ConvertFrom-Json
if ($identity.Account -ne $ExpectedAccountId) {
    throw "Expected AWS account $ExpectedAccountId, found $($identity.Account). No SSM command was sent."
}

$instanceText = & $AwsExecutable ec2 describe-instances --region $Region --instance-ids $InstanceId `
    --filters "Name=tag:Project,Values=Glassbox" `
    --query "Reservations[0].Instances[0].[State.Name,Tags[?Key=='Name'].Value|[0]]" --output text
if ($LASTEXITCODE -ne 0) {
    throw "Could not verify the Glassbox EC2 instance. No SSM command was sent."
}
$instanceFields = ([string]$instanceText).Trim() -split "`t"
if ($instanceFields.Count -lt 2 -or $instanceFields[0] -ne "running" -or $instanceFields[1] -ne "glassbox-demo-host") {
    throw "Target is not a running EC2 instance tagged Project=Glassbox and Name=glassbox-demo-host. No SSM command was sent."
}
$managedInstance = & $AwsExecutable ssm describe-instance-information --region $Region `
    --filters "Key=InstanceIds,Values=$InstanceId" `
    --query "InstanceInformationList[0].PingStatus" --output text
if ($LASTEXITCODE -ne 0 -or $managedInstance.Trim() -ne "Online") {
    throw "Target is not confirmed online in Systems Manager. No command was sent."
}

$repositoryRoot = Split-Path -Parent $PSScriptRoot
$recoveryScriptPath = Join-Path $PSScriptRoot "recover-aws-bootstrap.sh"
$signingKeyPath = Join-Path $repositoryRoot "infra/terraform/aws/templates/aws-cli-signing-key.asc"
$recoveryScript = [System.IO.File]::ReadAllText($recoveryScriptPath)
$signingKey = [System.IO.File]::ReadAllBytes($signingKeyPath)
$signingKeyBase64 = [Convert]::ToBase64String($signingKey)
$recoveryScript = $recoveryScript.Replace("__AWS_CLI_SIGNING_KEY_BASE64__", $signingKeyBase64)
if ($recoveryScript.Contains("__AWS_CLI_SIGNING_KEY_BASE64__")) {
    throw "Could not render the AWS CLI signing key into the recovery payload."
}
$payload = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($recoveryScript))
$remoteCommand = "printf '%s' '$payload' | base64 --decode | bash"
$parameters = @{ commands = @($remoteCommand) } | ConvertTo-Json -Compress -Depth 3

Write-Host "Target account: $($identity.Account)"
Write-Host "Target region:  $Region"
Write-Host "Target instance: $InstanceId"
Write-Host "This sends a targeted SSM repair. It does not run cloud-init, read either SecureString, or format the data volume."
Write-Host "If the data volume is blank or has an unexpected filesystem, the remote script stops without formatting it."
$confirmation = Read-Host "Type RECOVER $InstanceId to continue"
if ($confirmation -cne "RECOVER $InstanceId") {
    throw "Recovery was not confirmed; no SSM command was sent."
}

$commandId = & $AwsExecutable ssm send-command --region $Region --instance-ids $InstanceId `
    --document-name AWS-RunShellScript --comment "Targeted Glassbox bootstrap recovery" `
    --parameters $parameters --query "Command.CommandId" --output text
if ($LASTEXITCODE -ne 0 -or -not $commandId) {
    throw "SSM command submission failed with exit code $LASTEXITCODE."
}
$commandId = $commandId.Trim()
Write-Host "SSM command ID: $commandId"

$deadline = (Get-Date).AddMinutes(65)
while ((Get-Date) -lt $deadline) {
    Start-Sleep -Seconds 5
    $invocationText = & $AwsExecutable ssm get-command-invocation --region $Region `
        --command-id $commandId --instance-id $InstanceId --output json 2>$null
    if ($LASTEXITCODE -ne 0) {
        continue
    }
    $invocation = ($invocationText -join "`n") | ConvertFrom-Json
    if ($invocation.Status -in @("Pending", "InProgress", "Delayed", "Cancelling")) {
        continue
    }
    if ($invocation.Status -eq "Success") {
        Write-Host "Recovery command succeeded. No command output containing runtime settings was printed."
        exit 0
    }
    throw "Recovery command ended with status '$($invocation.Status)' (response code $($invocation.ResponseCode)). Use an SSM shell to inspect bootstrap/systemd logs without printing /run/glassbox/.env."
}

throw "Recovery command status was not received within 65 minutes. Command ID: $commandId"
