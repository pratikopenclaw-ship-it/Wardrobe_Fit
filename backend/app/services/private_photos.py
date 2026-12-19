"""FORK: body and face photos. Kept apart from the garment photos, which have signed links."""

import uuid
from pathlib import Path

from PIL import Image, ImageOps

from app.config import get_settings
from app.services.image_service import ALLOWED_EXTENSIONS, ORIGINAL, ImageService, _flatten_to_rgb
from app.utils.errors import CodedValueError

MAX_PX = 1600


def _folder(user_id: uuid.UUID) -> Path:
    return Path(get_settings().private_storage_path) / str(user_id)


def photo_path(user_id: uuid.UUID, name: str) -> Path:
    return _folder(user_id) / Path(name).name


def store_photo(user_id: uuid.UUID, kind: str, data: bytes, filename: str) -> str:
    """Re-encodes the pixels alone, so the location and all other metadata are gone."""
    extension = Path(filename).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise CodedValueError(f"Unsupported file type: {extension}", code="UNSUPPORTED_IMAGE_TYPE")
    opened = ImageService()._open_bounded(data, extension)
    upright = _flatten_to_rgb(ImageOps.exif_transpose(opened))
    upright.thumbnail((MAX_PX, MAX_PX), Image.Resampling.LANCZOS)
    # Pasted into a new image, because Pillow copies some metadata (XMP, comments) along on save.
    clean = Image.new("RGB", upright.size)
    clean.paste(upright)

    folder = _folder(user_id)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    name = f"{kind}-{uuid.uuid4().hex}.jpg"
    path = folder / name
    path.touch(mode=0o600)
    clean.save(path, format="JPEG", quality=ORIGINAL.quality)
    return name


def delete_photo(user_id: uuid.UUID, name: str | None) -> None:
    if name:
        photo_path(user_id, name).unlink(missing_ok=True)
