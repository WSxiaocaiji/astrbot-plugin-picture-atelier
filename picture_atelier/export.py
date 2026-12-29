"""把出好的图裁成能直接上传的规格（QQ 名片封面等）。只依赖 Pillow。"""
from __future__ import annotations

import io
from pathlib import Path


def _img(src: Path):
    from PIL import Image

    return Image.open(src).convert("RGB")


def _lanczos():
    from PIL import Image

    return Image.LANCZOS


def _fit_quality(img, target_kb):
    lo, hi = target_kb
    prev = None
    for q in (96, 94, 92, 90, 88, 86, 84, 82, 80, 76, 72):
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=q, optimize=True, subsampling=1)
        data = buf.getvalue()
        kb = len(data) / 1024.0
        if lo <= kb <= hi:
            return q, data, kb
        if kb < lo and prev is not None:
            return prev
        prev = (q, data, kb)
    return prev


def export_cover(src: Path, dst: Path, ratio: float = 3.0, max_width: int = 1620,
                 anchor: float = 0.12, target_kb=(300, 700)) -> dict:
    """从 src 里取一条 ratio:1 的横条，缩到 max_width，存成 jpg（体积落在 target_kb 内）。"""
    img = _img(src)
    W, H = img.size
    band_h = int(round(W / max(1.0, float(ratio))))
    if band_h >= H:
        band_h = H
        band_w = min(W, int(round(H * float(ratio))))
        box = (0, 0, band_w, band_h)
    else:
        top = int(round((H - band_h) * max(0.0, min(1.0, float(anchor)))))
        box = (0, top, W, top + band_h)
    crop = img.crop(box)
    if crop.width > max_width:
        new_h = int(round(crop.height * max_width / float(crop.width)))
        crop = crop.resize((max_width, new_h), _lanczos())
    q, data, kb = _fit_quality(crop, target_kb)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(data)
    return {"path": str(dst), "width": crop.width, "height": crop.height,
            "quality": q, "kb": round(kb, 1),
            "source": {"width": W, "height": H, "box": list(box)}}


def export_scaled(src: Path, dst: Path, max_width: int = 1920, max_kb: int = 900) -> dict:
    """等比缩到 max_width 以内并转 jpg。"""
    img = _img(src)
    W, H = img.size
    if W > max_width:
        img = img.resize((max_width, int(round(H * max_width / float(W)))), _lanczos())
    for q in (94, 92, 90, 88, 86, 84, 80):
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=q, optimize=True, subsampling=1)
        data = buf.getvalue()
        if len(data) / 1024.0 <= max_kb or q == 80:
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(data)
            return {"path": str(dst), "width": img.width, "height": img.height,
                    "quality": q, "kb": round(len(data) / 1024.0, 1)}
    return {}
