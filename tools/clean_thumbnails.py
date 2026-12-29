#!/usr/bin/env python3
"""去除车辆缩略图自带的半透明黑色阴影（保留透明底与车辆本体）。

阈值：alpha 1–179、RGB 最大 <90 且近中性（max-min<30）的暗色半透明像素判为阴影，置为全透明。
用法：python tools/clean_thumbnails.py [--dry]
"""
import pathlib, sys
import numpy as np
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parent.parent
DIRS = [(ROOT / "output" / "assets" / "car", 80, False),
        (ROOT / "output" / "assets" / "car" / "big", 82, False)]

def strip_shadow(im):
    a = np.array(im.convert("RGBA")).astype(np.int16)
    al = a[..., 3]
    mx = a[..., :3].max(axis=2)
    mn = a[..., :3].min(axis=2)
    mask = (al > 0) & (al < 180) & (mx < 90) & ((mx - mn) < 30)
    if mask.any():
        a[mask, 3] = 0
    return Image.fromarray(a.astype(np.uint8), "RGBA"), int(mask.sum())

def main():
    dry = "--dry" in sys.argv
    total_files = total_px = changed = 0
    for folder, q, _ in DIRS:
        for p in sorted(folder.glob("*.webp")):
            if p.stat().st_size == 0:
                continue
            try:
                im = Image.open(p)
                im.load()
            except Exception:
                continue
            if im.mode != "RGBA":
                im = im.convert("RGBA")
            cleaned, n = strip_shadow(im)
            total_files += 1
            total_px += n
            if n > 0:
                changed += 1
                if not dry:
                    cleaned.save(p, "WEBP", quality=q, method=6)
    print(f"files={total_files} changed={changed} removed_pixels={total_px} dry={dry}")

if __name__ == "__main__":
    main()
