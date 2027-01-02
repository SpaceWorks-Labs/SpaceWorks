import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import EmailVerificationChallenge, User
from apps.accounts.models_account_restore import AccountRestoreIntent
from apps.accounts.models_devices import DeviceAttestationChallenge, DeviceGrant
from apps.accounts.models_phone import PhoneVerificationChallenge
from apps.audit.models import AuditLog
from apps.card_designs.models import CardApprovalSetting, CardPhotoRequest
from apps.card_designs.models_fonts import CardFont
from apps.evidence.models import EvidencePhoto
from apps.events.models import EventCardSettings, EventCheckInEvent, EventIdCard, EventRegistration
from apps.hardware_requests.models import PublicToolLoan
from apps.machines.models import MachineServiceRequest
from tests.card_designs.flow_cd_world import build, override
from tests.events.test_card_routes_conditions_mod2b import world as event_card_world
from tests.events.test_public_api import make_event, register_url
from tests.hardware_requests.handout_support_cx11b_g4 import handout_world
from tests.id_programmes.test_flow_ip_routes import _world as programme_world
from tests.l3_local.helpers import card_space
from tests.member_submission import active_member_client
from tests.refusal_helpers_mod2b import field_error, refused
from tests.return_helpers import authenticated_client, make_user

pytestmark = pytest.mark.django_db


def _send(client, method, url, body="[]"):
    return getattr(client, method)(url, body, content_type="application/json")


def _invalid(response, field):
    field_error(response, field, "invalid")
    assert set(response.json()) == {field}


def _rows(*models):
    return [list(model.objects.order_by("pk").values()) for model in models]


@pytest.mark.parametrize("method, path, key", [
    ("post", "event-id-cards/{card}/revoke", "reason"),
    ("patch", "event-id-cards/{card}", "role"),
    ("post", "events/{event}/check-in/card-scan", "payload"),
    ("put", "events/{event}/card-settings", "extras_visible_to_organizers"),
])
def test_event_card_writes_require_an_object_after_authority(method, path, key):
    w = event_card_world("card-body-1450")
    url = "/api/v1/admin/" + path.format(card=w.card.pk, event=w.event.pk)
    owner = authenticated_client(w.sm)
    foreign = authenticated_client(w.outsider)
    models = (EventIdCard, EventRegistration, EventCardSettings, EventCheckInEvent, CardApprovalSetting, AuditLog)
    before = _rows(*models)

    _invalid(_send(owner, method, url), key)
    refused(_send(foreign, method, url), 404, "not_found")
    assert _rows(*models) == before


@pytest.mark.parametrize("route, method, subject, body, key", [
    ("admin-id-programme-approval", "put", "prog", '["required"]', "required"),
    ("admin-id-programme-card-photo-request", "post", "card", "[]", "reason"),
])
def test_programme_writes_require_an_object(route, method, subject, body, key):
    w = programme_world("programme-body-1450")
    url = reverse(route, kwargs={"pk": getattr(w, subject).pk})
    client = authenticated_client(w.sm)
    before = _rows(CardApprovalSetting, CardPhotoRequest, AuditLog)

    _invalid(_send(client, method, url, body), key)
    assert _rows(CardApprovalSetting, CardPhotoRequest, AuditLog) == before


def test_font_prepare_reports_family_error_for_an_array():
    w = build("font-body-1450")
    design = override(w)
    client = authenticated_client(w.sm)
    url = reverse("admin-card-design-font-prepare", kwargs={"pk": design.pk})
    before = _rows(CardFont, AuditLog)

    _invalid(_send(client, "post", url), "family")
    assert _rows(CardFont, AuditLog) == before


def test_event_registration_rejects_an_array_before_creating_a_registration():
    space = card_space("event-registration-body-1450")
    event = make_event(space)
    _, client = active_member_client(space, "event-member-1450")
    url = register_url(space.slug, event)
    before = _rows(EventRegistration, AuditLog)

    _invalid(_send(client, "post", url), "non_field_errors")
    assert _rows(EventRegistration, AuditLog) == before


def test_printer_submit_rejects_an_array_after_intake_permission():
    space = card_space("printer-submit-body-1450", modules=(
        "machine_service", "membership", "member_accounts", "presence",
    ), features=("machines.job_requests",))
    _, client = active_member_client(space, "printer-member-1450")
    url = reverse("public-printer-service-request", args=[space.slug])
    before = _rows(MachineServiceRequest, AuditLog)

    _invalid(_send(client, "post", url), "non_field_errors")
    assert _rows(MachineServiceRequest, AuditLog) == before


@pytest.mark.parametrize("route", ["public-tool-evidence-url", "public-tool-checklist"])
def test_self_checkout_rejects_an_array_after_sign_in(route, monkeypatch):
    space, client, _, _, _, _ = handout_world(False, monkeypatch)
    url = reverse(f"hardware_requests:{route}", kwargs={"makerspace_slug": space.slug})
    before = _rows(EvidencePhoto, PublicToolLoan, AuditLog)

    _invalid(_send(client, "post", url), "non_field_errors")
    refused(_send(APIClient(), "post", url), 401, "not_authenticated")
    assert _rows(EvidencePhoto, PublicToolLoan, AuditLog) == before


@pytest.mark.parametrize("enabled", [True, False])
def test_sign_up_keeps_the_disabled_surface_generic(enabled, monkeypatch):
    monkeypatch.setattr("apps.accounts.views_registration.self_registration_enabled", lambda: enabled)
    before = _rows(User, EmailVerificationChallenge, AuditLog)
    response = _send(APIClient(), "post", "/api/v1/auth/member-sign-up")

    if enabled:
        _invalid(response, "non_field_errors")
    else:
        assert response.status_code == 200
        assert response.json() == {"detail": "If the details are valid, a verification email has been sent."}
    assert _rows(User, EmailVerificationChallenge, AuditLog) == before


def test_phone_link_throttle_leaves_shape_validation_to_the_serializer():
    client = authenticated_client(make_user("phone-body-1450"))
    before = _rows(PhoneVerificationChallenge, AuditLog)

    _invalid(_send(client, "post", "/api/v1/auth/phone/link/start"), "non_field_errors")
    assert _rows(PhoneVerificationChallenge, AuditLog) == before


def test_restore_throttle_leaves_shape_validation_to_the_serializer():
    before = _rows(AccountRestoreIntent, DeviceAttestationChallenge, AuditLog)
    response = _send(APIClient(), "post", "/api/v1/auth/account/restore/social/start")

    _invalid(response, "non_field_errors")
    assert _rows(AccountRestoreIntent, DeviceAttestationChallenge, AuditLog) == before


def test_device_login_rejects_scalar_before_audit_or_grant_writes():
    before = _rows(DeviceAttestationChallenge, DeviceGrant, AuditLog)
    response = _send(APIClient(), "post", "/api/v1/auth/device/login", '"x"')

    _invalid(response, "non_field_errors")
    assert _rows(DeviceAttestationChallenge, DeviceGrant, AuditLog) == before
