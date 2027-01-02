"""Quiz, pledge, and organization invitation retries preserve their durable results."""
from decimal import Decimal
from hashlib import sha256
from uuid import UUID

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.forms_quiz.models import QuizAttempt
from apps.organizations.models import OrganizationInvitation
from apps.payments.donations.models import Donation, DonationPledge
from apps.payments.models import Payment
from tests.census.adapters.d02_http import request
from tests.census.adapters.d02_replay import prepare_replay, world_for
from tests.census.effects_census_D02 import effects, unchanged
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.census.guard_census_D07 import no_domain_writes
from tests.census.inventory_census_D07 import answer
from tests.forms_quiz.test_quiz_endpoints import create, world as quiz_world  # noqa: F401
from tests.l18_local.helpers import setup as donation_space
from tests.modules.switch_matrix_helpers import live_space
from tests.organizations.test_flow_member_org_routes_gmem3 import _world as organization_world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract, pytest.mark.area_audit]
CASES = (
    "apps.forms_quiz.views_member.MemberAttemptsView:POST",
    "apps.organizations.views_admin.OrganizationInvitationListCreateView:POST",
    "apps.payments.donations.views_public.PledgeCreateView:POST",
)


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_quiz_attempt_replays_one_grade_and_refuses_changed_answers(quiz_world, transport):
    space, _staff, staff_client, member, _member_client = quiz_world
    quiz = create(staff_client, space, max_attempts=2)
    world = world_for(space, member)
    path = reverse("member-quiz-attempts", args=[space.pk, quiz["id"]])
    attempt = request(world, path, transport=transport, values={
        "answers": {"c1": {"option_id": "a"}, "y1": False}, "revision": quiz["revision"],
    })
    changed = attempt.changed({("answers", "y1"): True})
    assert changed.headers == attempt.headers
    rows = QuizAttempt.objects.filter(quiz_id=quiz["id"], membership__user=member)
    audits = AuditLog.objects.filter(makerspace=space, actor=member, action="quiz.attempt_submitted")
    assert rows.count() == audits.count() == 0

    first = attempt.send()
    assert answer(first) == (201, None), first.data
    row = rows.get()
    assert (first.data["id"], row.number, row.quiz_revision, row.status, row.operation_id) == (
        row.pk, 1, quiz["revision"], QuizAttempt.Status.FAILED, UUID(attempt.headers["HTTP_IDEMPOTENCY_KEY"]))
    assert len(row.operation_digest) == 64 and audits.get().target_id == str(row.pk)

    before = attempt.effects()
    replay = attempt.send()
    assert answer(replay) == (201, None) and replay.data == first.data
    unchanged(before)
    conflict = changed.send()
    assert answer(conflict) == (409, "idempotency_conflict"), conflict.data
    assert rows.count() == audits.count() == 1
    unchanged(before)


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_public_pledge_replays_one_schedule_and_refuses_changed_amount(transport):
    space, _manager, donor = donation_space("d02-pledge", "finance.recurring_donations",
                                            "charges.enabled", "charges.donations")
    world = world_for(space, donor)
    pledge = request(world, reverse("public-donation-pledges", args=[space.slug]), transport=transport,
                     values={"amount": "100", "interval": "monthly"})
    changed = pledge.changed({"amount": "200"})
    assert changed.headers == pledge.headers
    rows = DonationPledge.objects.filter(makerspace=space, donor=donor)
    audits = AuditLog.objects.filter(makerspace=space, actor=donor, action="pledge.created")
    assert rows.count() == audits.count() == 0

    first = pledge.send()
    assert answer(first) == (201, None), first.data
    row = rows.get()
    assert (first.data["id"], first.data["manage_token"], row.amount, row.interval, row.status) == (
        row.pk, "", Decimal("100"), "monthly", "active")
    assert row.starts_on == row.next_due_on and row.idempotency_key == pledge.headers["HTTP_IDEMPOTENCY_KEY"]
    assert len(row.request_fingerprint) == 64 and audits.get().target_id == str(row.pk)
    assert not Donation.objects.filter(makerspace=space).exists()
    assert not Payment.objects.filter(makerspace=space).exists()

    before = pledge.effects()
    replay = pledge.send()
    assert answer(replay) == (200, None) and replay.data == first.data
    unchanged(before)
    conflict = changed.send()
    assert answer(conflict) == (400, "idempotency_key_reused"), conflict.data
    assert rows.count() == audits.count() == 1
    unchanged(before)


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_organization_invitation_replays_without_redisclosing_token_and_refuses_changed_expiry(transport):
    organization, actor, _plain, _stranger = organization_world("d02-organization-invitation")
    space = live_space("d02-org-session", {"member_accounts"})
    world = world_for(space, actor, organization=organization)
    route = "admin-organization-invitations"
    path = reverse(route, args=[organization.pk])
    values = {"governance_actions": [], "granted_actions": [], "expires_in_days": 7, "invitee_email": ""}
    invite = (request if transport == "browser" else prepare_replay)(world, path, transport=transport, values=values)
    changed = invite.changed({"expires_in_days": 8})
    assert changed.headers == invite.headers and invite.headers["HTTP_IDEMPOTENCY_KEY"]
    rows = OrganizationInvitation.objects.filter(organization=organization)
    audits = AuditLog.objects.filter(actor=actor, action="organization.invitation_created",
                                    meta__organization_id=organization.pk)
    assert rows.count() == audits.count() == 0

    if transport == "native":
        # A native member session cannot use organization-delegated authority.
        before = effects()
        for probe in (invite, invite, changed):
            with no_domain_writes(route_name=route):
                refused = probe.send()
            assert answer(refused) == (403, "permission_denied"), refused.data
        assert rows.count() == audits.count() == 0
        unchanged(before)
        return

    first = invite.send()
    assert answer(first) == (201, None), first.data
    row = rows.get()
    assert (first.data["id"], row.created_by_id, row.governance_actions, row.granted_actions) == (row.pk, actor.pk, [], [])
    assert sha256(first.data["token"].encode()).hexdigest() == row.token_digest
    assert first["Cache-Control"] == "no-store"
    audit = audits.get()
    assert audit.target_id == str(row.pk) and len(audit.meta["operation"]) == len(audit.meta["fingerprint"]) == 64

    before = invite.effects()
    replay = invite.send()
    assert answer(replay) == (200, None), replay.data
    assert replay.data == {name: value for name, value in first.data.items() if name not in {"token", "redeem_path"}}
    assert replay["Cache-Control"] == "no-store" and first.data["token"] not in replay.content.decode()
    unchanged(before)
    conflict = changed.send()
    assert answer(conflict) == (409, "idempotency_conflict"), conflict.data
    assert rows.count() == audits.count() == 1
    unchanged(before)
