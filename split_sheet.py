import sys
from pathlib import Path
import numpy as np
from PIL import Image

SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("1797789256312_image.png")
OUT_DIR = Path("sprites")
OUT_DIR.mkdir(exist_ok=True)

CANVAS = 256
PAD = 12
ALPHA_MIN = 128          # прозрачнее этого считаем фоном
SEARCH = 60              # насколько далеко искать пустое место у границы кадров

ROW_NAMES = [
    [f"walk_{i:02d}" for i in range(1, 9)],
    ["idle_01", "idle_02", "idle_03", "blink_01", "blink_02", "turnstand_01"],
    [f"run_{i:02d}" for i in range(1, 9)],
    [f"jump_{i:02d}" for i in range(1, 9)],
    [f"turn_{i:02d}" for i in range(1, 9)],
]


def runs(flags, min_gap, min_len):
    """Непрерывные отрезки True, разделённые промежутками больше min_gap."""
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


def split_row(profile, n):
    """Делит строку на n кадров: границы ставятся в самых пустых столбцах."""
    xs = np.nonzero(profile)[0]
    left, right = xs[0], xs[-1] + 1
    step = (right - left) / n
    bounds = [left]
    for k in range(1, n):
        guess = int(left + k * step)
        lo = max(bounds[-1] + 20, guess - SEARCH)
        hi = min(right - 20, guess + SEARCH)
        window = profile[lo:hi]
        bounds.append(lo + int(np.argmin(window)))
    bounds.append(right)
    return list(zip(bounds[:-1], bounds[1:]))


arr = np.asarray(Image.open(SRC).convert("RGBA"))
H, W = arr.shape[:2]
print(f"Размер изображения: {W}x{H}")

rgb = arr[..., :3]
alpha = arr[..., 3]
content = alpha > ALPHA_MIN
content[content.sum(axis=1) > 0.8 * W] = False     # горизонтальные линии

rows = runs(content.any(axis=1), min_gap=20, min_len=40)
print(f"Найдены строки (y0, y1): {rows}")
if len(rows) != len(ROW_NAMES):
    raise SystemExit(f"Строк: {len(rows)}, ожидалось {len(ROW_NAMES)}.")

crops = []
for (y0, y1), names in zip(rows, ROW_NAMES):
    band = content[y0:y1]
    profile = band.sum(axis=0)
    cells = split_row(profile, len(names))
    print(f"Строка y={y0}..{y1}: кадров {len(cells)}, ожидалось {len(names)}")

    for (x0, x1), name in zip(cells, names):
        cell = content[y0:y1, x0:x1]
        # Ящерица крупнее подписи: берём блок по строкам с наибольшим числом пикселей
        blocks = runs(cell.any(axis=1), min_gap=3, min_len=10)
        sy0, sy1 = max(blocks, key=lambda b: cell[b[0]:b[1]].sum())
        ry0, ry1 = y0 + sy0, y0 + sy1

        mask = content[ry0:ry1, x0:x1]
        ys, xs = np.nonzero(mask)
        by0, by1 = ys.min(), ys.max() + 1
        bx0, bx1 = xs.min(), xs.max() + 1

        rgba = np.dstack([rgb[ry0:ry1, x0:x1], alpha[ry0:ry1, x0:x1]])
        crops.append((name, rgba[by0:by1, bx0:bx1].astype(np.uint8)))

max_w = max(b.shape[1] for _, b in crops)
max_h = max(b.shape[0] for _, b in crops)
scale = min((CANVAS - 2 * PAD) / max_w, (CANVAS - 2 * PAD) / max_h)

for name, box in crops:
    h, w = box.shape[:2]
    sprite = Image.fromarray(box, "RGBA").resize(
        (round(w * scale), round(h * scale)), Image.LANCZOS)
    canvas = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
    canvas.paste(sprite, ((CANVAS - sprite.width) // 2,
                          CANVAS - PAD - sprite.height), sprite)
    canvas.save(OUT_DIR / f"{name}.png")

print(f"Готово: {len(crops)} кадров в {OUT_DIR}/")