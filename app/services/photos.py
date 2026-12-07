from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError


MAX_BYTES = 2 * 1024 * 1024
FORMATS = {"JPEG", "PNG", "WEBP"}


def profile_photo(upload):
    data = upload.stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("La fotografía supera los 2 MB.")
    try:
        with Image.open(BytesIO(data), formats=sorted(FORMATS)) as source:
            width, height = source.size
            if max(width, height) > 4096 or width * height > 12000000 or getattr(source, "is_animated", False):
                raise ValueError("Usa una imagen estática de hasta 4096 píxeles por lado y 12 megapíxeles.")
            source.load()
            avatar = ImageOps.fit(ImageOps.exif_transpose(source).convert("RGB"), (256, 256),
                                  method=Image.Resampling.LANCZOS)
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError) as exc:
        raise ValueError("Usa una imagen JPEG, PNG o WebP válida.") from exc
    clean = Image.new("RGB", (256, 256))
    clean.paste(avatar)
    output = BytesIO()
    clean.save(output, format="JPEG", quality=88)
    return output.getvalue()

