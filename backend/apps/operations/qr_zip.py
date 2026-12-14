import io
import zipfile

from apps.boxes.models import QrCode
from apps.boxes.qr_lookup import label_value
from apps.boxes.qr_render import render_qr_label_svg


def build_batch_zip(batch) -> bytes:
    buffer = io.BytesIO()
    items = batch.items.filter(qr_code__status=QrCode.Status.ACTIVE).select_related("qr_code")
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as archive:
        for index, item in enumerate(items, start=1):
            label = item.label_text
            svg = render_qr_label_svg(label_value(item.qr_code), label)
            archive.writestr(f"{index:02d}-{_sanitize_label(label)}.svg", svg)
    return buffer.getvalue()


def _sanitize_label(label):
    sanitized = "".join(char.lower() if char.isalnum() or char in "-_" else "-" for char in label)
    return sanitized or "qr"
