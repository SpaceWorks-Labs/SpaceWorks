from io import BytesIO

import pytest
from PIL import Image

from apps.audit.models import AuditLog
from apps.card_designs import barcode_symbols, brand_palette
from apps.card_designs.models import CardBrandKit
from tests.l3_local.helpers import card_space, client, manager


def test_code128_never_encodes_a_shortened_number():
    assert barcode_symbols.encode("code128", "ID-12")["text"] == "ID-12"
    assert barcode_symbols.encode("code128", "ID-12é") is None


def test_zero_palette_limit_returns_no_colours():
    image = BytesIO()
    Image.new("RGB", (2, 2), (0, 80, 60)).save(image, "PNG")
    assert brand_palette.palette_from_png(image.getvalue()) == ["#00503C"]
    assert brand_palette.palette_from_png(image.getvalue(), limit=0) == []


@pytest.mark.django_db
def test_first_brand_kit_save_with_only_defaults_keeps_revision_zero():
    space = card_space("brand-kit-first-noop")
    response = client(manager(space)).put(
        f"/api/v1/admin/makerspaces/{space.pk}/card-brand-kit",
        {"expected_revision": 0, "heading_font": "", "saved_colours": []},
        format="json",
    )
    assert response.status_code == 200
    assert response.json()["revision"] == 0
    assert not CardBrandKit.objects.filter(makerspace=space).exists()
    assert not AuditLog.objects.filter(makerspace=space, action="card_brand_kit.updated").exists()
