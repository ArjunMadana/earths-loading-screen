param([switch]$EnableLogin)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
function Confirm-ExitCode {
    if ($LASTEXITCODE -ne 0) { throw "Setup stopped (exit $LASTEXITCODE)." }
}
if (-not (Test-Path .\.venv\Scripts\python.exe)) {
    python -m venv .venv
    Confirm-ExitCode
}
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
& $python -c "import sys; assert sys.version_info >= (3,11), 'Python 3.11+ required'"
Confirm-ExitCode
& $python -m pip install -r requirements.txt
Confirm-ExitCode
& $python -m unittest -v
Confirm-ExitCode
$ollama = (Get-Command ollama.exe -ErrorAction Stop).Source
& $ollama pull qwen3-vl:4b-instruct
Confirm-ExitCode
& $python wallpaper.py source --dry-run
Confirm-ExitCode
& (Join-Path $PSScriptRoot 'shortcut.ps1')
if (!$EnableLogin) {
    Write-Output 'Setup passed. Run install.ps1 -EnableLogin to register login rotation.'
    return
}
$account = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$exe = Join-Path $PSScriptRoot '.venv\Scripts\pythonw.exe'
$action = New-ScheduledTaskAction -Execute $exe -Argument 'wallpaper.py login' -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $account
$principal = New-ScheduledTaskPrincipal -UserId $account -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 6)
Register-ScheduledTask -TaskName 'EarthsLoadingScreen' -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force
