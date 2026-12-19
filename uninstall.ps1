$ErrorActionPreference = 'Stop'
$shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) 'Next Wikipedia Wallpaper.lnk'
if (Test-Path -LiteralPath $shortcut) {
    $link = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcut)
    if ($link.WorkingDirectory -eq $PSScriptRoot -and $link.Arguments -eq 'wallpaper.py refresh') {
        Remove-Item -LiteralPath $shortcut
    }
}
$task = Get-ScheduledTask -TaskName 'EarthsLoadingScreen' -TaskPath '\' -ErrorAction SilentlyContinue
if ($task) {
    if ($task.State -eq 'Running') { Stop-ScheduledTask -InputObject $task }
    Unregister-ScheduledTask -InputObject $task -Confirm:$false
}
Write-Output 'Login rotation disabled. Current wallpaper, cache, virtual environment and shared Ollama model retained.'
