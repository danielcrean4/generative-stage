"""A contact sheet of at most 16 tiles (4 x 4), one per finished job: its sheet or first picture, labelled with the job
id and status. Needs Pillow (the tool's .venv-tools has it); without it no sheet is made and the caller gets None."""
from pathlib import Path

MAX_TILES = 16
TILE = 256
LABEL = 22
COLOURS = {'accepted': (40, 140, 70), 'rejected': (190, 120, 30), 'error': (180, 50, 50)}


def make_sheets(results, out_stem):
    """Write out_stem-1.png, -2.png ... each holding up to MAX_TILES results; the list of paths written."""
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return []
    paths = []
    for n, start in enumerate(range(0, len(results), MAX_TILES), 1):
        chunk = results[start:start + MAX_TILES]
        cols = min(4, len(chunk))
        rows = (len(chunk) + cols - 1) // cols
        sheet = Image.new('RGB', (cols * TILE, rows * (TILE + LABEL)), (24, 24, 28))
        draw = ImageDraw.Draw(sheet)
        for i, r in enumerate(chunk):
            x, y = (i % cols) * TILE, (i // cols) * (TILE + LABEL)
            picture = next((p for p in [r.get('sheet'), *r.get('outputs', [])]
                            if p and Path(p).suffix.lower() in ('.png', '.jpg', '.jpeg') and Path(p).is_file()), None)
            if picture:
                try:
                    img = Image.open(picture).convert('RGB')
                    img.thumbnail((TILE, TILE))
                    sheet.paste(img, (x + (TILE - img.width) // 2, y + LABEL + (TILE - img.height) // 2))
                except OSError:
                    pass
            draw.rectangle([x, y, x + TILE - 1, y + LABEL - 1], fill=COLOURS.get(r['status'], (90, 90, 90)))
            draw.text((x + 4, y + 5), f'{r["id"]} {r["status"]}'[:40], fill=(255, 255, 255))
        path = Path(f'{out_stem}-{n}.png')
        path.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(path)
        paths.append(str(path))
    return paths
