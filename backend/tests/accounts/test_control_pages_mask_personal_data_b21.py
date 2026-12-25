"""backend-B21 r5 F3, r6 F1: a /control/ page shows personal data only while an access window is open."""
import re
from types import SimpleNamespace

import pytest
from django.contrib import admin
from django.contrib.admin.utils import flatten_fieldsets, lookup_field

from apps.accounts import admin_pii_masking as masking
from apps.accounts.address_table import ADDRESS_ONLY
from apps.accounts.models import User
from apps.accounts.models_password_reset import PasswordResetEnvelope
from apps.accounts.pii_presentation import MASK
from apps.encryption.registry import fields_for
from apps.makerspaces.models import MakerspaceMembership, MemberCard, PendingImportedMembership
from apps.operations.models_report_schedules import ReportSchedule
from config.admin_records import ControlRecordAdmin
from tests.accounts.control_page_columns import PERSONAL_WITH_REASON, SHOWN, shown_text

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


def test_every_readable_column_of_every_page_is_listed(monkeypatch):
    """r6 F1: the encryption registry does not know every personal column, so each readable column is named here."""
    shown = shown_text(monkeypatch)
    unlisted = {label: sorted(columns - SHOWN.get(label, set()) - PERSONAL_WITH_REASON.get(label, set()))
                for label, columns in shown.items()}
    assert not {label: columns for label, columns in unlisted.items() if columns}, (
        "New readable text on a /control/ page. Personal data: mask it with PiiMaskingAdminMixin. "
        "Otherwise list it in control_page_columns.py.")


def test_an_address_or_phone_number_is_masked_or_has_a_reason(monkeypatch):
    named = re.compile(r"(^|[_.])(emails?|phone)(_|$)")
    for label, columns in shown_text(monkeypatch).items():
        personal = {name for name in columns if named.search(name)}
        if label in ADDRESS_ONLY:
            personal |= columns & {ADDRESS_ONLY[label].address}
        assert personal <= PERSONAL_WITH_REASON.get(label, set()), label
        assert not personal & SHOWN.get(label, set()), label


def _read(monkeypatch, page, row, names):
    monkeypatch.setattr(masking, "is_platform_superadmin", lambda user: True)
    request = SimpleNamespace(user=object(), method="GET", GET={})
    readonly = page.get_readonly_fields(request, row)
    shown = {name.removeprefix(masking.FORM_PREFIX): lookup_field(name, row, page)[2] for name in readonly
             if name.startswith(masking.FORM_PREFIX) or f"{masking.FORM_PREFIX}{name}" not in readonly
             and name.removeprefix(masking.FORM_PREFIX) in names}
    listed = {}
    token = masking._VIEWER.set(request.user)
    try:
        for name in page.get_list_display(request):
            if name.startswith(masking.LIST_PREFIX):
                listed[name.removeprefix(masking.LIST_PREFIX)] = lookup_field(name, row, page)[2]
    finally:
        masking._VIEWER.reset(token)
    # A name that is not read-only is an input, which shows the stored value.
    return {name: shown.get(name, getattr(row, name)) for name in names}, listed


@pytest.mark.parametrize("window", [False, True])
@pytest.mark.parametrize(("model", "values", "in_list"), [
    (PendingImportedMembership, {"email": "ada@example.test", "revoked_actor_snapshot": {"name": "Bea"},
                                 "revocation_reason": "Hit a guest"}, {"email"}),
    (ReportSchedule, {"recipient_emails": ["ada@example.test"]}, set()),
    (MakerspaceMembership, {"revocation_reason": "Hit a guest"}, set())])
def test_addresses_and_staff_names_need_a_window_on_the_space(monkeypatch, window, model, values, in_list):
    monkeypatch.setattr(masking, "pii_visible", lambda viewer, space: window and space == 4)
    page = admin.site._registry[model]
    shown, listed = _read(monkeypatch, page, model(pk=1, makerspace_id=4, **values), values)
    assert shown == (values if window else dict.fromkeys(values, MASK))
    assert listed == {name: values[name] if window else MASK for name in in_list}


@pytest.mark.parametrize("window", [False, True])
def test_a_reset_row_needs_a_window_on_its_person(monkeypatch, window):
    from apps.accounts import admin_password_reset
    user = User(pk=7, username="ada")
    monkeypatch.setattr(admin_password_reset, "person_pii_visible", lambda viewer, person: window and person is user)
    row = PasswordResetEnvelope(pk=1, user=user, email_normalized="ada@example.test")
    expected = {"email_normalized": "ada@example.test" if window else MASK}
    assert _read(monkeypatch, admin.site._registry[PasswordResetEnvelope], row, expected) == (expected, expected)


def test_the_reset_row_of_a_platform_account_stays_readable(monkeypatch):
    from apps.accounts import pii_presentation
    monkeypatch.setattr(pii_presentation, "is_platform_superadmin", lambda viewer: True)
    monkeypatch.setattr(pii_presentation, "is_platform", lambda person: True)
    row = PasswordResetEnvelope(pk=1, user=User(pk=7), email_normalized="root@example.test")
    shown, _listed = _read(monkeypatch, admin.site._registry[PasswordResetEnvelope], row, {"email_normalized"})
    assert shown == {"email_normalized": "root@example.test"}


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
