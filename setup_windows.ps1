# One-time setup of the PC-side checks (Gigatron, Tehnomanija, Game Centar).
# Run it from this folder in PowerShell:   powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1

$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

Write-Host "1/5 Checking Python and Git..." -ForegroundColor Cyan
foreach ($cmd in @("python", "git")) {
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) {
        Write-Host "  '$cmd' was not found. Install it first (see the README), then run this again." -ForegroundColor Red
        exit 1
    }
}
python --version
git --version

Write-Host "2/5 Installing the scraper (Python packages + Chromium, ~150 MB)..." -ForegroundColor Cyan
if (-not (Test-Path ".venv")) { python -m venv .venv }
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
& ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt --quiet
& ".\.venv\Scripts\python.exe" -m playwright install chromium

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
