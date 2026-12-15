<#
.SYNOPSIS
Creates a private JMeter secrets file outside the repository, readable only by the current user.

.DESCRIPTION
With -WithCredentialsCsv, also creates <TestName>.credentials.csv (one username,password per row,
for multi-user tests) and adds its path to the secrets file as the credentials.csv property, so a
CSV Data Set Config can use ${__P(credentials.csv)} as its filename. Existing files are not overwritten.

.EXAMPLE
powershell -ExecutionPolicy Bypass -File New-SecretsFile.ps1 -TestName MyTest
.EXAMPLE
powershell -ExecutionPolicy Bypass -File New-SecretsFile.ps1 -TestName MyTest -WithCredentialsCsv
#>
param(
    [Parameter(Mandatory = $true)][ValidatePattern('^[A-Za-z0-9_.-]+$')][string]$TestName,
    [string]$Folder = (Join-Path $env:USERPROFILE '.jmeter-secrets'),
    [switch]$WithCredentialsCsv
)
$ErrorActionPreference = 'Stop'

$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
New-Item -ItemType Directory -Force -Path $Folder | Out-Null
# Remove inherited permissions and grant only the current user (plus SYSTEM for backup tools).
icacls $Folder /inheritance:r /grant:r "${user}:(OI)(CI)F" "*S-1-5-18:(OI)(CI)F" | Out-Null

$secretsTemplate = @'
# JMeter secrets for one test. Keep this file outside the repository; never commit it.
# Read each value in the JMX with ${__P(name)}, e.g. ${__P(app.password)}.
# Format: name=value, one per line. Escape backslashes as \\. Lines starting with # are comments.
# For many users with different passwords, use -WithCredentialsCsv (README "Multiple user accounts").
#
# Examples (remove the # and set real values):
# app.username=REPLACE_ME
# app.password=REPLACE_ME
# app.api_key=REPLACE_ME
'@

$credentialsTemplate = @'
username,password
REPLACE_ME_user1,REPLACE_ME
REPLACE_ME_user2,REPLACE_ME
REPLACE_ME_user3,REPLACE_ME
REPLACE_ME_user4,REPLACE_ME
REPLACE_ME_user5,REPLACE_ME
'@

function New-PrivateFile([string]$Content, [string]$Target) {
    if (Test-Path $Target) {
        Write-Host "Already exists, not changed: $Target"
    } else {
        # UTF-8 without BOM, so JMeter reads the first CSV column and property name cleanly.
        [IO.File]::WriteAllText($Target, ($Content -replace "`r?`n", "`r`n") + "`r`n")
        icacls $Target /inheritance:r /grant:r "${user}:F" "*S-1-5-18:F" | Out-Null
        Write-Host "Created: $Target"
    }
}

$file = Join-Path $Folder "$TestName.secrets.properties"
New-PrivateFile $secretsTemplate $file

if ($WithCredentialsCsv) {
    $csv = Join-Path $Folder "$TestName.credentials.csv"
    New-PrivateFile $credentialsTemplate $csv
    if (-not (Select-String -Path $file -Pattern '^\s*credentials\.csv\s*=' -Quiet)) {
        # Forward slashes avoid backslash escaping in the properties file and work in JMeter on Windows.
        [IO.File]::AppendAllText($file, "`r`n# Multi-user credentials (CSV Data Set Config filename: `${__P(credentials.csv)})`r`ncredentials.csv=$($csv -replace '\\', '/')`r`n")
        Write-Host "Added credentials.csv to: $file"
    }
}
Write-Host "Edit the file(s) to set real values in place of REPLACE_ME. Access is limited to $user."
