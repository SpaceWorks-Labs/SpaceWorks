"""Decision 977: every entry point asks the shared eligibility policy.

Per hook: no stored rule leaves the legacy path alone (the policy never refuses), a rule that excludes the actor
refuses with 403 `eligibility_refused` and the reason `code`, a rule that admits the actor lets the call through.
Seams that need a long world (machine sessions, shop checkout, jobs) are driven at the hooked function with the
neighbouring gates stubbed, so the test pins the policy call and its item key rather than those other gates.
"""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.groupings.eligibility import EligibilityRefused
from apps.groupings.models_eligibility import EligibilityPolicy
from tests.events.checkin_helpers import make_event, make_member
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space

pytestmark = [pytest.mark.django_db]


def rule(space, area, audience, item_key="", **extra):
    EligibilityPolicy.objects.update_or_create(makerspace=space, area=area, item_key=item_key,
                                               defaults={"rule": {"audience": audience, **extra}})


def refused_with(code, call):
    with pytest.raises(EligibilityRefused) as caught:
        call()
    assert caught.value.status_code == 403
    assert caught.value.detail["code"] == code and caught.value.detail["reason_code"] == code


def not_refused(call):
    """The policy let the call through; whatever the neighbouring gates say is not this test's business."""
    try:
        return call()
    except EligibilityRefused:
        raise
    except Exception:  # noqa: BLE001
        return None


@pytest.fixture
def world():
    space = live_space("hook-space", MODULE_KEYS)
    member = make_member(space, username="hook-member")
    return space, member


def test_booking_create(monkeypatch):
    from tests.bookings.bk_d_helpers import fixture, reserve
    tenant, _manager, _sender, resource, _grant, user, _booking = fixture(monkeypatch, "hook-booking")
    first = reserve(resource, user, timezone.now() + timedelta(hours=30))  # legacy: no rule
    assert first.pk
    rule(tenant, "booking", "members")  # the fixture user holds no membership
    refused_with("members_only", lambda: reserve(resource, user, timezone.now() + timedelta(hours=40)))
    rule(tenant, "booking", "signed_in")
    assert reserve(resource, user, timezone.now() + timedelta(hours=50)).pk
    rule(tenant, "booking", "members")  # an item override beats the default
    rule(tenant, "booking", "signed_in", f"room:{resource.pk}")
    assert reserve(resource, user, timezone.now() + timedelta(hours=60)).pk
    rule(tenant, "booking", "staff", f"room:{resource.pk}")
    refused_with("staff_only", lambda: reserve(resource, user, timezone.now() + timedelta(hours=70)))


def test_event_registration(world):
    from apps.events.registration_access import require_registration_access
    space, member = world
    event = make_event(space)
    not_refused(lambda: require_registration_access(event, member))  # legacy path unaffected
    rule(space, "event", "staff")
    refused_with("staff_only", lambda: require_registration_access(event, member))
    rule(space, "event", "members")
    not_refused(lambda: require_registration_access(event, member))
    rule(space, "event", "staff", f"event:{event.pk}")  # per-event override
    refused_with("staff_only", lambda: require_registration_access(event, member))
    other = make_event(space, title="Other")
    not_refused(lambda: require_registration_access(other, member))
    # staff registering someone is not held back by the audience rule
    not_refused(lambda: require_registration_access(event, member, staff=True))


def test_loan_request_http(world, monkeypatch):
    space, member = world
    # presence is its own gate; stub it so the request reaches the policy hook
    monkeypatch.setattr("apps.hardware_requests.public_request_views.admit_borrower",
                        lambda ms, user, planning: None)
    client = APIClient()
    client.force_authenticate(member)
    path = f"/api/v1/public/{space.slug}/requests"
    legacy = client.post(path, {}, format="json")
    assert legacy.status_code != 403 or legacy.data.get("code") != "eligibility_refused"
    rule(space, "loan", "staff")
    refused = client.post(path, {}, format="json")
    assert refused.status_code == 403 and refused.data["code"] == "staff_only"
    rule(space, "loan", "members")
    again = client.post(path, {}, format="json")
    assert not (again.status_code == 403 and again.data.get("code") == "eligibility_refused")


def test_machine_session_start(world, monkeypatch):
    from apps.machines import sessions_service
    space, member = world
    seen = []
    monkeypatch.setattr(sessions_service.state, "require_sessions", lambda makerspace: None)
    monkeypatch.setattr(sessions_service, "_start_attempt", lambda *a, **k: seen.append("started") or "session")
    machine = SimpleNamespace(makerspace=space, machine_type_id=5)
    assert sessions_service.start(machine, member, actor=member, source="qr") == "session"  # legacy
    rule(space, "machine", "staff", "machine_type:5")
    refused_with("staff_only", lambda: sessions_service.start(machine, member, actor=member, source="qr"))
    assert sessions_service.start(machine, member, actor=SimpleNamespace(pk=0), source="staff") == "session"  # staff for a member
    rule(space, "machine", "members", "machine_type:5")
    assert sessions_service.start(machine, member, actor=member, source="qr") == "session"
    assert seen == ["started"] * 3


def test_machine_job_intake(world, monkeypatch):
    from apps.machines import job_intake
    space, member = world
    monkeypatch.setattr("apps.machines.views_public_service.require_public_machine_requester", lambda user, ms: SimpleNamespace(guest_pass=None))
    monkeypatch.setattr("apps.machines.public_intake_access.require_guest_job", lambda *a, **k: None)
    monkeypatch.setattr(job_intake.job_policy, "accepts_jobs", lambda ms, mt: True)
    mtype = SimpleNamespace(pk=9)
    job_intake.require_member_job_gate(space, member, mtype)  # legacy
    rule(space, "machine", "staff")
    refused_with("staff_only", lambda: job_intake.require_member_job_gate(space, member, mtype))
    rule(space, "machine", "members")
    job_intake.require_member_job_gate(space, member, mtype)
    rule(space, "machine", "staff", "machine_type:9")  # the type override wins over the default
    refused_with("staff_only", lambda: job_intake.require_member_job_gate(space, member, mtype))


def test_shop_checkout(world):
    from apps.shop import checkout
    space, member = world
    buyer = checkout.Buyer(account=member, name="B", email="b@example.test", actor=member)
    not_refused(lambda: checkout.place_online_order(space, buyer, {}))  # legacy
    rule(space, "shop", "staff")
    refused_with("staff_only", lambda: checkout.place_online_order(space, buyer, {}))
    guest = checkout.Buyer(account=None, name="G", email="g@example.test", actor=None)
    rule(space, "shop", "signed_in")
    refused_with("sign_in_required", lambda: checkout.place_online_order(space, guest, {}))
    not_refused(lambda: checkout.place_online_order(space, buyer, {}))


def test_guest_pass_issue(world):
    from apps.makerspaces import guest_pass_issue
    space, member = world
    day = timezone.localdate()
    args = (space, member, "day", timezone.now(), timezone.now() + timedelta(hours=8), day)
    not_refused(lambda: guest_pass_issue.create_pass(*args, issuer=member, sponsor=member))  # legacy
    rule(space, "guest_pass", "staff")
    refused_with("staff_only", lambda: guest_pass_issue.create_pass(*args, issuer=member, sponsor=member))
    staff_issued = SimpleNamespace(pk=0)
    not_refused(lambda: guest_pass_issue.create_pass(*args, issuer=staff_issued))  # staff-issued is not held back
    rule(space, "guest_pass", "members")
    not_refused(lambda: guest_pass_issue.create_pass(*args, issuer=member, sponsor=member))


def test_volunteering_gate(world):
    from apps.events.contributions import crew_workflow, role_workflow
    from apps.events.contributions.volunteer_eligibility import require_volunteer_eligibility
    import inspect
    space, member = world
    require_volunteer_eligibility(member, space)  # legacy: nothing stored
    rule(space, "volunteering", "staff")
    refused_with("staff_only", lambda: require_volunteer_eligibility(member, space))
    rule(space, "volunteering", "members")
    require_volunteer_eligibility(member, space, 4)
    rule(space, "volunteering", "staff", "role:4")
    refused_with("staff_only", lambda: require_volunteer_eligibility(member, space, 4))
    require_volunteer_eligibility(member, space, 5)
    # both workflows are wired to the gate
    assert "require_volunteer_eligibility" in inspect.getsource(crew_workflow.signup)
    assert "require_volunteer_eligibility" in inspect.getsource(role_workflow.apply)


def test_public_inventory_list_and_detail_item_override(world):
    from apps.inventory.models import InventoryProduct as Product
    space, member = world
    shown = Product.objects.create(makerspace=space, name="Open saw", is_public=True)
    hidden = Product.objects.create(makerspace=space, name="Staff drill", is_public=True)
    anon = APIClient()
    path = f"/api/v1/public/{space.slug}/inventory/"
    assert {row["name"] for row in anon.get(path).data["results"]} == {"Open saw", "Staff drill"}  # legacy
    rule(space, "public_inventory", "members", f"product:{hidden.pk}")
    assert {row["name"] for row in anon.get(path).data["results"]} == {"Open saw"}
    assert anon.get(f"{path}{hidden.pk}/").status_code == 404
    member_client = APIClient()
    member_client.force_authenticate(member)
    assert {row["name"] for row in member_client.get(path).data["results"]} == {"Open saw", "Staff drill"}
    assert anon.get(f"{path}{shown.pk}/").status_code == 200
    rule(space, "public_inventory", "signed_in")
    refused = anon.get(path)
    assert refused.status_code == 403 and refused.data["code"] == "sign_in_required"
