"""Decode an uploaded application file before the server writes its final key (decision 989).

The client's MIME claim and filename never admit a file: the bytes must decode as the declared type, within bounds,
and the hash that identifies the file in the answers is computed here from those bytes.
"""
import hashlib
from io import BytesIO
import warnings

from apps.makerspaces.models_application_files import MAX_BYTES, READY_MIMES

_PIL_FORMATS = {"image/jpeg": {"JPEG"}, "image/png": {"PNG"}, "image/webp": {"WEBP"}}


class FileRefused(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def inspect(data, *, declared_mime, expected_bytes):
    """-> {sha256, canonical_mime, actual_bytes}; raises FileRefused(code)."""
    if not isinstance(data, bytes) or not 0 < len(data) == expected_bytes <= MAX_BYTES:
        raise FileRefused("application_file_size_mismatch")
    if declared_mime not in READY_MIMES:
        raise FileRefused("application_file_type_unsupported")
    try:
        _pdf(data) if declared_mime == "application/pdf" else _image(data, declared_mime)
    except FileRefused:
        raise
    except ImportError as exc:
        raise FileRefused("application_file_decoder_unavailable") from exc
    except Exception as exc:  # noqa: BLE001 -- any decoder failure means the bytes are not what was declared
        raise FileRefused("application_file_invalid") from exc
    return {"sha256": hashlib.sha256(data).hexdigest(), "canonical_mime": declared_mime, "actual_bytes": len(data)}


def _pdf(data):
    from pypdf import PdfReader
    if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-4096:]:
        raise FileRefused("application_file_invalid")
    reader = PdfReader(BytesIO(data), strict=True)
    count = reader.trailer["/Root"]["/Pages"].get("/Count")
    if (not isinstance(count, int) or not 0 < count <= 2000 or reader.is_encrypted
            or not 0 < len(reader.pages) <= 2000):
        raise FileRefused("application_file_invalid")


def _image(data, mime):
    from PIL import Image
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(BytesIO(data)) as image:
            width, height = image.size
            if (image.format not in _PIL_FORMATS[mime] or not 0 < width <= 16000 or not 0 < height <= 16000
                    or width * height > 40_000_000 or getattr(image, "n_frames", 1) != 1):
                raise FileRefused("application_file_invalid")
            image.load()
