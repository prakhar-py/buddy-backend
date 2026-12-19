import io

from fastapi import (
    HTTPException,
)
from PIL import Image, ImageOps, UnidentifiedImageError


def jpeg(data):
    try:
        with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as raw:
            if raw.width * raw.height > 25_000_000:
                raise ValueError
            raw.thumbnail((1600, 1600))
            im = ImageOps.exif_transpose(raw).convert("RGB")
            for q in (88, 76, 64, 52, 40):
                out = io.BytesIO()
                im.save(out, format="JPEG", quality=q)
                if out.tell() <= 500_000:
                    return out.getvalue()
                im.thumbnail(
                    (max(400, int(im.width * 0.85)), max(400, int(im.height * 0.85)))
                )
    except (Image.DecompressionBombError, UnidentifiedImageError, ValueError, OSError):
        pass
    raise HTTPException(422, "Upload a smaller JPEG, PNG or WebP crop.")
