import json
import random
import time
from functools import lru_cache
from io import BytesIO
from urllib.parse import unquote

import requests
from bs4 import BeautifulSoup
from PIL import Image, ImageOps

from screening import clean

API = "https://{}.org/w/api.php"
AGENT = "EarthsLoadingScreen/1.0 (https://github.com/ArjunMadana/earths-loading-screen)"
LIMIT = 12_000_000


def figures(html):
    soup = BeautifulSoup(html, "html.parser")
    for figure in soup.select("figure, div.thumb"):
        img = figure.find("img")
        cap = figure.select_one("figcaption, .thumbcaption")
        if not img or not cap:
            continue
        for ref in cap.select("sup.reference, .mw-editsection, .magnify, style, script"):
            ref.decompose()
        caption = " ".join(cap.get_text().split())
        src = img.get("src", "")
        if src.removeprefix("https:").startswith(("//upload.wikimedia.org/wikipedia/commons/thumb/",
                                              "//thumb.wikimedia.org/wikipedia/commons/thumb/")):
            name = unquote(src.split("/")[-2])
            if (name.lower().endswith((".jpg", ".jpeg")) and "|" not in name
                    and 8 <= len(caption) <= 300 and clean(name) and clean(caption)):
                yield name, caption


def details(info):
    meta = info["extmetadata"]
    camera = {item["name"]: item["value"] for item in info.get("metadata", [])
              if item["name"] in ("Make", "Model", "Software")}
    if not camera.get("Make") or not camera.get("Model") or not clean(str(camera)):
        return None
    def field(key):
        value = str(meta.get(key, {}).get("value") or "")
        return BeautifulSoup(value, "html.parser").get_text(" ", strip=True) if "<" in value else value.strip()

    author, license_name = field("Artist"), field("LicenseShortName")
    if (not author or author.lower().startswith("unknown") or not license_name
            or not field("Categories") or not clean(" ".join(field(k) for k in meta))
            or info["mime"] != "image/jpeg" or min(info["width"], info["height"]) < 600):
        return None
    return dict(author=author, license=license_name, license_url=field("LicenseUrl"),
                credit=field("Credit"), source=info["descriptionurl"], original=info["url"])


class Wiki:
    def __init__(self, session):
        self.session = session
        self.session.headers.update({"User-Agent": AGENT})
        self.next_request = 0

    def get(self, url, **params):
        for attempt in range(2):
            time.sleep(max(0, self.next_request - time.monotonic()))
            self.next_request = time.monotonic() + 1.5
            with self.session.get(url, params=params, stream=True, timeout=(6, 20),
                                  allow_redirects=False) as response:
                if response.status_code in (429, 503):
                    delay = response.headers.get("Retry-After", "10")
                    if not delay.isdigit() or int(delay) > 60 or attempt:
                        raise RuntimeError("Wikimedia backoff")
                    time.sleep(max(5, int(delay)))
                    continue
                response.raise_for_status()
                if response.status_code != 200:
                    raise ValueError("Unexpected redirect")
                data = bytearray()
                start = time.monotonic()
                for chunk in response.iter_content(65536):
                    data.extend(chunk)
                    if len(data) > LIMIT or time.monotonic() - start > 60:
                        return None
                if not params:
                    return data
                result = json.loads(data)
                if "error" not in result:
                    return result
                if result["error"]["code"] in ("maxlag", "ratelimited"):
                    time.sleep(10)
                    continue
                return None
        raise RuntimeError("API unavailable")

    def api(self, site="en.wikipedia", action="query", **params):
        return self.get(API.format(site), action=action, format="json", formatversion=2,
                        maxlag=5, **params) or {}

    @lru_cache(maxsize=128)
    def members(self, category):
        result = self.api(list="categorymembers", cmtitle=category, cmtype="page|subcat",
                          cmnamespace="0|14", cmlimit=500)
        return [row for row in result.get("query", {}).get("categorymembers", [])
                if clean(row["title"])]

    def candidates(self, roots):
        category = "Category:" + random.choice(roots)
        for depth in range(4):
            rows = self.members(category)
            subs = [row for row in rows if row["ns"] == 14]
            pages = [row for row in rows if row["ns"] == 0]
            if subs and depth < 3 and (not pages or random.random() < .72):
                category = random.choice(subs)["title"]
                continue
            if not pages:
                return
            page = random.choice(pages)
            break
        parsed = self.api(action="parse", pageid=page["pageid"], prop="text|revid",
                          disableeditsection=1).get("parse")
        if not parsed or not clean(parsed["title"]):
            return
        photos = list(figures(parsed["text"]))
        random.shuffle(photos)
        for name, caption in photos[:4]:
            result = self.api("commons.wikimedia", prop="imageinfo", titles="File:" + name,
                              iiprop="url|size|mime|extmetadata|metadata", iiurlwidth=1920,
                              iiextmetadatalanguage="en")
            for file in result.get("query", {}).get("pages", []):
                for info in file.get("imageinfo", []):
                    credit = details(info)
                    if not credit:
                        continue
                    url = info.get("thumburl", info["url"]) if info["width"] > 1920 else info["url"]
                    if not url.startswith(("https://upload.wikimedia.org/wikipedia/commons/",
                                           "https://thumb.wikimedia.org/wikipedia/commons/")):
                        continue
                    data = self.get(url)
                    if not data:
                        continue
                    try:
                        with Image.open(BytesIO(data), formats=["JPEG"]) as original:
                            if original.width * original.height > 24_000_000 or min(original.size) < 480:
                                continue
                            image = ImageOps.exif_transpose(original).convert("RGB")
                    except (OSError, Image.DecompressionBombError, ValueError):
                        continue
                    yield image, dict(credit, caption=caption, file=name, article=parsed["title"],
                        revision=f"https://en.wikipedia.org/w/index.php?oldid={parsed['revid']}",
                        caption_license="https://creativecommons.org/licenses/by-sa/4.0/",
                        changes="Resized and framed on a neutral background")
