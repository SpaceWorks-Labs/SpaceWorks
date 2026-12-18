from io import BytesIO
from unittest.mock import Mock

from PIL import Image

from apps.card_designs.rendering import RenderContext
from apps.card_designs.rendering_background import draw_image
from apps.card_designs.rendering_certificate import _cell
from apps.card_designs.rendering_extras import barcode_payload
from apps.card_designs.rendering_media import _paste_visible


def test_a_failed_image_draw_restores_canvas_state():
    canvas = Mock()
    canvas.drawImage.side_effect = ValueError("image cannot be drawn")
    image = BytesIO()
    Image.new("RGB", (2, 2)).save(image, "PNG")
    assert not draw_image(canvas, image.getvalue(), 0, 0, 2, 2)
    canvas.saveState.assert_called_once_with()
    canvas.restoreState.assert_called_once_with()


def test_render_context_repr_omits_personal_data_and_codes():
    context = RenderContext(values={"name": "Example Holder"}, desk_qr="example-desk",
                            verify_qr="example-verify", checkin_qr="example-checkin")
    assert all(value not in repr(context) for value in ("Example Holder", "example-desk", "example-verify", "example-checkin"))


def test_signature_with_no_explicit_approval_draws_the_rule_only():
    canvas = Mock()
    layer = {"colour": "#142C2A", "rule": {"colour": "#142C2A", "width_pt": 0.6}}
    _cell(canvas, {}, layer, {"name": "Example signer", "image": b"example"}, 0, 0, 30, 30)
    canvas.drawImage.assert_not_called()
    canvas.line.assert_called_once()


def test_barcode_uses_the_full_number_and_leaves_length_validation_to_the_encoder():
    number = "ID-" + "1" * 79
    context = RenderContext(values={"number": number})
    assert barcode_payload({"source": "number"}, context) == number


def test_an_oversized_photo_placement_resamples_only_the_visible_part(monkeypatch):
    calls = []
    resize = Image.Image.resize

    def observe_resize(image, size, *args, **kwargs):
        calls.append(size)
        if size == (100000, 4):
            raise AssertionError("attempted to resize outside the frame")
        return resize(image, size, *args, **kwargs)

    monkeypatch.setattr(Image.Image, "resize", observe_resize)
    frame = Image.new("RGBA", (4, 4))
    _paste_visible(frame, Image.new("RGBA", (20, 2), (0, 128, 64, 255)), -50000, 0, 100000, 4)
    assert calls and set(calls) == {(4, 4)}
    assert frame.getpixel((0, 0)) == (0, 128, 64, 255)
