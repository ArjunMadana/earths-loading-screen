import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import uuid

from PIL import Image, ImageDraw, ImageFont, ImageOps

POLICY = 1


def layout(photo, caption, size):
    width, height = size
    unit = max(14, round(min(width, height) / 56))
    font = ImageFont.truetype(str(Path(os.environ["WINDIR"]) / "Fonts/arial.ttf"), unit)
    pad = round(unit * .45)
    max_width = int(width * .76)
    photo = ImageOps.contain(photo, (max_width, int(height * .68)), Image.Resampling.LANCZOS)
    lines = []
    line = ""
    for word in caption.split():
        if font.getlength(word) > photo.width:
            raise ValueError("Caption too wide")
        trial = (line + " " + word).strip()
        if font.getlength(trial) > photo.width:
            lines.append(line)
            line = word
        else:
            line = trial
    lines.append(line)
    step = round(unit * 1.32)
    total = photo.height + 3 * pad + step * len(lines)
    if total > height * .9:
        raise ValueError("Caption too long")
    canvas = Image.new("RGB", size, "#ffffff")
    draw = ImageDraw.Draw(canvas)
    x, y = (width - photo.width) // 2, (height - total) // 2
    draw.rectangle((x-pad, y, x+photo.width+pad, y+total), "#f8f9fa", "#a2a9b1")
    y += pad
    box = (x, y, x + photo.width, y + photo.height)
    draw.rectangle((x-1, y-1, box[2], box[3]), outline="#c8ccd1")
    canvas.paste(photo, box)
    for n, line in enumerate(lines):
        draw.text((x, box[3]+pad+n*step), line, font=font, fill="#202122")
    return canvas, box


def publish(folder, photo, metadata, size):
    canvas, box = layout(photo, metadata["caption"], size)
    buf = BytesIO()
    canvas.save(buf, "JPEG", quality=93, subsampling=0, optimize=True)
    jpeg = buf.getvalue()
    credit = json.dumps(dict(metadata, box=box, policy=POLICY), ensure_ascii=False).encode()
    comment = hashlib.sha256(credit + jpeg).digest() + credit
    if len(comment) > 65000:
        raise ValueError("Credit too long")
    # One JPEG comment keeps attribution and approval with the image through moves.
    target = folder / (uuid.uuid4().hex + ".jpg")
    tmp = folder / "building.tmp"
    tmp.write_bytes(jpeg[:2] + b"\xff\xfe" + (len(comment)+2).to_bytes(2, "big")
                    + comment + jpeg[2:])
    tmp.replace(target)
    return target


def read(path):
    data = path.read_bytes()
    end = int.from_bytes(data[4:6], "big") + 4
    jpeg = data[:2] + data[end:]
    if (data[:4] != b"\xff\xd8\xff\xfe" or end < 39
            or hashlib.sha256(data[38:end] + jpeg).digest() != data[6:38]):
        raise ValueError("Invalid cache entry")
    meta = json.loads(data[38:end])
    if meta["policy"] != POLICY:
        raise ValueError("Outdated policy")
    with Image.open(BytesIO(jpeg), formats=["JPEG"]) as image:
        return image.copy(), meta
