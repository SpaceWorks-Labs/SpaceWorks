"""Audit backend-B06 over HTTP and the database: self-approval (F1), unit scope (B15 F4), space packs (F3)."""
import pytest
from django.utils import timezone

from apps.makerspaces import volunteer_credit, volunteer_hours
from apps.makerspaces.models import CommunityPolicy, MakerspaceMembership, VolunteerCredit, VolunteerHourEntry
from apps.makerspaces.models_member_units import MembershipUnit, MemberUnit, StaffUnitScope
from apps.makerspaces.space_pack_export import export_pack
from apps.makerspaces.space_pack_services import apply_pack, preview_pack
from tests.fixed_roles.helpers import staff_account
from tests.makerspaces.l4_helpers import features_on
from tests.makerspaces.space_pack_helpers import person, space as pack_space
from tests.makerspaces.test_membership_j1 import member_role, space, user
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)


def _ready(slug):
    makerspace = space(slug)
    makerspace.enabled_modules = sorted(set(makerspace.enabled_modules or []) | {"membership"})
    makerspace.save(update_fields=["enabled_modules"])
    features_on(makerspace, "volunteer_credit", "units", "unit_scoped_staff")
    CommunityPolicy.objects.create(makerspace=makerspace, volunteer_minutes_per_credit=60,
                                   volunteer_credit_kind="discount", volunteer_credit_amount=5)
    return makerspace


def _join(makerspace, account):
    return MakerspaceMembership.objects.create(
        makerspace=makerspace, user=account, assigned_role=member_role(makerspace), role="custom",
        status="active", activated_at=timezone.now())


def _url(makerspace, tail="volunteer-hours"):
    return f"/api/v1/admin/makerspaces/{makerspace.pk}/{tail}"


def _log(member):
    return {"member_id": member.pk, "minutes": 60, "worked_on": timezone.localdate().isoformat()}


@pytest.mark.parametrize("superadmin", [False, True])
def test_nobody_logs_or_approves_their_own_hours(superadmin):
    makerspace = _ready(f"b06-self-{int(superadmin)}")
    actor = (person("b06-root", superadmin=True) if superadmin
             else staff_account(makerspace, "b06-boss", "space_manager"))
    if not superadmin:  # a platform account never holds a membership, so it is no member to log hours for
        _join(makerspace, actor)
    client = authenticated_client(actor)
    refused = client.post(_url(makerspace), _log(actor), format="json")
    assert (refused.status_code, refused.data["code"]) == (
        (404, "not_found") if superadmin else (403, "self_verification_forbidden"))
    assert not VolunteerHourEntry.objects.exists()

    if superadmin:  # an entry from before the account became a platform account
        entry = VolunteerHourEntry.objects.create(makerspace=makerspace, member=actor, submitted_by=actor,
                                                  minutes=60, worked_on=timezone.localdate())
    else:
        entry = volunteer_hours.log_hours(actor, makerspace, actor, minutes=60, worked_on=timezone.localdate())
    decide = _url(makerspace, f"volunteer-hours/{entry.pk}/decide")
    refused = client.post(decide, {"approve": True}, format="json")
    assert refused.status_code == 403 and refused.data["code"] == "self_verification_forbidden"
    entry.refresh_from_db()
    assert entry.status == "pending" and not VolunteerCredit.objects.exists()
    assert client.post(decide, {"approve": False}, format="json").status_code == 200


def test_unit_limited_staff_reach_only_their_own_unit():
    makerspace = _ready("b06-units")
    boss = staff_account(makerspace, "b06-wide", "space_manager")
    lead = staff_account(makerspace, "b06-lead", "space_manager")
    inside = MemberUnit.objects.create(makerspace=makerspace, code="IN", name="Inside", slug="inside", path="/IN/")
    outside = MemberUnit.objects.create(makerspace=makerspace, code="OUT", name="Outside", slug="outside", path="/OUT/")
    StaffUnitScope.objects.create(makerspace=makerspace, unit=inside,
                                  membership=MakerspaceMembership.staff_tracks.get(makerspace=makerspace, user=lead))
    members = {}
    for name, unit in (("b06-in", inside), ("b06-out", outside)):
        members[name] = user(name)
        MembershipUnit.objects.create(makerspace=makerspace, unit=unit, membership=_join(makerspace, members[name]))
    other = members["b06-out"]
    pending = volunteer_hours.log_hours(other, makerspace, other, minutes=60, worked_on=timezone.localdate())
    volunteer_hours.log_hours(boss, makerspace, other, minutes=60, worked_on=timezone.localdate(), by_staff=True)
    volunteer_credit.convert_available_minutes(boss, makerspace, other)
    credit = VolunteerCredit.objects.get(member=other)
    client = authenticated_client(lead)

    assert client.get(_url(makerspace)).data["results"] == []
    assert client.get(_url(makerspace, "volunteer-credits")).data["results"] == []
    assert client.post(_url(makerspace), _log(other), format="json").status_code == 404
    decide = _url(makerspace, f"volunteer-hours/{pending.pk}/decide")
    assert client.post(decide, {"approve": True}, format="json").status_code == 404
    assert client.post(_url(makerspace, f"volunteer-credits/{credit.pk}/void"), {}, format="json").status_code == 404
    imported = client.post(_url(makerspace, "volunteer-hours/import-event-shifts"), {}, format="json")
    assert imported.status_code == 403 and imported.data["code"] == "unit_scope_forbids"
    pending.refresh_from_db()
    credit.refresh_from_db()
    assert (pending.status, credit.status) == ("pending", "available")
    assert client.post(_url(makerspace), _log(members["b06-in"]), format="json").status_code == 201


def test_a_stored_unshipped_module_key_does_not_block_packs_and_is_kept():
    source, actor = pack_space("b06-pack-source")
    target, target_actor = pack_space("b06-pack-target")
    for row, key in ((source, "legacy_source"), (target, "legacy_target")):
        row.enabled_modules = [*row.enabled_modules, key]
        row.save(update_fields=["enabled_modules"])

    pack = export_pack(actor, source)
    assert "legacy_source" not in pack["configuration"]["modules"]
    preview = preview_pack(target_actor, target, pack)
    apply_pack(target_actor, target, pack, base_checksum=preview["base_checksum"])

    target.refresh_from_db()
    assert "legacy_target" in target.enabled_modules and "legacy_source" not in target.enabled_modules
