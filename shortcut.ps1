$ErrorActionPreference = 'Stop'
$path = Join-Path ([Environment]::GetFolderPath('Programs')) 'Next Wikipedia Wallpaper.lnk'
$runtime = Join-Path $env:LOCALAPPDATA 'EarthsLoadingScreen\app'
$exe = (Resolve-Path -LiteralPath (Join-Path $runtime '.venv\Scripts\pythonw.exe')).Path
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut($path)
$link.TargetPath = $exe
$link.WorkingDirectory = $runtime
$link.Arguments = 'wallpaper.py refresh'
$link.Description = 'Switch to the next approved Wikipedia photo'
$link.Hotkey = 'CTRL+ALT+N'
$link.Save()
$saved = $shell.CreateShortcut($path)
if ($saved.Hotkey -notin 'CTRL+ALT+N','ALT+CTRL+N' -or $saved.TargetPath -ne $exe -or
    $saved.Arguments -ne 'wallpaper.py refresh' -or $saved.WorkingDirectory -ne $runtime) {
    throw 'Windows shortcut verification failed.'
}
Write-Output "Next wallpaper shortcut saved with $($saved.Hotkey)"
