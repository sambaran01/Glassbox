[CmdletBinding()]
param(
    [Parameter()]
    [string]$Region = "ap-south-2",

    [Parameter()]
    [ValidatePattern('^\d{12}$')]
    [string]$ExpectedAccountId = "876982715945",

    [Parameter()]
    [ValidatePattern('^/[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)*$')]
    [string]$Name = "/glassbox-demo/caddy-users",

    [Parameter()]
    [switch]$ReplaceExisting
)

$ErrorActionPreference = "Stop"
$aws = Get-Command aws -ErrorAction SilentlyContinue
if (-not $aws) { throw "AWS CLI v2 is required. No parameter was changed." }
$docker = Get-Command docker -ErrorAction SilentlyContinue
if (-not $docker) { throw "Docker is required to hash invite passwords with the pinned Caddy image. No parameter was changed." }

$image = "caddy:2.11.7-alpine@sha256:24ec7b05bc532c7bb57f727030c5056e257ff7138b4b50460306819ff79362bd"
$identityOutput = & $aws.Source sts get-caller-identity --region $Region --no-cli-pager --query Account --output text
if ($LASTEXITCODE -ne 0) { throw "AWS identity verification failed. No parameter was changed." }
$accountId = ([string]$identityOutput).Trim()
if ($accountId -ne $ExpectedAccountId) {
    throw "Active AWS account '$accountId' does not match expected account '$ExpectedAccountId'. No parameter was changed."
}

$metadataOutput = & $aws.Source ssm describe-parameters --region $Region --no-cli-pager `
    --parameter-filters "Key=Name,Option=Equals,Values=$Name" `
    --query "Parameters[0].[Name,Type,KeyId]" --output text
if ($LASTEXITCODE -ne 0) { throw "Could not inspect parameter metadata. No parameter was changed." }
$metadata = ([string]$metadataOutput).Trim()
$metadataFields = $metadata -split "\s+"
$parameterExists = $metadataFields.Count -gt 0 -and $metadataFields[0] -eq $Name
if ($parameterExists) {
    if ($metadataFields.Count -lt 3 -or $metadataFields[1] -ne "SecureString" -or $metadataFields[2] -ne "alias/aws/ssm") {
        throw "Existing parameter metadata does not match the expected SecureString key. It was not read or changed."
    }
    if (-not $ReplaceExisting) {
        throw "SSM parameter '$Name' already exists in $Region. Refusing to read or overwrite it."
    }
    $confirmation = Read-Host "Type REPLACE $Name to rotate the invite allowlist"
    if ($confirmation -cne "REPLACE $Name") { throw "Rotation was not confirmed. No parameter was changed." }
} elseif ($ReplaceExisting) {
    throw "-ReplaceExisting was specified but SSM parameter '$Name' is absent. No parameter was changed."
}

$users = [System.Collections.Generic.List[string]]::new()
while ($users.Count -lt 10) {
    $username = Read-Host "Invite username $($users.Count + 1) (blank to finish)"
    if ([string]::IsNullOrWhiteSpace($username)) { break }
    if ($username -notmatch '^[A-Za-z0-9][A-Za-z0-9_.-]{0,31}$') {
        throw "Username must be 1-32 ASCII letters, digits, dot, underscore, or hyphen."
    }
    if ($users.Where({ $_.Split(' ')[0] -ceq $username }).Count -gt 0) {
        throw "Duplicate invite username '$username'."
    }

    $securePassword = Read-Host "Password for $username" -AsSecureString
    if ($securePassword.Length -lt 14) {
        $securePassword.Dispose()
        throw "Invite passwords must contain at least 14 characters."
    }
    $passwordPointer = [IntPtr]::Zero
    $plainPassword = $null
    try {
        $passwordPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($securePassword)
        $plainPassword = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($passwordPointer)
        $hashOutput = ($plainPassword + "`n") | & $docker.Source run --rm -i --entrypoint caddy $image hash-password --algorithm bcrypt
        if ($LASTEXITCODE -ne 0) { throw "Caddy could not hash the invite password. No parameter was changed." }
        $passwordHash = ([string]($hashOutput -join "")).Trim()
        if ($passwordHash -notmatch '^\$2[aby]\$\d{2}\$[./A-Za-z0-9]{53}$') {
            throw "Pinned Caddy returned an invalid bcrypt hash. No parameter was changed."
        }
        $users.Add("$username $passwordHash")
    }
    finally {
        if ($passwordPointer -ne [IntPtr]::Zero) {
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($passwordPointer)
        }
        $plainPassword = $null
        $securePassword.Dispose()
    }
}

if ($users.Count -eq 0) { throw "At least one invite is required. No parameter was changed." }
$value = $users -join "`n"
if ([System.Text.Encoding]::UTF8.GetByteCount($value) -gt 4096) {
    throw "The Caddy invite allowlist exceeds the SSM Standard parameter size limit."
}

$tempDirectory = Join-Path $env:TEMP ("glassbox-demo-auth-" + [guid]::NewGuid().ToString("N"))
try {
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
        Overwrite = $ReplaceExisting.IsPresent
        Value     = $value
    } | ConvertTo-Json -Compress
    [System.IO.File]::WriteAllText($requestPath, $request, [System.Text.UTF8Encoding]::new($false))

    & $aws.Source ssm put-parameter --region $Region --no-cli-pager --cli-input-json "file://$requestPath" --query Name --output text | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "AWS Systems Manager rejected the SecureString request." }

    $verified = & $aws.Source ssm describe-parameters --region $Region --no-cli-pager `
        --parameter-filters "Key=Name,Option=Equals,Values=$Name" `
        --query "Parameters[0].[Name,Type,KeyId]" --output text
    if ($LASTEXITCODE -ne 0 -or -not $verified) { throw "The new SSM parameter metadata could not be verified." }
    $verifiedFields = ([string]$verified).Trim() -split "`t"
    if ($verifiedFields.Count -lt 3 -or $verifiedFields[0] -ne $Name -or $verifiedFields[1] -ne "SecureString" -or $verifiedFields[2] -ne "alias/aws/ssm") {
        throw "Created parameter metadata did not match the required SecureString configuration."
    }
    Write-Output "Created and verified SSM SecureString '$Name' in $Region for $($users.Count) invite(s). Values were not printed."
}
finally {
    if (Test-Path -LiteralPath $tempDirectory) {
        Remove-Item -LiteralPath $tempDirectory -Recurse -Force -ErrorAction SilentlyContinue
    }
    $value = $null
    $users.Clear()
}
