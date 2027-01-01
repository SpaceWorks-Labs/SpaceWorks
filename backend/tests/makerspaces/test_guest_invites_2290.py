"""aud-security-3-r3 F1, F2, F3 (decision 2290): inviting, paying with the same id, and taking an invitation back never
tell a member whether an address has an account."""
from datetime import timedelta

import pytest
from django.core.cache import caches
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.makerspaces import guest_pass_sponsoring as sponsoring
from apps.makerspaces.constants import SPONSOR_GUEST_INVITES_PER_DAY
from apps.makerspaces.guest_pass_invites import places_used
from apps.makerspaces.guest_pass_sweeps import run_guest_pass_sweeps
from apps.makerspaces.models import DayPassProduct, GuestPass, GuestPassInvite, GuestPassPolicy
from tests.makerspaces.guest_invite_help import settle_invites
from tests.makerspaces.test_guest_pass_api import _member, _on
from tests.makerspaces.test_membership_j1 import user
from tests.return_helpers import authenticated_client, make_space

pytestmark = pytest.mark.django_db
KINDS = ["known", "unknown", "ineligible"]


class World:
    def __init__(self):
        self.clear_limits()
        self.space = _on(make_space("invites-2290"))
        self.sponsor = _member(self.space, "inv-sponsor")
        self.guest = user("inv-known")
        self.addresses = {"known": self.guest.email, "unknown": "nobody@example.test",
                          "ineligible": _member(self.space, "inv-member").email}

    @staticmethod
    def clear_limits():
        for name in caches.settings:
            caches[name].clear()

    def post(self, route, body, who=None, args=()):
        answer = authenticated_client(who or self.sponsor).post(
            reverse(route, args=[self.space.pk, *args]), body, format="json")
        return answer.status_code, answer.json()

    def invite(self, email, who=None, **extra):
        answer = self.post("member-sponsored-guests", {"email": email, **extra}, who)
        settle_invites()
        return answer

    def take_back(self, email):
        answer = self.post("member-sponsored-invite-withdraw", {"email": email})
        settle_invites()
        return answer

    def listed(self):
        rows = authenticated_client(self.sponsor).get(reverse("member-sponsored-invites", args=[self.space.pk])).json()
        return [row["email"] for row in rows]

    def places(self):
        return places_used(self.sponsor, self.space, timezone.now())


@pytest.fixture
def world():
    return World()


# --- F1 ----------------------------------------------------------------------------------------------------------

def _answers_after(kind_to_answer):
    first, *rest = kind_to_answer.values()
    assert all(answer == first for answer in rest), kind_to_answer


def test_a_day_pass_bought_with_the_invitations_id_answers_the_same_for_every_address(world):
    product = DayPassProduct.objects.create(makerspace=world.space, name="Day", amount=0)
    answers = {}
    for kind in KINDS:
        assert world.invite(world.addresses[kind], operation_id=f"x-{kind}")[0] == 202
        answers[kind] = world.post("member-day-pass-purchase", {"operation_id": f"x-{kind}"}, args=[product.pk])
        world.take_back(world.addresses[kind])
    _answers_after(answers)
    assert not GuestPass.objects.filter(makerspace=world.space, operation_id__isnull=False).exists()


def test_another_member_who_uses_the_same_id_gets_the_same_answer(world):
    other, answers = _member(world.space, "inv-other"), {}
    for kind in KINDS:
        world.invite(world.addresses[kind], operation_id=f"y-{kind}")
        answers[kind] = world.invite(f"friend-{kind}@example.test", who=other, operation_id=f"y-{kind}")
        world.take_back(world.addresses[kind])
        GuestPassInvite.objects.filter(invited_by=other).delete()
    _answers_after(answers)


def test_a_repeated_invitation_creates_one_pass(world):
    for _ in range(2):
        assert world.invite(world.guest.email, operation_id="again")[0] == 202
    assert GuestPass.objects.filter(makerspace=world.space).count() == 1
    assert GuestPassInvite.objects.filter(makerspace=world.space).count() == 1


# --- F2 ----------------------------------------------------------------------------------------------------------

def test_the_request_costs_the_same_and_queues_one_task_for_every_address(world, monkeypatch):
    queued, counts = [], {}
    monkeypatch.setattr(sponsoring, "queue", lambda invite: queued.append(invite.pk))
    client = authenticated_client(world.sponsor)
    url = reverse("member-sponsored-guests", args=[world.space.pk])
    client.get(url)  # warm what the first request of a session reads
    GuestPassPolicy.objects.filter(makerspace=world.space).update(max_concurrent_guests_per_sponsor=9)
    for kind in ("warm-up", *KINDS):
        with CaptureQueriesContext(connection) as queries:
            assert client.post(url, {"email": world.addresses.get(kind, "warm@example.test")}, format="json").status_code == 202
        counts[kind] = len(queries)
    assert len({counts[kind] for kind in KINDS}) == 1, counts
    assert len(queued) == len(set(queued)) == 4
    assert not GuestPass.objects.filter(makerspace=world.space).exists()


def test_settling_twice_gives_one_pass_and_one_notice(world, monkeypatch):
    sent = []
    monkeypatch.setattr("apps.audit.services.record", _recording(sent))
    world.post("member-sponsored-guests", {"email": world.guest.email})
    invite = GuestPassInvite.objects.get(makerspace=world.space)
    for _ in range(2):
        sponsoring.settle_invite(invite.pk)
    GuestPassInvite.objects.filter(pk=invite.pk).update(settled_at=None)  # a second delivery of the same task
    sponsoring.settle_invite(invite.pk)
    assert GuestPass.objects.filter(makerspace=world.space).count() == 1
    assert sent.count("membership.guest_pass_issued") == 1


def _recording(sent):
    from apps.audit import services
    real = services.record

    def record(actor, action, *args, **kwargs):
        sent.append(action)
        return real(actor, action, *args, **kwargs)
    return record


def test_the_worker_checks_again_that_the_sponsor_may_invite(world):
    world.post("member-sponsored-guests", {"email": world.guest.email})
    world.sponsor.makerspace_memberships.filter(makerspace=world.space).update(status="revoked")
    settle_invites()
    assert not GuestPass.objects.filter(makerspace=world.space).exists()


def test_a_walk_in_record_with_that_address_gets_no_pass(world):
    walk_in = user("inv-walk-in")
    type(walk_in).objects.filter(pk=walk_in.pk).update(is_walk_in=True)
    assert world.invite(walk_in.email)[0] == 202
    assert not GuestPass.objects.filter(makerspace=world.space).exists()


# --- F3 ----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("kind", KINDS)
def test_taking_back_answers_the_same_and_frees_the_place(world, kind):
    world.invite(world.addresses[kind])
    assert (world.places(), world.listed()) == (1, [world.addresses[kind]])
    status, body = world.take_back(world.addresses[kind].upper())
    assert (status, set(body)) == (202, {"detail"})
    assert body == world.take_back("never-invited@example.test")[1]
    assert (world.places(), world.listed()) == (0, [])
    assert not GuestPass.objects.filter(makerspace=world.space, status__in=GuestPass.LIVE_STATUSES).exists()
    assert AuditLog.objects.filter(makerspace=world.space, action="membership.guest_invite_withdrawn").count() == 1


def test_a_guest_who_took_part_keeps_the_pass(world):
    world.invite(world.guest.email)
    GuestPass.objects.filter(makerspace=world.space).update(status="active")
    assert world.listed() == []  # they are in the list of guests now
    assert world.take_back(world.guest.email)[0] == 202
    assert GuestPass.objects.get(makerspace=world.space).status == "active"
    assert world.places() == 1


def test_one_member_cannot_take_back_what_another_invited(world):
    world.invite(world.guest.email)
    other = _member(world.space, "inv-thief")
    assert world.post("member-sponsored-invite-withdraw", {"email": world.guest.email}, other)[0] == 202
    settle_invites()
    assert GuestPass.objects.get(makerspace=world.space).status == "issued" and world.places() == 1


def test_inviting_and_taking_back_in_turn_ends_at_the_daily_limit(world):
    for number in range(SPONSOR_GUEST_INVITES_PER_DAY):
        world.clear_limits()
        assert world.invite(f"nobody{number}@example.test")[0] == 202
        world.take_back(f"nobody{number}@example.test")
    world.clear_limits()
    status, body = world.invite("one-more@example.test")
    assert (status, body["code"]) == (400, "sponsor_daily_invites")


def test_the_typed_address_is_deleted_when_the_day_is_over(world):
    world.invite(world.addresses["unknown"])
    run_guest_pass_sweeps(now=timezone.now() + timedelta(days=2))
    assert not GuestPassInvite.objects.exists()


def test_the_sweep_settles_what_the_queue_missed(world):
    world.post("member-sponsored-guests", {"email": world.guest.email})
    GuestPassInvite.objects.update(created_at=timezone.now() - timedelta(minutes=6))
    run_guest_pass_sweeps()
    assert GuestPass.objects.filter(makerspace=world.space, holder=world.guest).count() == 1


def test_ended_invitations_of_one_space_that_fail_do_not_hold_up_the_others(monkeypatch):
    from apps.operations import sweep_isolation

    spaces = [_on(make_space(f"ended-invites-{number}")) for number in range(3)]
    inviter, ended = user("inv-ended"), timezone.now() - timedelta(hours=1)
    for space in spaces:
        GuestPassInvite.objects.create(makerspace=space, invited_by=inviter, origin="staff", invite_key="k" * 64,
                                       day=ended.date(), valid_until=ended)
    real = sponsoring.ended_invites

    class Broken:
        def delete(self):
            raise RuntimeError("broken space")

    class Rows:
        def __init__(self, now):
            self.rows = real(now)

        def order_by(self, *fields):
            return self.rows.order_by(*fields)

        def filter(self, makerspace_id):
            return Broken() if makerspace_id == spaces[1].pk else self.rows.filter(makerspace_id=makerspace_id)

    monkeypatch.setattr(sponsoring, "ended_invites", Rows)
    with sweep_isolation.collect() as failures:
        run_guest_pass_sweeps()
    assert failures.summary == "failed=1 job=makerspaces.ended_guest_invites first_error=RuntimeError"
    assert list(GuestPassInvite.objects.values_list("makerspace_id", flat=True)) == [spaces[1].pk]
