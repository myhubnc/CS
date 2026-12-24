"""Animated graphics drawn over footage: stars, stacked words, boarding passes,
departure boards, photo cards and stickers. render.py asks for one frame at a time."""
import math, random, string, subprocess
from functools import lru_cache
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1920
SAFE = 900  # widest graphic
ROOT = Path(__file__).parent


@lru_cache(None)
def fontfile(name):
    """A file in fonts/, or an installed font by name."""
    if (ROOT / "fonts" / name).is_file():
        return str(ROOT / "fonts" / name)
    return subprocess.run(["fc-match", "-f", "%{file}", name], check=True, capture_output=True, text=True).stdout


@lru_cache(None)
def font(name, size):
    return ImageFont.truetype(fontfile(name), size)


def fit(text, name, size, width):
    """The font, shrunk if needed so text fits width."""
    length = font(name, size).getlength(text)
    return font(name, size if length <= width else int(size * width / length))


def pop(t, start=0.0, length=0.35):
    """0 before start, then grows to 1 with a small bounce."""
    x = (t - start) / length
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    return 1 + 2.7 * (x - 1) ** 3 + 1.7 * (x - 1) ** 2


def paste(frame, art, x, y, scale=1.0, angle=0.0):
    """Place art centered on x, y."""
    if scale <= 0.02:
        return
    if scale != 1:
        art = art.resize((max(1, round(art.width * scale)), max(1, round(art.height * scale))), Image.LANCZOS)
    if angle:
        art = art.rotate(angle, expand=True, resample=Image.BICUBIC)
    left, top = round(x - art.width / 2), round(y - art.height / 2)
    if left >= W or top >= H or left + art.width <= 0 or top + art.height <= 0:
        return
    frame.alpha_composite(art, (max(0, left), max(0, top)), (max(0, -left), max(0, -top)))


@lru_cache(None)
def lettering(text, name, size, color, edge=None, edge_width=0, shadow=None, width=SAFE, tight=0):
    """Text as an image cropped to its ink, with an optional outline and hard shadow."""
    f = fit(text, name, size, width)
    pad = 60
    im = Image.new("RGBA", (int(f.getlength(text)) + pad * 4, int(f.size * 2) + pad * 2))
    d = ImageDraw.Draw(im)

    def write(dx, dy, fill, stroke):
        x = pad * 2 + dx
        if not tight:
            d.text((x, pad + dy), text, font=f, fill=fill, stroke_width=edge_width, stroke_fill=stroke)
            return
        for ch in text:
            d.text((x, pad + dy), ch, font=f, fill=fill, stroke_width=edge_width, stroke_fill=stroke)
            x += f.getlength(ch) - tight * f.size
    if shadow:
        off = max(5, f.size // 22)
        write(off, off, shadow, shadow)
    write(0, 0, color, edge or color)
    return im.crop(im.getbbox())


@lru_cache(None)
def star(size, color, points=5, inner=0.45):
    big = size * 4
    c, r = big / 2, big / 2 - 8
    pts = []
    for i in range(points * 2):
        a, rr = math.pi * i / points - math.pi / 2, r if i % 2 == 0 else r * inner
        pts.append((c + rr * math.cos(a), c + rr * math.sin(a)))
    im = Image.new("RGBA", (big, big))
    ImageDraw.Draw(im).polygon(pts, fill=color)
    return im.resize((size, size), Image.LANCZOS)


# ---- starry ----

def stars(frame, t, colors, seed, top, bottom, count=7, start=0.15, leave=1.0):
    rnd = random.Random(seed)
    for i in range(count):
        side = i % 2
        x = rnd.uniform(60, 260) if side else rnd.uniform(W - 260, W - 60)
        y = top + (bottom - top) * (i + rnd.random()) / count
        size, points = rnd.choice([70, 100, 140]), 4 if i % 3 == 2 else 5
        beat = 1 + 0.13 * math.sin(t * 7 + i * 2)
        paste(frame, star(size, colors[i % len(colors)], points, 0.3 if points == 4 else 0.48),
              x, y + 10 * math.sin(t * 2.4 + i), pop(t, start + i * 0.07) * beat * leave, 14 * math.sin(t * 2 + i))


TITLE_LEAVES = 2.1  # seconds; clears the way for whoever is walking up to the camera


def starry(frame, t, clip, title, c, seed):
    text = (clip.get("text") or "").strip()
    if title:
        words = title.split()
        lead, main = " ".join(words[:-1]), words[-1]
        y = H * 0.27
        leave = max(0.0, 1 - max(0.0, t - TITLE_LEAVES) / 0.2)
        stars(frame, t, c["stars"], seed, y - 260, y + 330, 9, leave=leave)
        if lead:
            paste(frame, lettering(lead, "GreatVibes-Regular.ttf", 210, c["script"], c["edge"], 7), W / 2 - 30, y - 70, pop(t, 0.05) * leave, 5)
        paste(frame, lettering(main.lower(), "Inter Display:style=Black Italic", 290, c["main"], None, 0, c["shadow"], tight=0.05),
              W / 2 + 20, y + 125, pop(t, 0.25) * leave, 3)
        if text:
            paste(frame, lettering(f"[ {text} ]", "Inter:style=Bold Italic", 46, "white", "black", 2), W / 2, y + 315, pop(t, 0.5) * leave)
    elif text:
        lines, row = [], ""
        for word in text.lower().split():  # short words share a line
            if row and len(row) + len(word) > 7:
                lines.append(row)
                row = word
            else:
                row = f"{row} {word}".strip()
        lines.append(row)
        size = min(290, int(860 / len(lines)))
        top = max(230, H * 0.28 - size * 0.86 * len(lines) / 2)
        stars(frame, t, c["stars"], seed, top - 60, top + size * 0.86 * len(lines) + 90, 6)
        for i, line in enumerate(lines):
            f = fit(line, "Inter Display:style=Black", size, 860)
            art = lettering(line, "Inter Display:style=Black", f.size, c["big"], None, 0, c["shadow"], tight=0.05)
            paste(frame, art, W / 2, top + (i + 0.5) * size * 0.86, pop(t, 0.08 + i * 0.13, 0.28))


# ---- passport ----

def tile(d, x, y, w, h, ch, back, ink, f):
    d.rounded_rectangle((x, y, x + w, y + h), 7, fill=back)
    d.text((x + w / 2, y + h / 2), ch, font=f, fill=ink, anchor="mm")
    d.line((x, y + h / 2, x + w, y + h / 2), fill=(0, 0, 0, 70), width=2)


def flip(ch, t, settle, rnd):
    if ch == " " or t >= settle:
        return ch
    return rnd.choice(string.ascii_uppercase)


def board(text, t, c):
    """Departure board. "LEFT | RIGHT" puts RIGHT in highlighted tiles."""
    rows = [[part.strip().upper() for part in line.split("|")] for line in text.split("\n") if line.strip()]
    if len(rows) == 1 and len(rows[0]) == 1:
        words, out = rows[0][0].split(), []
        for w in words:
            if out and len(out[-1]) + len(w) + 1 <= 13:
                out[-1] += " " + w
            else:
                out.append(w)
        rows = [[o] for o in out]
    if any(len(r) > 1 and len(r[0]) + len(r[1]) > 13 for r in rows):  # too wide for one line
        rows = [[p] for r in rows for p in r]
    cols = max(len(r[0]) + (len(r[1]) + 1 if len(r) > 1 else 0) for r in rows)
    w = min(70, (SAFE - 60) // max(cols, 9))
    h, gap = int(w * 1.32), 6
    width = w * max(cols, 9) + 60
    im = Image.new("RGBA", (width, 70 + len(rows) * (h + 14) + 16))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, im.width - 1, im.height - 1), 18, fill=c["board"])
    small, big = font("SpaceMono-Bold.ttf", 26), font("SpaceMono-Bold.ttf", int(w * 0.86))
    d.text((30, 20), "ARRIVALS", font=small, fill="white")
    d.text((width - 30, 20), "STATUS", font=small, fill="white", anchor="ra")
    for r, row in enumerate(rows):
        y = 64 + r * (h + 14)
        rnd = random.Random(int(t * 15) * 31 + r)
        for i, ch in enumerate(row[0]):
            hot = len(rows) > 1 and len(row) == 1 and r == len(rows) - 1
            tile(d, 30 + i * w, y, w - gap, h, flip(ch, t, 0.3 + r * 0.12 + i * 0.05, rnd),
                 c["hot"] if hot else c["tile"], c["ink"] if hot else "white", big)
        if len(row) > 1:
            x0 = width - 30 - len(row[1]) * w + gap
            for i, ch in enumerate(row[1]):
                tile(d, x0 + i * w, y, w - gap, h, flip(ch, t, 0.5 + r * 0.12 + i * 0.05, rnd), c["hot"], c["ink"], big)
    return im


def ticket(title, text, t, c):
    """Boarding pass whose title types itself on."""
    f = font("Inter Display:style=Bold", 78)
    lines, row = [], ""
    for word in title.split():
        if row and f.getlength(f"{row} {word}") > 620:
            lines.append(row)
            row = word
        else:
            row = f"{row} {word}".strip()
    lines.append(row)
    height = 250 + 86 * len(lines)
    im = Image.new("RGBA", (SAFE, height))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, SAFE - 1, height - 1), 26, fill=c["paper"])
    d.rounded_rectangle((720, 0, SAFE - 1, height - 1), 26, fill=c["hot"])
    d.rectangle((720, 0, 760, height), fill=c["hot"])
    for y in range(16, height, 26):
        d.line((720, y, 720, y + 12), fill=c["ink"], width=3)
    rnd, x = random.Random(7), 0
    y = 50
    while y < height - 50:
        bar = rnd.choice([4, 7, 11])
        d.rectangle((775, y, 850, min(y + bar, height - 50)), fill=c["ink"])
        y += bar + rnd.choice([4, 7])
    small = font("SpaceMono-Bold.ttf", 26)
    d.text((44, 34), "BOARDING PASS", font=small, fill=c["accent"])
    shown = int(max(0, t - 0.2) * 32)
    for i, line in enumerate(lines):
        d.text((44, 84 + i * 86), line[:max(0, shown)], font=f, fill=c["ink"])
        shown -= len(line)
    if text:
        d.text((44, height - 122), "DESTINATION", font=small, fill=c["accent"])
        d.text((44, height - 84), text.upper(), font=fit(text.upper(), "SpaceMono-Bold.ttf", 42, 640), fill=c["ink"])
    return im


def label(text, back, ink, size=46):
    f = fit(text, "SpaceMono-Bold.ttf", size, SAFE - 60)
    im = Image.new("RGBA", (int(f.getlength(text)) + 44, int(f.size * 1.7)))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, im.width, im.height), fill=back)
    d.rectangle((3, 3, im.width - 4, im.height - 4), outline=ink, width=4)
    d.text((im.width / 2, im.height / 2), text, font=f, fill=ink, anchor="mm")
    return im


def photo_card(picture, caption, c):
    pic = picture.convert("RGBA")
    im = Image.new("RGBA", (pic.width + 28, pic.height + 74), c["paper"])
    im.paste(pic, (14, 14))
    if caption:
        ImageDraw.Draw(im).text((im.width / 2, pic.height + 42), caption.upper(),
                                font=fit(caption.upper(), "SpaceMono-Bold.ttf", 30, pic.width), fill=c["ink"], anchor="mm")
    return im


def passport(frame, t, clip, title, c, photos):
    text = (clip.get("text") or "").strip()
    slide = (1 - min(1, pop(t, 0, 0.4))) * -700
    art = ticket(title, text, t, c) if title else board(text, t, c) if text else None
    bottom = 210
    if art:
        paste(frame, art, W / 2, 210 + art.height / 2 + slide)
        bottom += art.height
    for i, card in enumerate(photos):
        x = W * (i + 0.5) / len(photos) * 0.94 + W * 0.03
        come = 1 - min(1, pop(t, 0.35 + i * 0.16, 0.4))
        paste(frame, card, x + come * W, bottom + 60 + card.height / 2 + (i % 2) * 46, 1, [-5, 3, -2][i % 3])
    if clip.get("sticker"):
        paste(frame, label(clip["sticker"].upper(), c["sticker"], c["stickerInk"], 58), W * 0.5, H * 0.67,
              pop(t, 0.7, 0.25), -6)


def frame_at(t, clip, style, title, photos, seed):
    frame = Image.new("RGBA", (W, H))
    if style["graphics"] == "starry":
        starry(frame, t, clip, title, style["colors"], seed)
    else:
        passport(frame, t, clip, title, style["colors"], photos)
    return frame
