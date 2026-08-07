# Runs worker.py in burst mode repeatedly, forever, with a short pause
# between drains. Intended to be launched by a Windows Scheduled Task
# (see docs/local-always-on-worker.md) so it restarts on login/reboot and
# survives terminal closes. Ctrl+C or stopping the scheduled task ends it.

$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot

while ($true) {
    & "$PSScriptRoot\.venv\Scripts\python.exe" "$PSScriptRoot\worker.py" *>> "$PSScriptRoot\worker-local.log"
    Start-Sleep -Seconds 5
}
