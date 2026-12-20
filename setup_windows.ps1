# One-time setup of the PC-side checks (Gigatron, Tehnomanija, Game Centar).
# Run it from this folder in PowerShell:   powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1

$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

Write-Host "1/5 Checking Python and Git..." -ForegroundColor Cyan
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    Write-Host "  Git was not found. Install it (winget install -e --id Git.Git), reopen PowerShell, run this again." -ForegroundColor Red
    exit 1
}
# Playwright needs Python 3.10-3.13 (newer versions like 3.14 can't install it yet), so prefer 3.12 via the py launcher.
$py = $null
foreach ($v in @("3.12", "3.13", "3.11")) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py "-$v" --version *> $null
        if ($LASTEXITCODE -eq 0) { $py = @("py", "-$v"); break }
    }
}
if (-not $py) {
    Write-Host "  Python 3.12 was not found. Install it (winget install -e --id Python.Python.3.12), reopen PowerShell, run this again." -ForegroundColor Red
    exit 1
}
& $py[0] $py[1] --version
git --version
function Check($what) { if ($LASTEXITCODE -ne 0) { Write-Host "  FAILED: $what (see the messages above)" -ForegroundColor Red; exit 1 } }

Write-Host "2/5 Installing the scraper (Python packages + Chromium, ~150 MB)..." -ForegroundColor Cyan
if (Test-Path ".venv") {
    & ".\.venv\Scripts\python.exe" -c "import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,13) else 1)" 2>$null
    if ($LASTEXITCODE -ne 0) { Write-Host "  Removing old .venv (wrong Python version)"; Remove-Item -Recurse -Force ".venv" }
}
if (-not (Test-Path ".venv")) { & $py[0] $py[1] -m venv .venv; Check "creating .venv" }
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
& ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt --quiet; Check "installing Python packages"
& ".\.venv\Scripts\python.exe" -m playwright install chromium; Check "downloading Chromium"

Write-Host "3/5 Alert settings (.env)..." -ForegroundColor Cyan
if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "  Notepad will open. Fill in the same Gmail values you saved as GitHub secrets, save, and close it."
    Start-Process notepad.exe ".env" -Wait
} else {
    Write-Host "  .env already exists, keeping it."
}

Write-Host "4/5 Test run (a GitHub sign-in window may open the first time it pushes)..." -ForegroundColor Cyan
& ".\run_local.ps1"
Write-Host "  Log: $PSScriptRoot\logs\run-local.log"

Write-Host "5/5 Scheduling a check every 5 minutes..." -ForegroundColor Cyan
$action = New-ScheduledTaskAction -Execute "wscript.exe" -Argument "`"$PSScriptRoot\run_hidden.vbs`"" -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) -RepetitionInterval (New-TimeSpan -Minutes 5) -RandomDelay (New-TimeSpan -Seconds 60)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 8) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName "PS5 stock tracker" -Action $action -Trigger $trigger -Settings $settings `
    -Description "Checks PS5 stock at Gigatron, Tehnomanija and Game Centar and pushes the results to GitHub." -Force | Out-Null

Write-Host ""
Write-Host "Done. The task 'PS5 stock tracker' runs every 5 minutes while you are logged in." -ForegroundColor Green
Write-Host "To stop it:  Unregister-ScheduledTask -TaskName 'PS5 stock tracker'"
