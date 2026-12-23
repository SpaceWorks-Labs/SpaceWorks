"""Decision 977: the shared "Who can use" eligibility policy (evaluator, settings API, entry-point hooks)."""
from datetime import timedelta

import pytest
from django.contrib.auth.models import AnonymousUser
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.audit.models import AuditLog
from apps.groupings import eligibility
from apps.groupings.eligibility_schema import EligibilityError, validate
from apps.groupings.models import SmartGroup
from apps.groupings.models_eligibility import EligibilityPolicy
from apps.makerspaces.models import MakerspaceMembership, MembershipPlan, MembershipTerm
from tests.accounts.account_factories import make_staff
from tests.events.checkin_helpers import make_member
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db]


def url(name, space, **kw):
    return reverse(name, kwargs={"makerspace_id": space.pk, **kw})


@pytest.fixture
def world():
    space = live_space("elig-space", MODULE_KEYS)
    other = live_space("elig-other", MODULE_KEYS)
    staff = make_staff(space, username="elig-staff")
    member = make_member(space, username="elig-member")
    outsider = make_member(other, username="elig-outsider")
    return space, other, staff, member, outsider


def allowed(user, space, rule, subject=None):
    return eligibility.evaluate(user, space, rule, subject)


def test_no_rule_keeps_legacy_behaviour(world):
    space, _other, _staff, member, _out = world
    assert eligibility.check(AnonymousUser(), space, "booking", "room:1")
    assert eligibility.check(member, space, "shop")
    assert eligibility.resolve_rule(space, "booking") is None


def test_public_signed_in_members_staff(world):
    space, _other, staff, member, outsider = world
    anon = AnonymousUser()
    assert allowed(anon, space, {"audience": "public"})
    refused = allowed(anon, space, {"audience": "signed_in"})
    assert not refused and refused.code == "sign_in_required"
    assert allowed(outsider, space, {"audience": "signed_in"})
    assert allowed(member, space, {"audience": "members"})
    assert allowed(outsider, space, {"audience": "members"}).code == "members_only"
    assert allowed(member, space, {"audience": "staff"}).code == "staff_only"
    assert allowed(staff, space, {"audience": "staff"})


def test_plans_units_and_smart_group(world):
    space, _other, staff, member, outsider = world
    plan = MembershipPlan.objects.create(makerspace=space, name="Gold", slug="gold", interval="monthly", amount=0)
    row = MakerspaceMembership.objects.get(makerspace=space, user=member)
    rule = {"audience": "plans", "plan_ids": [plan.pk]}
    assert allowed(member, space, rule).code == "plan_required"
    now = timezone.now()
    MembershipTerm.objects.create(membership=row, plan=plan, starts_at=now - timedelta(days=1),
                                  ends_at=now + timedelta(days=30))
    assert allowed(member, space, rule)
    group = SmartGroup.objects.create(makerspace=space, name="Gold only", definition={
        "all": [{"field": "plan", "op": "in", "value": [plan.pk]}]})
    sg = {"audience": "smart_group", "smart_group_id": group.pk}
    assert allowed(member, space, sg)
    assert allowed(outsider, space, sg).code == "members_only"
    group.archived_at = now
    group.save()
    assert allowed(member, space, sg).code == "group_required"  # fail closed


def test_invite_needs_the_callers_proof(world):
    space, _other, _staff, member, _out = world
    assert allowed(member, space, {"audience": "invite"}).code == "invite_required"
    assert allowed(member, space, {"audience": "invite"}, {"invited": True})


def test_good_standing_and_member_priority_window(world):
    space, _other, _staff, member, outsider = world
    member.access_status = "restricted"
    member.save(update_fields=["access_status"])
    assert allowed(member, space, {"audience": "members", "good_standing": True}).code == "not_in_good_standing"
    rule = {"audience": "signed_in", "member_priority_days": 7}
    far = {"starts_at": timezone.now() + timedelta(days=30)}
    near = {"starts_at": timezone.now() + timedelta(days=2)}
    assert allowed(outsider, space, rule, far).code == "member_priority_window"
    assert allowed(outsider, space, rule, near)
    live_member = make_member(space, username="elig-live")
    assert allowed(live_member, space, rule, far)  # members are never held back


def test_validation_is_closed_and_space_scoped(world):
    space, other, _staff, _member, _out = world
    foreign = MembershipPlan.objects.create(makerspace=other, name="X", slug="x", interval="monthly", amount=0)
    for bad in ({"audience": "everyone"}, {"audience": "plans", "plan_ids": [foreign.pk]},
                {"audience": "plans"}, {"audience": "members", "min_age": 0}, {"audience": "members", "x": 1},
                {"audience": "smart_group", "smart_group_id": 99999}):
        with pytest.raises(EligibilityError):
            validate(bad, space)
    assert validate({"audience": "members", "min_age": 16}, space) == {"audience": "members", "min_age": 16}


def test_settings_api_roundtrip_audit_and_refusals(world):
    space, other, staff, member, _out = world
    client = authenticated_client(staff)
    listing = client.get(url("admin-eligibility", space))
    assert listing.status_code == 200
    assert {a["area"] for a in listing.data["areas"]} >= {"booking", "event", "loan", "machine", "shop"}
    put = client.put(url("admin-eligibility-area", space, area="booking"),
                     {"rule": {"audience": "members"}}, format="json")
    assert put.status_code == 200, put.content
    item = client.put(url("admin-eligibility-area", space, area="booking"),
                      {"item_key": "room:4", "rule": {"audience": "staff"}}, format="json")
    assert item.status_code == 200
    assert eligibility.resolve_rule(space, "booking", "room:4")["audience"] == "staff"
    assert eligibility.resolve_rule(space, "booking", "room:5")["audience"] == "members"
    assert client.put(url("admin-eligibility-area", space, area="nope"), {"rule": None},
                      format="json").status_code == 400
    assert client.put(url("admin-eligibility-area", space, area="shop"), {"item_key": "room:1",
                      "rule": {"audience": "public"}}, format="json").status_code == 400
    cleared = client.put(url("admin-eligibility-area", space, area="booking"), {"item_key": "room:4",
                         "rule": None}, format="json")
    assert cleared.status_code == 200 and not EligibilityPolicy.objects.filter(item_key="room:4").exists()
    assert AuditLog.objects.filter(makerspace=space, action="eligibility.policy_updated").count() == 3
    assert authenticated_client(member).get(url("admin-eligibility", space)).status_code == 403
    assert client.get(url("admin-eligibility", other)).status_code in (403, 404)


def test_units_organisation_and_certified_for(world):
    from apps.machines.models import MachineType
    from apps.machines.models_certifications import CertificationGrant, CertificationType
    from apps.makerspaces.models_member_units import MemberUnit, MembershipUnit
    from apps.organizations.models import Organization, OrganizationMakerspace, OrganizationMembership
    space, _other, _staff, member, outsider = world
    row = MakerspaceMembership.objects.get(makerspace=space, user=member)
    unit = MemberUnit.objects.create(makerspace=space, name="North", slug="north", code="N", level=0, path="/N/")
    rule = {"audience": "units", "unit_ids": [unit.pk]}
    assert allowed(member, space, rule).code == "unit_required"
    MembershipUnit.objects.create(makerspace=space, membership=row, unit=unit)
    assert allowed(member, space, rule)
    org = Organization.objects.create(name="Partner", slug="partner", review_status="approved")
    OrganizationMakerspace.objects.create(organization=org, makerspace=space, relationship="owner")
    assert allowed(outsider, space, {"audience": "organisation"}).code == "organisation_required"
    OrganizationMembership.objects.create(organization=org, user=outsider, status="active")
    assert allowed(outsider, space, {"audience": "organisation", "organisation_ids": [org.pk]})
    mtype = MachineType.objects.create(makerspace=space, slug="laser", name="Laser")
    cert = CertificationType.objects.create(makerspace=space, machine_type=mtype, name="Laser induction")
    crule = {"audience": "certified_for", "certification_type_ids": [cert.pk]}
    assert allowed(member, space, crule).code == "certification_required"
    CertificationGrant.objects.create(membership=row, certification_type=cert)
    assert allowed(member, space, crule)


def test_snapshot_offers_pickers_for_this_space_only(world):
    space, other, staff, _member, _out = world
    MembershipPlan.objects.create(makerspace=other, name="Elsewhere", slug="e", interval="monthly", amount=0)
    mine = MembershipPlan.objects.create(makerspace=space, name="Mine", slug="m", interval="monthly", amount=0)
    data = authenticated_client(staff).get(url("admin-eligibility", space)).data
    assert [row["name"] for row in data["choices"]["plans"]] == ["Mine"] and data["choices"]["plans"][0]["id"] == mine.pk
    assert set(data["choices"]) == {"plans", "units", "smart_groups", "organisations", "certifications"}


def test_require_raises_403_with_reason_code(world):
    space, _other, _staff, member, _out = world
    EligibilityPolicy.objects.create(makerspace=space, area="shop", rule={"audience": "staff"})
    with pytest.raises(PermissionDenied) as caught:
        eligibility.require(member, space, "shop")
    assert caught.value.detail["code"] == "staff_only"


def test_public_inventory_hook_refuses_and_default_stays_open(world):
    space, _other, _staff, member, _out = world
    space.public_site_enabled = True
    space.public_inventory_enabled = True
    space.save()
    path = reverse("public-inventory", kwargs={"makerspace_slug": space.slug})
    from rest_framework.test import APIClient
    anon = APIClient()
    assert anon.get(path).status_code == 200
    EligibilityPolicy.objects.create(makerspace=space, area="public_inventory", rule={"audience": "members"})
    refused = anon.get(path)
    assert refused.status_code == 403 and refused.data["code"] == "sign_in_required"
    assert authenticated_client(member).get(path).status_code == 200


def test_an_override_carries_the_items_name_and_null_once_it_is_gone(world):
    """screens-04 F15: the settings page names what it removes instead of showing `room:12`."""
    from apps.machines.models import MachineType
    space, other, staff, _member, _out = world
    mine = MachineType.objects.create(makerspace=space, slug="laser", name="Laser")
    foreign = MachineType.objects.create(makerspace=other, slug="lathe", name="Lathe")
    for pk in (mine.pk, foreign.pk):
        EligibilityPolicy.objects.create(makerspace=space, area="machine", item_key=f"machine_type:{pk}",
                                         rule={"audience": "staff"})
    data = authenticated_client(staff).get(url("admin-eligibility", space)).data
    rows = next(area for area in data["areas"] if area["area"] == "machine")["overrides"]
    assert {row["item_key"]: row["item_name"] for row in rows} == {
        f"machine_type:{mine.pk}": "Laser", f"machine_type:{foreign.pk}": None}
