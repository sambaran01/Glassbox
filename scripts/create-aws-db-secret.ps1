[CmdletBinding()]
param(
    [Parameter()]
    [string]$Region = "ap-south-2",

    [Parameter()]
    [ValidatePattern('^\d{12}$')]
    [string]$ExpectedAccountId = "876982715945",

    [Parameter()]
    [ValidatePattern('^/[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)*$')]
    [string]$Name = "/glassbox-demo/postgres-password"
)

$ErrorActionPreference = "Stop"
$aws = Get-Command aws -ErrorAction SilentlyContinue
if (-not $aws) {
    throw "Install AWS CLI v2 and configure an AWS identity before creating the SSM parameter."
}

$accountOutput = & aws sts get-caller-identity --no-cli-pager --region $Region --query "Account" --output text
if ($LASTEXITCODE -ne 0) {
    throw "Could not verify the active AWS account. No parameter was changed."
}
$activeAccountId = ([string]$accountOutput).Trim()
if ($activeAccountId -ne $ExpectedAccountId) {
    throw "Active AWS account '$activeAccountId' does not match expected account '$ExpectedAccountId'. No parameter was changed."
}

$existingOutput = & aws ssm describe-parameters --no-cli-pager --region $Region `
    --parameter-filters "Key=Name,Option=Equals,Values=$Name" `
    --query "Parameters[0].Name" --output text
if ($LASTEXITCODE -ne 0) {
    throw "Could not verify whether the SSM parameter exists. No parameter was changed."
}
$existingName = ([string]$existingOutput).Trim()
if ($existingName -and $existingName -ne "None") {
    throw "SSM parameter '$Name' already exists in $Region. Refusing to overwrite it."
}

$bytes = [byte[]]::new(32)
$password = $null
$tempDirectory = $null

try {
    [System.Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
    $password = [Convert]::ToHexString($bytes).ToLowerInvariant()
    $tempDirectory = Join-Path $env:TEMP ("glassbox-secret-" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $tempDirectory | Out-Null

    $identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
    $acl = [System.Security.AccessControl.DirectorySecurity]::new()
    $acl.SetAccessRuleProtection($true, $false)
    $rule = [System.Security.AccessControl.FileSystemAccessRule]::new(
        $identity,
        [System.Security.AccessControl.FileSystemRights]::FullControl,
        [System.Security.AccessControl.InheritanceFlags]::ContainerInherit -bor [System.Security.AccessControl.InheritanceFlags]::ObjectInherit,
        [System.Security.AccessControl.PropagationFlags]::None,
        [System.Security.AccessControl.AccessControlType]::Allow
    )
    $acl.AddAccessRule($rule)
    Set-Acl -LiteralPath $tempDirectory -AclObject $acl

    $requestPath = Join-Path $tempDirectory "put-parameter.json"
    $request = @{
        Name      = $Name
        Type      = "SecureString"
        Tier      = "Standard"
        KeyId     = "alias/aws/ssm"
        Overwrite = $false
        Value     = $password
    } | ConvertTo-Json -Compress
    [System.IO.File]::WriteAllText($requestPath, $request, [System.Text.UTF8Encoding]::new($false))

    & aws ssm put-parameter --no-cli-pager --region $Region --cli-input-json "file://$requestPath" --query "Name" --output text
    if ($LASTEXITCODE -ne 0) {
        throw "AWS Systems Manager rejected the SecureString parameter request."
    }
    Write-Output "Created SSM SecureString '$Name' in $Region. The value is not written to Terraform state."
}
finally {
    if ($tempDirectory) {
        Remove-Item -LiteralPath $tempDirectory -Recurse -Force -ErrorAction SilentlyContinue
    }
    [Array]::Clear($bytes, 0, $bytes.Length)
    $password = $null
}
