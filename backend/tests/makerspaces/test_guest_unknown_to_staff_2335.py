"""Decision 2335: staff read the typed address until the guest takes part, on every staff surface (PostgreSQL)."""
import pytest
from django.http import Http404
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.card_designs.wallet.guest import token_for
from apps.data_export.subject_selectors import subject_query
from apps.makerspaces.guest_pass_sponsoring import invite_guest
from apps.makerspaces.models import GuestPass, GuestPassInvite, MakerspaceWaiver
from apps.operations.reports_completeness_people import build_guest_passes_export
from apps.presence.views_staff import scoped_account
from tests.makerspaces.guest_invite_help import settle_invites
from tests.makerspaces.l4_helpers import space_with_manager
from tests.makerspaces.test_guest_pass_api import _member, _on
from tests.makerspaces.test_membership_j1 import user
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


@pytest.fixture
def world():
    space, manager = space_with_manager("unknown-guest")
    _on(space)
    sponsor, guest = _member(space, "ug-sponsor"), user("ug-visitor")
    for address in (guest.email, "nobody@example.test"):
        invite_guest(sponsor, space, address)
    settle_invites()
    assert GuestPass.objects.get(makerspace=space).holder_id == guest.pk
    return space, authenticated_client(manager), sponsor, guest


def _roster(client, space, **params):
    return client.get(reverse("admin-guest-passes", args=[space.pk]), params).json()


def _audit(client, space):
    return client.get(reverse("admin-audit-logs"), {"makerspace": space.pk, "action": "membership.guest_pass_issued"}).json()


def test_staff_see_two_typed_addresses_and_nothing_of_the_account(world):
    space, client, sponsor, guest = world
    listed = client.get(reverse("admin-guest-invitations", args=[space.pk])).json()
    assert {row["email"] for row in listed} == {guest.email, "nobody@example.test"}
    shapes = [{key: value for key, value in row.items() if key not in {"id", "email", "created_at"}} for row in listed]
    assert shapes[0] == shapes[1]
    assert _roster(client, space)["count"] == _roster(client, space, q=guest.username)["count"] == 0
    row = GuestPass.objects.get(makerspace=space)
    for name in ("admin-guest-pass-revoke", "admin-guest-pass-waiver"):
        assert client.post(reverse(name, args=[space.pk, row.pk]), {"reason": "x"}, format="json").status_code == 404
    assert list(build_guest_passes_export(space.pk).records) == []
    assert _audit(client, space)["count"] == 0
    assert AuditLog.objects.filter(makerspace=space, action="membership.guest_pass_issued").count() == 1  # still kept


def test_an_invited_address_and_an_unknown_one_get_the_same_answer_from_staff(world):
    space, client, _sponsor, guest = world
    answers = [client.post(reverse("admin-guest-passes", args=[space.pk]), {"holder_email": email}, format="json")
               for email in (guest.email, "nobody@example.test")]
    assert [answer.status_code for answer in answers] == [202, 202]


def test_the_desk_finds_a_new_guest_by_the_code_they_show_and_not_by_name_or_number(world):
    space, client, sponsor, guest = world
    space.enabled_modules = sorted({*space.enabled_modules, "presence"})
    space.save(update_fields=["enabled_modules"])
    type(guest).objects.filter(pk=guest.pk).update(display_name="Vera Visitor")
    search = reverse("admin-presence-check-in-guests", kwargs={"makerspace_id": space.pk})
    code = token_for(GuestPass.objects.get(makerspace=space))
    assert client.get(search, {"q": "Vera"}).json()["results"] == []
    assert [row["id"] for row in client.get(search, {"q": code}).json()["results"]] == [guest.pk]
    assert client.get(search, {"q": code[:-1] + ("0" if code[-1] != "0" else "1")}).json()["results"] == []
    with pytest.raises(Http404):
        scoped_account(space, guest.pk)
    assert scoped_account(space, guest.pk, pass_code=code).pk == guest.pk
    with pytest.raises(Http404):
        scoped_account(space, sponsor.pk + guest.pk, pass_code=code)


def test_the_sponsors_own_export_does_not_name_the_guest_before(world):
    space, _client, sponsor, guest = world
    assert not subject_query(GuestPass, sponsor, space.pk).exists()
    GuestPass.objects.filter(makerspace=space).update(status="active")
    assert subject_query(GuestPass, sponsor, space.pk).count() == 1


def test_the_name_appears_once_the_guest_takes_part(world):
    space, client, _sponsor, guest = world
    GuestPass.objects.filter(makerspace=space).update(status="active")
    assert _roster(client, space)["results"][0]["holder_id"] == guest.pk
    listed = client.get(reverse("admin-guest-invitations", args=[space.pk])).json()
    assert [row["email"] for row in listed] == ["nobody@example.test"]
    assert len(list(build_guest_passes_export(space.pk).records)) == 1 and _audit(client, space)["count"] == 1


def test_staff_take_the_invitation_back_and_the_pass_ends(world, django_capture_on_commit_callbacks):
    space, client, _sponsor, guest = world
    invite = next(row for row in GuestPassInvite.objects.all() if row.email == guest.email)
    with django_capture_on_commit_callbacks(execute=True):
        assert client.post(reverse("admin-guest-invitation-withdraw", args=[space.pk, invite.pk])).status_code == 204
    settle_invites()
    assert GuestPass.objects.get(makerspace=space).status == "revoked"
    assert timezone.now() > GuestPassInvite.objects.get(pk=invite.pk).withdrawn_at


def test_the_day_limit_and_the_mail_health_say_nothing_about_an_address(world):
    """aud-security-3-r5 F3: both addresses count alike, and taking part does not count twice."""
    from apps.integrations.health_status import _email_section
    from apps.integrations.models import EmailLog
    from apps.makerspaces.guest_pass_invites import without_unknown_mail
    from apps.makerspaces.limits_usage import _guest_passes
    from apps.makerspaces.usage_snapshot_grouped import _guest_passes as grouped
    space, _client, _sponsor, guest = world
    assert _guest_passes(space) == 2 and grouped([space]) == {space.pk: 2}
    shown = without_unknown_mail(EmailLog.objects.filter(makerspace=space)).count()
    assert _email_section(space)["total"] == shown
    waiver = MakerspaceWaiver.objects.create(makerspace=space, version="1", body="Be careful", is_active=True)
    GuestPass.objects.filter(makerspace=space, holder=guest).update(
        accepted_waiver=waiver, waiver_version=waiver.version, waiver_accepted_at=timezone.now())
    assert _guest_passes(space) == 2 and grouped([space]) == {space.pk: 2}
