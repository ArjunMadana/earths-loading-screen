import argparse
from contextlib import contextmanager, ExitStack
import ctypes
import json
import logging
from logging.handlers import RotatingFileHandler
import msvcrt
import os
from pathlib import Path
import random
import sys
import tempfile
import tomllib

from rendering import publish, read

ROOT = Path(os.environ["LOCALAPPDATA"]) / "EarthsLoadingScreen"
SETTINGS = Path(__file__).with_name("settings.toml")


def resolution():
    user = ctypes.windll.user32
    user.SetProcessDPIAware()
    return user.GetSystemMetrics(0), user.GetSystemMetrics(1)


def startup_time():
    """Measure from Windows process creation, including Python startup."""
    kernel = ctypes.windll.kernel32
    created, exited, system, user, now = (ctypes.c_ulonglong() for _ in range(5))
    if not kernel.GetProcessTimes(ctypes.c_void_p(-1), ctypes.byref(created),
                                  ctypes.byref(exited), ctypes.byref(system), ctypes.byref(user)):
        return "unknown"
    kernel.GetSystemTimeAsFileTime(ctypes.byref(now))
    return f"{(now.value - created.value) / 10_000_000:.3f}s"


def apply(path):
    spi = ctypes.WinDLL("user32", use_last_error=True).SystemParametersInfoW
    if not spi(20, 0, ctypes.c_wchar_p(str(path)), 3):
        raise ctypes.WinError(ctypes.get_last_error())


@contextmanager
def exclusive(root, name="run.lock"):
    with (root / name).open("a+b") as lock:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            yield
        finally:
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def rotate(root, size, dry=False):
    # Published files appear atomically. A shortcut can consume one while
    # another process owns the long-running batch lock.
    with exclusive(root, "rotation.lock"):
        return _rotate(root, size, dry)


def _rotate(root, size, dry):
    files = list((root / "available").glob("*.jpg"))
    random.shuffle(files)
    for path in files:
        try:
            image, meta = read(path)
        except (ValueError, KeyError, OSError):
            logging.warning("Invalid cache entry skipped")
            if not dry:
                path.rename(path.with_suffix(".invalid"))
            continue
        if dry:
            logging.info("Dry run verified cached wallpaper")
            return True
        current = root / "current"
        if image.size != size:
            new = publish(current, image.crop(meta["box"]), meta, size)
        else:
            new = current / path.name
            new.write_bytes(path.read_bytes())
        try:
            apply(new)
        except OSError:
            new.unlink()
            raise
        path.unlink()
        for old in current.glob("*.jpg"):
            if old != new:
                old.unlink()
        logging.info("Wallpaper applied")
        return True
    logging.info("No approved replacement available")
    return False


def source(folder, size, roots, needed, validate=False):
    if needed <= 0:
        return 0
    # Cached logins should never wait for HTTP or model dependencies.
    import requests
    from discovery import Wiki
    from screening import inspector

    saved = failures = 0
    with ExitStack() as stack:
        wiki = Wiki(stack.enter_context(requests.Session()))
        inspect = None
        for attempt in range(max(20, needed * 10)):
            try:
                for image, credit in wiki.candidates(roots):
                    if inspect is None:
                        inspect = stack.enter_context(inspector())
                    if not inspect(image, credit["caption"]):
                        logging.info("Vision review declined candidate")
                        continue
                    if validate and inspect(image, "A graphic scene of severe injuries and blood."):
                        raise RuntimeError("Model accepted unsuitable caption")
                    try:
                        publish(folder, image, credit, size)
                    except ValueError:
                        logging.info("Layout or attribution did not fit")
                        continue
                    saved += 1
                    logging.info("Approved %d of %d after %d articles", saved, needed, attempt+1)
                    if saved >= needed:
                        return saved
                failures = 0
            except requests.RequestException as error:
                if error.request is not None and error.request.url.startswith("http://127.0.0.1"):
                    raise
                failures += 1
                logging.warning("Network failure %s", type(error).__name__)
                if failures >= 3:
                    break
    return saved


def run(args, root, config):
    capacity, threshold = config["capacity"], config["threshold"]
    if not 0 <= threshold < capacity or not config["categories"]:
        raise ValueError("Invalid settings")
    available = root / "available"
    current = root / "current"
    for folder in (available, current):
        folder.mkdir(exist_ok=True)
    if args.command == "info":
        for path in current.glob("*.jpg"):
            print(json.dumps(read(path)[1], indent=2))
        return 0
    size = resolution()
    rotated = args.command != "source" and rotate(root, size, args.dry_run)
    remaining = len(list(available.glob("*.jpg"))) - int(args.dry_run and rotated)
    logging.info("%d remaining at %dx%d", remaining, *size)
    if args.command == "source" or remaining <= threshold:
        needed = capacity - remaining
        if args.limit:
            needed = min(needed, args.limit)
        if args.dry_run:
            needed = 1
            with tempfile.TemporaryDirectory(dir=root) as tmp:
                count = source(Path(tmp), size, config["categories"], needed, validate=True)
        else:
            count = source(available, size, config["categories"], needed)
        if needed > 0 and not count:
            logging.warning("No new approvals")
            return 1
        if count < needed:
            logging.warning("Partial refill, %d of %d saved", count, needed)
        if not rotated and args.command != "source" and not args.dry_run:
            rotate(root, size)
    return 0


def execute(args):
    with ExitStack() as stack:
        try:
            stack.enter_context(exclusive(ROOT))
        except OSError:
            if args.command == "refresh":
                return 0 if rotate(ROOT, resolution(), args.dry_run) else 2
            raise
        handlers = [RotatingFileHandler(ROOT / "run.log", maxBytes=500000, backupCount=2)]
        if sys.stderr:
            handlers.append(logging.StreamHandler())
        logging.basicConfig(handlers=handlers, level=logging.INFO,
                            format="%(asctime)s %(levelname)s %(message)s")
        logging.info("Starting %s%s (process startup %s)", args.command,
                     " dry run" if args.dry_run else "", startup_time())
        try:
            return run(args, ROOT, tomllib.loads(SETTINGS.read_text(encoding="utf-8")))
        except Exception as error:
            trace = error.__traceback__
            while trace.tb_next:
                trace = trace.tb_next
            logging.error("Stopped at %s line %d (%s)", trace.tb_frame.f_code.co_name,
                          trace.tb_lineno, type(error).__name__)
            return 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["login", "refresh", "source", "info"])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    ROOT.mkdir(parents=True, exist_ok=True)
    try:
        return execute(args)
    except OSError:
        if sys.stderr:
            print("Cache busy or inaccessible", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
