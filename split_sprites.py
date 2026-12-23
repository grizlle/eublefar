# split_sprites.py
import sys
from pathlib import Path
import numpy as np
from PIL import Image

SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("C4A6D130-4211-44A3-8E49-260345FF1B2E.PNG")
OUT = Path("sprites")
OUT.mkdir(exist_ok=True)

CURL_CANVAS = 256
PAD = 12
SCENE_W = 300
SPRITE_GAP = 25         # разрыв между спрайтом и подписью в верхней строке
SCENE_GAP = 50          # разрывы внутри сцены стола ~40 px, заголовок отстоит ~60 px
CELL_GAP = 8            # разрыв внутри клетки, по которому отделяем подпись
LABEL_RATIO = 0.15      # блоки слабее этой доли от главного считаем подписями/заголовками
MIN_BAND = 80           # полосы короче этого — заголовки и подписи
SEP_RATIO = 0.85        # линия-разделитель: непрерывный отрезок почти во всю ширину
ROWS = [("curl", 5), ("type", 4)]   # верхняя строка, нижняя строка


def runs(flags, min_gap, min_len):
    spans, start, last = [], None, None
    for i, f in enumerate(flags):
        if f:
            if start is None:
                start = i
            last = i
        elif start is not None and i - last > min_gap:
            if last - start + 1 >= min_len:
                spans.append((start, last + 1))
            start = None
    if start is not None and last - start + 1 >= min_len:
        spans.append((start, last + 1))
    return spans


def longest_run_per_row(mask):
    out = np.zeros(mask.shape[0], dtype=np.int32)
    for y in range(mask.shape[0]):
        best = cur = 0
        for v in mask[y]:
            cur = cur + 1 if v else 0
            if cur > best:
                best = cur
        out[y] = best
    return out


def split_row(profile, n):
    xs = np.nonzero(profile)[0]
    left, right = xs[0], xs[-1] + 1
    step = (right - left) / n
    bounds = [left]
    for k in range(1, n):
        guess = int(left + k * step)
        lo = max(bounds[-1] + 20, guess - 60)
        hi = min(right - 20, guess + 60)
        bounds.append(lo + int(np.argmin(profile[lo:hi])))
    bounds.append(right)
    return list(zip(bounds[:-1], bounds[1:]))


im = Image.open(SRC).convert("RGBA")
arr = np.asarray(im).astype(np.float32)
rgb, a = arr[..., :3], arr[..., 3]

if (a < 250).mean() > 0.2:
    alpha = a / 255.0
    color = rgb
else:
    dark = 255.0 - rgb.min(axis=2)
    alpha = np.clip((dark - 6) / 60.0, 0, 1)
    safe = np.maximum(alpha, 1e-3)[..., None]
    color = np.clip((rgb - 255.0) / safe + 255.0, 0, 255)

alpha8 = (alpha * 255).astype(np.uint8)
color8 = color.astype(np.uint8)
H, W = alpha8.shape
content = alpha8 > 10

# 1. Линия-разделитель: строка, где непрерывный отрезок почти во всю ширину
longest = longest_run_per_row(content)
sep_rows = longest >= SEP_RATIO * W
seps = runs(sep_rows, min_gap=1, min_len=1)
print(f"Линии-разделители: {seps}")
if not seps:
    raise SystemExit("Линия-разделитель не найдена. Пришли вывод, поправим SEP_RATIO.")
sep0, sep1 = seps[0]

# 2. Верхняя строка — выше линии, нижняя — ниже неё
top_bands = [(b0, b1) for b0, b1 in runs(content[:sep0].any(axis=1), SPRITE_GAP, MIN_BAND)]
bot_bands = [(sep1 + b0, sep1 + b1) for b0, b1 in runs(content[sep1:].any(axis=1), SCENE_GAP, MIN_BAND)]
print(f"Верхние полосы: {top_bands}")
print(f"Нижние полосы: {bot_bands}")
if not top_bands or not bot_bands:
    raise SystemExit("Не найдены полосы спрайтов. Пришли вывод.")

# Если полос несколько, берём самую заполненную
top = max(top_bands, key=lambda b: content[b[0]:b[1]].sum())
bot = max(bot_bands, key=lambda b: content[b[0]:b[1]].sum())
bands = [top, bot]
print(f"Используем полосы: {bands}")

groups = {}
for (y0, y1), (prefix, n) in zip(bands, ROWS):
    band = content[y0:y1]
    crops = []
    for x0, x1 in split_row(band.sum(axis=0), n):
        cell = band[:, x0:x1]
        blocks = runs(cell.any(axis=1), min_gap=CELL_GAP, min_len=5)
        sums = [cell[b0:b1].sum() for b0, b1 in blocks]
        top_sum = max(sums)
        keep = [b for b, s in zip(blocks, sums) if s >= LABEL_RATIO * top_sum]
        by0, by1 = keep[0][0], keep[-1][1]
        sub = cell[by0:by1]
        ys, xs = np.nonzero(sub)
        ya, yb = y0 + by0 + ys.min(), y0 + by0 + ys.max() + 1
        xa, xb = x0 + xs.min(), x0 + xs.max() + 1
        crops.append(np.dstack([color8[ya:yb, xa:xb], alpha8[ya:yb, xa:xb]]).astype(np.uint8))
    groups[prefix] = crops
    print(f"{prefix}: кадров {len(crops)}")

# curl: одна шкала, низ по нижней линии, квадрат 256
curl = groups["curl"]
mw = max(c.shape[1] for c in curl)
mh = max(c.shape[0] for c in curl)
s = (CURL_CANVAS - 2 * PAD) / max(mw, mh)
for k, c in enumerate(curl, 1):
    h, w = c.shape[:2]
    sp = Image.fromarray(c, "RGBA").resize((max(1, round(w * s)), max(1, round(h * s))), Image.LANCZOS)
    canvas = Image.new("RGBA", (CURL_CANVAS, CURL_CANVAS), (0, 0, 0, 0))
    canvas.paste(sp, ((CURL_CANVAS - sp.width) // 2, CURL_CANVAS - PAD - sp.height), sp)
    canvas.save(OUT / f"curl_{k:02d}.png")

# type: сцены, одна шкала ширины, общий холст, выравнивание по низу
typ = groups["type"]
mw = max(c.shape[1] for c in typ)
s = SCENE_W / mw
scaled = [Image.fromarray(c, "RGBA").resize((round(c.shape[1] * s), round(c.shape[0] * s)),
                                            Image.LANCZOS) for c in typ]
CH = max(i.height for i in scaled)
for k, sp in enumerate(scaled, 1):
    canvas = Image.new("RGBA", (SCENE_W, CH), (0, 0, 0, 0))
    canvas.paste(sp, ((SCENE_W - sp.width) // 2, CH - sp.height), sp)
    canvas.save(OUT / f"type_{k:02d}.png")

print(f"Готово: curl 256x256, type {SCENE_W}x{CH}")