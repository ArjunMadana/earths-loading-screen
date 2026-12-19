param([switch]$EnableLogin)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
function Confirm-ExitCode {
    if ($LASTEXITCODE -ne 0) { throw "Setup stopped (exit $LASTEXITCODE)." }
}
# Keep the entire login path independent of a synced development folder.
$runtime = Join-Path $env:LOCALAPPDATA 'EarthsLoadingScreen\app'
$python = Join-Path $runtime '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    python -m venv (Join-Path $runtime '.venv')
    Confirm-ExitCode
}
& $python -c "import sys; assert sys.version_info >= (3,11), 'Python 3.11+ required'"
Confirm-ExitCode
& $python -m pip install -r requirements.txt
Confirm-ExitCode
& $python -m unittest -v
Confirm-ExitCode
$ollama = (Get-Command ollama.exe -ErrorAction Stop).Source
$models = if ($env:OLLAMA_MODELS) { $env:OLLAMA_MODELS } else { Join-Path $HOME '.ollama\models' }
if (-not (Test-Path -LiteralPath (Join-Path $models 'manifests\registry.ollama.ai\library\qwen3-vl\4b-instruct'))) {
    & $ollama pull qwen3-vl:4b-instruct
    Confirm-ExitCode
}
& $python wallpaper.py source --dry-run
Confirm-ExitCode
foreach ($file in 'wallpaper.py','rendering.py','discovery.py','screening.py','settings.toml') {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $file) -Destination $runtime -Force
}
& (Join-Path $PSScriptRoot 'shortcut.ps1')
if (!$EnableLogin) {
    Write-Output 'Setup passed. Run install.ps1 -EnableLogin to register login rotation.'
    return
}
$account = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$exe = Join-Path $runtime '.venv\Scripts\pythonw.exe'
$action = New-ScheduledTaskAction -Execute $exe -Argument 'wallpaper.py login' -WorkingDirectory $runtime
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $account
$principal = New-ScheduledTaskPrincipal -UserId $account -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 6)
Register-ScheduledTask -TaskName 'EarthsLoadingScreen' -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force
