"""Read a current private photo variant and identify its image format."""
from io import BytesIO

from .image_adapter.contract import INPUT_TYPES


def input_mime(data):
    from PIL import Image
    try:
        with Image.open(BytesIO(data)) as image:
            mime = Image.MIME.get(image.format, "")
    except Exception:
        return ""
    return mime if mime in INPUT_TYPES else ""


def photo_variant_bytes(kind, card, variant="auto"):
    """An absent or unselected cutout falls back to the original."""
    from .cutouts import _state, cutout_on, owner, row_for
    from .storage import read_optional

    if variant == "original":
        return None
    own = owner(kind, card)
    row = row_for(*own) if own else None
    if row is None or _state(row, *own) != "done" or (variant == "auto" and not row.use_cutout):
        return None
    if not cutout_on(own[1].makerspace, own[0]):
        return None
    return read_optional(row.cutout_key)
