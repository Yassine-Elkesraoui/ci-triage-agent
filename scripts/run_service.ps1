<#
.SYNOPSIS
    Start the phase C webhook service on 127.0.0.1:8080 from the repo's virtual environment.

.DESCRIPTION
    DRY_RUN=1 by default: the service prints each comment and posts nothing. With -Post it runs with DRY_RUN=0 and
    posts with GITHUB_WRITE_TOKEN.

    It refuses to start unless GITHUB_TOKEN, GITHUB_WRITE_TOKEN, GITHUB_WEBHOOK_SECRET and GEMINI_API_KEY are all
    set. It prints only True/False for each, never a value.

    Expose it for a demo with:  cloudflared tunnel --url http://127.0.0.1:8080
    (see docs/c2a-service.md for the webhook's settings on GitHub).

.EXAMPLE
    .\scripts\run_service.ps1          # dry run
    .\scripts\run_service.ps1 -Post    # posts comments
#>
param(
    [switch]$Post
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$python = Join-Path $repo '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    Write-Host "No virtual environment at $python. Create it and run: pip install -e `".[agent,llm,service]`""
    exit 1
}

$required = 'GITHUB_TOKEN', 'GITHUB_WRITE_TOKEN', 'GITHUB_WEBHOOK_SECRET', 'GEMINI_API_KEY'
$missing = @()
foreach ($name in $required) {
    $set = -not [string]::IsNullOrEmpty([Environment]::GetEnvironmentVariable($name))
    Write-Host "$name set: $set"
    if (-not $set) { $missing += $name }
}
if ($missing.Count -gt 0) {
    Write-Host "Refusing to start: not set: $($missing -join ', ')"
    exit 1
}

$env:DRY_RUN = if ($Post) { '0' } else { '1' }
$env:PYTHONUTF8 = '1'
Write-Host "DRY_RUN=$($env:DRY_RUN) ($(if ($Post) { 'posting comments' } else { 'printing comments, posting nothing' }))"
Write-Host "Listening on http://127.0.0.1:8080 (POST /webhook, GET /health). Ctrl+C stops it."

Push-Location $repo
try {
    & $python -m ci_triage.service --port 8080
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
