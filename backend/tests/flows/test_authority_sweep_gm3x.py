"""GAP-MEMBER3B authority sweep over REAL objects (decisions 1150, 1168, 1169, 1174).

GAP-MEMBER2's sweep addresses a fake id, so a 404 there proves no role rule. Here every route addresses a real row of
space A and is probed by: nobody (exact 401), a plain member of A, a manager of ANOTHER space and a manager addressing an
unknown id. Invariants asserted per route with exact statuses (pinned in ``gm3x_authority_pins.json``):

* anonymous is 401;
* the plain member is refused (403 or 404, the pinned one) and nothing is written;
* a foreign manager gets exactly what an unknown id gets (status and code), never 400 (validate-before-authorize, 1169).
"""
import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.makerspaces.membership_plan_services import create_term
from apps.makerspaces.models import InvitationRequest, Makerspace, MakerspaceMembership, MembershipPlan
from tests.return_helpers import authenticated_client, make_member, make_space
from tests.r2_superadmin_local.helpers import api, member
from apps.makerspaces.constants import KIOSK_FEATURE

pytestmark = pytest.mark.django_db
HERE = Path(__file__).parent
PINS_FILE = HERE / "gm3x_authority_pins.json"
PINS = json.loads(PINS_FILE.read_text(encoding="utf-8")) if PINS_FILE.is_file() else None

CASES = [
    ("admin-makerspace-waiver", "PUT", "space"),
    ("admin-membership-waiver-witness", "POST", "membership"),
    ("admin-membership-admission", "PATCH", "space"),
    ("admin-membership-summary", "PUT", "space"),
    ("admin-module-install", "POST", "space_ma"),
    ("admin-module-uninstall", "POST", "space_ma"),
    ("admin-walk-in-file-presign", "POST", "space_m"),
    ("admin-walk-in-file-complete", "POST", "space_m"),
    ("admin-membership-term-approve-renewal", "POST", "term"),
    ("admin-volunteer-hours-import", "POST", "space"),
    ("admin-invitation-request-invite", "POST", "invreq"),
    ("admin-invitation-request-decline", "POST", "invreq"),
    ("admin-makerspace-cover", "POST", "space_ma"),
    ("admin-makerspace-cover", "PUT", "space_ma"),
    ("admin-makerspace-cover", "DELETE", "space_ma"),
    ("admin-makerspace-logo", "POST", "space_ma"),
    ("admin-makerspace-logo", "PUT", "space_ma"),
    ("admin-makerspace-logo", "DELETE", "space_ma"),
    ("admin-makerspace-profile", "PATCH", "space_ma"),
    ("admin-return-policy", "PATCH", "space_ma"),
    ("admin-community-policy", "PATCH", "space"),
    ("admin-makerspace-email-test", "POST", "space"),
    ("admin-membership-invitations", "POST", "space"),
    ("admin-member-card-email", "POST", "card"),
    ("admin-member-card-photo-request", "POST", "card"),
    ("admin-member-card-photo-review", "POST", "card"),
    ("admin-kiosk-station-detail", "DELETE", "station"),
    ("admin-kiosk-station-reveal", "POST", "station"),
    ("admin-kiosk-station-rotate", "POST", "station"),
]


def _obj(kind, world):
    space, ghost = world["space"], 10**9
    if kind.startswith("space"):
        return space.pk, ghost
    if kind == "membership":
        return world["membership"].pk, ghost
    if kind == "term":
        return world["term"].pk, ghost
    if kind == "card":
        return world["card"].pk, ghost
    if kind == "station":
        return world["station"].pk, ghost
    return world["invreq"].pk, ghost


@pytest.fixture(autouse=True)
def _station_secrets(settings):
    from cryptography.fernet import Fernet
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode("ascii")
    settings.EVENT_STATION_PIN_PEPPER = "test-only-independent-station-pepper"


def _world():
    space, other = make_space("gm3x-auth-a"), make_space("gm3x-auth-b")
    owner_member = member(space, "gm3x-auth-member")
    plain = MakerspaceMembership.objects.get(user=owner_member, makerspace=space)
    manager = make_member("gm3x-auth-manager-a", space)
    plan = MembershipPlan.objects.create(makerspace=space, name="Monthly", interval="custom_days", custom_days=30,
                                         amount=Decimal("0"), currency="usd", renewal_requires_approval=True)
    term = create_term(manager, plain, plan, starts_at=datetime(2026, 10, 21, 12, tzinfo=UTC), price=Decimal("0"))
    from apps.makerspaces.kiosk_station_services import create_station
    from apps.makerspaces.member_card_services import issue_card
    space.enabled_features = sorted({*space.enabled_features, KIOSK_FEATURE})
    space.save(update_fields=["enabled_features"])
    card = issue_card(manager, plain)
    station = create_station(space, actor=manager, name="Gm3x desk", kind="scanner")
    station = station[0] if isinstance(station, tuple) else station
    invreq = InvitationRequest.objects.create(makerspace=space, name="Asker", email="asker-gm3x@example.test")
    return {"space": space, "other": other, "member": owner_member, "membership": plain, "term": term, "invreq": invreq,
            "manager": manager, "card": card, "station": station, "foreign_manager": make_member("gm3x-auth-manager-b", other)}


def _call(client, verb, name, pk):
    return client.generic(verb, reverse(name, args=[pk]), "{}", content_type="application/json")


def _observe(response):
    data = getattr(response, "data", None)
    code = data.get("code") if isinstance(data, dict) and response.status_code >= 400 else None
    return [response.status_code, code]


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c[0]}-{c[1]}")
def test_a_real_row_refuses_nobody_and_a_plain_member_and_hides_from_a_foreign_manager(case):
    name, verb, kind = case
    world = _world()
    real, ghost = _obj(kind, world)
    audits = AuditLog.objects.count()
    anon = _call(api(), verb, name, real)
    plain = _call(authenticated_client(world["member"]), verb, name, real)
    foreign = _call(authenticated_client(world["foreign_manager"]), verb, name, real)
    unknown = _call(authenticated_client(world["foreign_manager"]), verb, name, ghost)
    observed = {"anon": _observe(anon), "member": _observe(plain), "foreign": _observe(foreign), "unknown": _observe(unknown)}
    assert AuditLog.objects.count() == audits, (name, verb, "a refused call must write no audit row")
    Makerspace.objects.filter(pk=world["space"].pk).update(archived_at=timezone.now())
    archived = _call(authenticated_client(world["manager"]), verb, name, real)
    observed["archived"] = _observe(archived)
    key = f"{name}|{verb}"
    if PINS is None or key not in PINS:
        print("GM3XOBS:" + json.dumps([key, observed]))
        if PINS is not None:
            pytest.fail(f"no pin recorded for {key}; add the printed observation to gm3x_authority_pins.json after review")
        return
    assert observed == PINS[key], (key, observed)
    assert observed["anon"][0] == 401, key
    assert observed["foreign"] == observed["unknown"], (key, "foreign must equal missing")
    assert AuditLog.objects.count() == audits, (key, "an archived space must not be written through")
