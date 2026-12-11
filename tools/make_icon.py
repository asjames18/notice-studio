"""Draws app/notice.ico and app/ui/notice.png (two speech bubbles on a gradient tile). Run: python tools/make_icon.py"""
import os
from PIL import Image, ImageDraw, ImageFont
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = 1024


def tile():
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    grad = Image.new("RGBA", (S, S))
    px = grad.load()
    a, b = (99, 102, 241), (34, 211, 238)
    for y in range(S):
        for x in range(S):
            t = (x + y) / (2 * S - 2)
            px[x, y] = (int(a[0] + (b[0] - a[0]) * t), int(a[1] + (b[1] - a[1]) * t), int(a[2] + (b[2] - a[2]) * t), 255)
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, S - 1, S - 1), radius=int(S * 0.22), fill=255)
    im.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(im)
    # English bubble (white, upper left) and Spanish bubble (warm, lower right)
    d.rounded_rectangle((150, 190, 650, 540), radius=90, fill=(255, 255, 255, 255))
    d.polygon([(230, 520), (230, 650), (350, 535)], fill=(255, 255, 255, 255))
    d.rounded_rectangle((380, 440, 880, 790), radius=90, fill=(255, 224, 205, 255))
    d.polygon([(790, 770), (790, 900), (670, 785)], fill=(255, 224, 205, 255))
    try:
        f = ImageFont.truetype("DejaVuSans-Bold.ttf", 190)
    except OSError:
        f = ImageFont.load_default()
    d.text((400, 365), "EN", font=f, fill=(79, 70, 229, 255), anchor="mm")
    d.text((630, 615), "ES", font=f, fill=(234, 88, 12, 255), anchor="mm")
    return im


im = tile()
im.resize((256, 256), Image.LANCZOS).save(os.path.join(ROOT, "app", "ui", "notice.png"))
im.resize((64, 64), Image.LANCZOS).save(os.path.join(ROOT, "app", "ui", "favicon.png"))
im.resize((256, 256), Image.LANCZOS).save(os.path.join(ROOT, "app", "notice.ico"), sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("icons written")
