"""backend-B21 r5 F3: a /control/ page shows personal data only while an access window is open."""
from types import SimpleNamespace

import pytest
from django.contrib import admin
from django.contrib.admin.utils import flatten_fieldsets, lookup_field

from apps.accounts import admin_pii_masking as masking
from apps.accounts.pii_presentation import MASK
from apps.encryption.registry import fields_for
from apps.makerspaces.models import MemberCard
from config.admin_records import ControlRecordAdmin

NOTE = {"printed_name": "Ada", "revoked_note": "Took tools home", "photo_review_note": "Face hidden"}


def test_every_page_of_a_model_with_registered_personal_data_masks_it():
    admin.autodiscover()
    seen = 0
    for model, page in admin.site._registry.items():
        personal = {field.field_name for field in fields_for(model)}
        for inline in page.inlines:
            assert not fields_for(inline.model), f"{type(page).__name__}.{inline.__name__} would show personal data"
        if not personal:
            continue
        seen += 1
        if isinstance(page, ControlRecordAdmin):  # these pages leave the fields out altogether
            assert not personal & set(page.get_fields(None)), type(page).__name__
        else:
            assert isinstance(page, masking.PiiMaskingAdminMixin), type(page).__name__
            assert personal <= set(page.pii_field_names()), type(page).__name__
    assert seen >= 10


@pytest.mark.parametrize("window", [False, True])
def test_a_card_page_shows_dots_without_a_window(monkeypatch, window):
    monkeypatch.setattr(masking, "is_platform_superadmin", lambda user: True)
    monkeypatch.setattr(masking, "pii_visible", lambda viewer, space: window)
    page = admin.site._registry[MemberCard]
    monkeypatch.setattr(type(page), "has_change_permission", lambda self, request, obj=None: False)
    monkeypatch.setattr(type(page), "has_view_permission", lambda self, request, obj=None: True)
    request = SimpleNamespace(user=object(), method="GET", GET={})
    card = MemberCard(pk=1, makerspace_id=4, card_number=9, **NOTE)
    shown = {}
    for name in flatten_fieldsets(page.get_fieldsets(request, card)):
        if name.removeprefix(masking.FORM_PREFIX) in NOTE:
            assert name in page.get_readonly_fields(request, card)
            shown[name.removeprefix(masking.FORM_PREFIX)] = lookup_field(name, card, page)[2]
    assert shown == (NOTE if window else dict.fromkeys(NOTE, MASK))
