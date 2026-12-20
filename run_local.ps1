# Runs one stock check for the stores marked "runner: local" in config/stores.yaml
# (Gigatron, Tehnomanija, Game Centar), then pushes the results to GitHub.
# Task Scheduler calls this every 5 minutes (see setup_windows.ps1).

$ErrorActionPreference = "Continue"
Set-Location -Path $PSScriptRoot

$logDir = Join-Path $PSScriptRoot "logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log = Join-Path $logDir "run-local.log"
if ((Test-Path $log) -and ((Get-Item $log).Length -gt 2MB)) { Move-Item $log "$log.old" -Force }
Start-Transcript -Path $log -Append | Out-Null

try {
    Write-Host "=== $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') local check ==="

    # Secrets (Gmail / Telegram) come from .env, which is never uploaded to GitHub.
    if (Test-Path ".env") {
        Get-Content ".env" | ForEach-Object {
            if ($_ -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$') {
                [Environment]::SetEnvironmentVariable($matches[1], $matches[2].Trim('"'), "Process")
            }
        }
    }
    $env:PYTHONUTF8 = "1"
    $env:PYTHONIOENCODING = "utf-8"

    git pull --rebase --autostash --quiet

    & ".\.venv\Scripts\python.exe" "scraper\scrape.py" --runner local
    if ($LASTEXITCODE -ne 0) { Write-Host "Scraper exited with code $LASTEXITCODE" }

    git add data/latest-local.json data/history-local.json data/state-local.json
    git diff --cached --quiet
    if ($LASTEXITCODE -ne 0) {
        git commit --quiet -m "data: local stock update $(Get-Date -Format 'yyyy-MM-dd HH:mm')"
        for ($i = 0; $i -lt 3; $i++) {
            git push --quiet
            if ($LASTEXITCODE -eq 0) { Write-Host "Pushed to GitHub"; break }
            Start-Sleep -Seconds 5
            git pull --rebase --autostash --quiet
        }
    } else {
        Write-Host "No data changes"
    }
}
finally {
    Stop-Transcript | Out-Null
}
