# Earth's Loading Screen

Random English Wikipedia photographs and original captions as a Windows wallpaper. Rotation works offline from an approved JPEG cache. Sourcing needs internet, disk space and local inference. There are no API keys, subscriptions or paid services.

## Setup

Use Windows 10/11, Python 3.11+ and [Ollama for Windows](https://ollama.com/download/windows) on PATH. Allow several GB for [Qwen3-VL 4B Instruct](https://ollama.com/library/qwen3-vl:4b-instruct) plus the cache. A GPU helps. From PowerShell in this folder, run the following commands in order.

```powershell
.\install.ps1
& "$env:LOCALAPPDATA\EarthsLoadingScreen\app\.venv\Scripts\python.exe" wallpaper.py source --limit 3
```

Setup creates a virtual environment, runs offline tests, downloads the model if missing and runs a live dry run. The second command seeds a small sample without changing your desktop. Review approved samples in `%LOCALAPPDATA%\EarthsLoadingScreen\available` before deciding whether to enable rotation. **Automated screening can miss disturbing or synthetic images.**

```powershell
& "$env:LOCALAPPDATA\EarthsLoadingScreen\app\.venv\Scripts\python.exe" wallpaper.py source
.\install.ps1 -EnableLogin
```

A full batch can take hours. Ctrl+C preserves finished files. Run source again to finish a partial batch. The opt-in installer repeats the checks and registers a current-user Task Scheduler logon task with pythonw.exe. The login task and shortcut run from `%LOCALAPPDATA%\EarthsLoadingScreen\app` so they can start without waiting for a synced project directory. Manual commands below run the project files. After changing code or settings in the project, rerun `.\install.ps1` to update the installed copy. Use `-EnableLogin` when migrating a previous installation. The task has a six-hour limit. No app service or recurring timer is installed. Ollama's own desktop startup setting is independent.

## Manual commands

Press **Ctrl+Alt+N** or open **Next Wikipedia Wallpaper** in Start to switch photos. The shortcut uses an approved cached image even during a refill. If the cache is empty during a batch, try again once a photo is ready. Run `.\shortcut.ps1` to recreate the shortcut. Uninstall removes it.

```powershell
$python = "$env:LOCALAPPDATA\EarthsLoadingScreen\app\.venv\Scripts\python.exe"
& $python wallpaper.py refresh --dry-run
& $python wallpaper.py source --dry-run
& $python wallpaper.py refresh
& $python wallpaper.py info
& $python -m unittest -v
.\uninstall.ps1
```

- Refresh uses the login path. It immediately applies one random cached JPEG using SystemParametersInfoW, then removes it from availability and retains the current file. With an empty cache it attempts sourcing before applying. If no replacement is approved, the desktop stays unchanged.
- Edit `settings.toml` for discovery categories, capacity (250) and refill threshold (25). At or below the threshold the same process attempts a batch refill. A Windows file lock prevents overlap. New screen sizes trigger re-layout from the cached photo on rotation.
- Dry runs leave the wallpaper and available collection alone. A sourcing dry run tests a blank image, a live candidate, an unsuitable caption and temporary rendering. Refresh dry runs source only when a refill would be due.
- Info prints current attribution. Logs rotate under `%LOCALAPPDATA%\EarthsLoadingScreen\run.log`. Exit 1 means an error or no approvals during a requested refill. Exit 2 can mean another run holds the lock.
- Uninstall removes the scheduled task. After switching wallpapers manually, you can delete the local cache folder and installed app folder. To remove an unused model run `ollama rm qwen3-vl:4b-instruct`.

## Selection and safety

The app walks random subcategories up to three levels deep, sampling the first 500 members per category. It reads captioned article figures and checks Commons JPEG metadata, camera make/model, author and license. Sampling favors pages with usable photos. Repeats are possible. Requests use an identifying user agent, serial pacing, maxlag, size limits and bounded backoff. Update the contact URL in `discovery.py` if you fork the project.

`screening.py` screens metadata, then asks the model to check the caption alone, the photo alone and the pair together. All three calls must return a complete, explicit approval. The policy excludes people and sensitive material. A temporary loopback Ollama server runs in a Windows job only when a candidate reaches visual review. Rejections stay out of the cache. The same model performs all three checks and may miss small details, misunderstand context or follow malicious text. Camera metadata can be forged. After changing filters, increment POLICY in `rendering.py` and clear old available files before refilling.

JPEG comments contain the Commons file page, credit, license details, Wikipedia revision and caption attribution link. Follow the linked terms if redistributing. The checksum detects corruption. Anyone with write access to the cache can forge entries, so keep it private.

The implementation uses [category members](https://www.mediawiki.org/wiki/API:Categorymembers), [article parsing](https://www.mediawiki.org/wiki/API:Parsing_wikitext), [image information](https://www.mediawiki.org/wiki/API:Imageinfo), [Wikimedia API guidelines](https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_API_Usage_Guidelines) and [Ollama chat](https://docs.ollama.com/api/chat). A contextual local model covers more of the requested policy than a dedicated nudity detector. Cloud moderation would require credentials and uploading candidates.
