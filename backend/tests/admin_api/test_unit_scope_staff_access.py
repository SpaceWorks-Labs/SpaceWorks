"""unit-scope-4 F2 (decision 2240): a limited Space Manager never hands out more access than they hold."""
import pytest
from cryptography.fernet import Fernet
from django.urls import reverse

from apps.accounts import services_staff_invitations as invitations
from apps.accounts.models import StaffInvitation, User
from apps.audit.models import AuditLog
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.models_member_units import StaffUnitScope
from apps.makerspaces.staff_role_grants import grant_staff_role
from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import authenticated_client, make_space
from tests.unit_scope_helpers import confine, member_of, refused, units

pytestmark = pytest.mark.django_db(transaction=True)


class World:
    def __init__(self, slug):
        self.space = make_space(slug)
        self.space.enabled_modules = sorted({*(self.space.enabled_modules or []), "email", "membership"})
        self.space.save(update_fields=["enabled_modules"])
        self.boss, self.lead = (staff_account(self.space, f"{slug}-{name}") for name in ("boss", "lead"))
        self.inside, self.outside = units(self.space)
        confine(self.space, self.lead, self.inside)
        self.near = member_of(self.space, "near", self.inside).user
        self.far = member_of(self.space, "far", self.outside).user
        # Staff rows: one inside the lead's unit, one of the other unit, one for the whole space.
        self.rows = {}
        for name, unit in (("in", self.inside), ("out", self.outside), ("all", None)):
            user = staff_account(self.space, f"{slug}-staff-{name}", "inventory_manager")
            if unit:
                confine(self.space, user, unit)
            self.rows[name] = MakerspaceMembership.staff_tracks.get(makerspace=self.space, user=user)

    def url(self, name="admin-staff-roles", **kwargs):
        return reverse(name, kwargs={"makerspace_id": self.space.pk, **kwargs})


@pytest.fixture(autouse=True)
def keys(settings):
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()


def _limit_of(user, space):
    return StaffUnitScope.objects.filter(membership__user=user, makerspace=space).values_list(
        "unit__code", flat=True).first()


def test_a_grant_carries_the_granters_limit_and_never_leaves_the_unit():
    world = World("us4-grant")
    lead, boss = authenticated_client(world.lead), authenticated_client(world.boss)
    body = lambda user: {"user_id": user.pk, "roles": ["inventory_manager"]}
    missing = lead.post(world.url(), {"user_id": 987654321, "roles": ["inventory_manager"]}, format="json")
    far = lead.post(world.url(), body(world.far), format="json")
    assert (far.status_code, far.json()) == (missing.status_code, missing.json())
    assert not MakerspaceMembership.staff_tracks.filter(user=world.far).exists()

    granted = lead.post(world.url(), body(world.near), format="json")
    assert granted.status_code == 201, granted.content
    assert _limit_of(world.near, world.space) == "IN"
    assert AuditLog.objects.filter(action="staff.unit_scope_changed", actor=world.lead).count() == 1
    whole = boss.post(world.url(), body(world.far), format="json")
    assert whole.status_code == 201 and _limit_of(world.far, world.space) is None


def test_the_staff_list_and_every_staff_action_stop_at_the_unit():
    world = World("us4-rows")
    lead, boss = authenticated_client(world.lead), authenticated_client(world.boss)
    listed = lead.get(world.url()).json()
    assert {row["user_id"] for row in listed["results"]} == {world.lead.pk, world.rows["in"].user_id}
    assert listed["policy"]["limited_to"] == ["IN"]
    everyone = boss.get(world.url()).json()
    assert everyone["count"] == 5 and everyone["policy"]["limited_to"] == []

    for name in ("out", "all"):
        key = {"membership_id": world.rows[name].pk}
        answers = [
            lead.patch(world.url("admin-staff-roles-detail", **key), {"roles": ["event_manager"]}, format="json"),
            lead.post(world.url("admin-staff-roles-revoke", **key), {"reason": "x"}, format="json"),
            lead.post(world.url("admin-staff-roles-restore", **key), format="json"),
            lead.post(world.url("admin-staff-roles-mfa-reset", **key), {"reason": "lost"}, format="json"),
        ]
        assert [row.status_code for row in answers] == [404] * 4, [row.content for row in answers]
        world.rows[name].refresh_from_db()
        assert world.rows[name].status == "active"
    mine = {"membership_id": world.rows["in"].pk}
    assert refused(lead.post(world.url("admin-staff-roles-mfa-reset", **mine), {"reason": "lost"}, format="json"))
    changed = lead.patch(world.url("admin-staff-roles-detail", **mine), {"roles": ["event_manager"]}, format="json")
    assert changed.status_code == 200, changed.content
    assert _limit_of(world.rows["in"].user, world.space) == "IN"
    other = {"membership_id": world.rows["out"].pk}
    assert boss.post(world.url("admin-staff-roles-revoke", **other), {"reason": "x"}, format="json").status_code == 200


def test_invitations_carry_the_limit_and_a_limited_manager_sees_only_their_own_units():
    world = World("us4-invite")
    lead, boss = authenticated_client(world.lead), authenticated_client(world.boss)
    invite = lambda api, email: api.post(world.url(), {"email": email, "roles": ["inventory_manager"]}, format="json")
    mine = invite(lead, "near@example.test").json()["invitation_id"]
    theirs = invite(boss, "wide@example.test").json()["invitation_id"]
    bulk = lead.post(world.url("admin-staff-roles-bulk-invite"),
                     {"invites": [{"email": "bulk@example.test", "roles": ["inventory_manager"]}]}, format="json")
    assert bulk.status_code == 201, bulk.content
    limited = StaffInvitation.objects.filter(pk__in=[mine, *bulk.json()["invitation_ids"]])
    assert [row.limits_snapshot["unit_id"] for row in limited] == [world.inside.pk] * 2
    assert StaffInvitation.objects.get(pk=theirs).limits_snapshot == {}

    listed = {row["id"] for row in lead.get(world.url("admin-staff-invitations")).json()["results"]}
    assert listed == {mine, *bulk.json()["invitation_ids"]}
    assert boss.get(world.url("admin-staff-invitations")).json()["count"] == 3
    for action in ("revoke", "resend"):
        url = world.url(f"admin-staff-invitation-{action}", invitation_id=theirs)
        assert lead.post(url).status_code == 404
    assert StaffInvitation.objects.get(pk=theirs).revoked_at is None

    again = lead.post(world.url("admin-staff-invitation-resend", invitation_id=mine))
    assert again.status_code < 300, again.content
    newest = StaffInvitation.objects.order_by("-pk").first()  # the address itself is stored encrypted
    assert newest.pk != mine
    assert newest.limits_snapshot["unit_id"] == world.inside.pk


def test_an_accepted_invitation_is_limited_and_a_wider_one_dies_with_its_senders_access():
    world = World("us4-accept")
    role = [world.space.roles.get(slug="inventory_manager")]
    row, _raw = invitations.issue(world.lead, world.space.pk, email="x@example.test", roles=["inventory_manager"])
    invitee = User.objects.create_user("us4-invitee", email="x@example.test", access_status="active")
    grant_staff_role(makerspace=world.space, user=invitee, roles=role, actor=world.lead,
                     unit_limits=row.limits_snapshot)
    assert _limit_of(invitee, world.space) == "IN"

    wide, _raw = invitations.issue(world.boss, world.space.pk, email="y@example.test", roles=["inventory_manager"])
    confine(world.space, world.boss, world.inside)
    second = User.objects.create_user("us4-second", email="y@example.test", access_status="active")
    with pytest.raises(Exception) as refusal:
        grant_staff_role(makerspace=world.space, user=second, roles=role, actor=world.boss,
                         unit_limits=wide.limits_snapshot)
    assert refusal.value.detail["code"] == "unit_scope_forbids"
    assert not MakerspaceMembership.staff_tracks.filter(user=second).exists()


def test_a_space_without_unit_limits_works_as_before():
    space = make_space("us4-plain")
    manager = staff_account(space, "us4-plain-manager")
    from tests.rbac_f6_helpers import community_member
    person = community_member(space, "plain").user
    url = reverse("admin-staff-roles", kwargs={"makerspace_id": space.pk})
    api = authenticated_client(manager)
    assert api.post(url, {"user_id": person.pk, "roles": ["inventory_manager"]}, format="json").status_code == 201
    assert not StaffUnitScope.objects.filter(makerspace=space).exists()
    assert api.get(url).json()["policy"]["limited_to"] == []


def test_a_superadmin_grants_whole_space_access():
    world = World("us4-root")
    root = User.objects.create_superuser("us4-root-admin", "us4-root@example.test", None)
    grant_staff_role(makerspace=world.space, user=world.far, actor=root,
                     roles=[world.space.roles.get(slug="inventory_manager")])
    assert _limit_of(world.far, world.space) is None
