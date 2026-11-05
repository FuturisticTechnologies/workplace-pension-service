[CmdletBinding()]
param(
    [switch]$SkipFrontend
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $projectRoot

function Invoke-Checked {
    param(
        [Parameter(Mandatory = $true)][string]$Command,
        [Parameter(Mandatory = $true)][string[]]$Arguments
    )

    & $Command @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Command $($Arguments -join ' ') failed with exit code $LASTEXITCODE"
    }
}

Write-Host "Checking Docker and Compose configuration..."
Invoke-Checked "docker" @("info")
Invoke-Checked "docker" @("compose", "config", "--quiet")

Write-Host "Running the PostgreSQL-backed backend verification gate..."
Invoke-Checked "docker" @(
    "compose", "run", "--rm", "--build", "backend", "sh", "-c",
    "alembic upgrade head && pip check && python -m compileall -q app tests && ruff check app tests && mypy app && pytest -q"
)

if (-not $SkipFrontend) {
    Write-Host "Running the frontend verification gate..."
    Push-Location (Join-Path $projectRoot "frontend")
    try {
        Invoke-Checked "npm" @("ci")
        Invoke-Checked "npm" @("test", "--", "--watch=false", "--browsers=ChromeHeadlessNoSandbox")
        Invoke-Checked "npm" @("run", "lint")
        Invoke-Checked "npm" @("run", "build", "--", "--configuration", "production")
    }
    finally {
        Pop-Location
    }
}

Write-Host "Release verification completed successfully."
