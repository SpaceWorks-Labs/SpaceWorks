import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.makerspaces.models import MembershipErasureRequest
from apps.payments.area_queue import area_payments
from apps.payments.models import RefundCase
from apps.payments.offline_claims import submit_claim
from apps.payments.refund_case_access import get_visible_case
from apps.payments.services_refund_decisions import decline_case
from tests.l5_local.helpers import switch
from tests.parity_0120.o_b3p2.test_unit_money_and_leagues_o_b3p2 import _charge, _setup
from tests.return_helpers import authenticated_client


pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def test_host(settings):
    settings.INFRA_HOSTS = {*settings.INFRA_HOSTS, "testserver"}


@pytest.mark.parametrize("route", ["paid-claim-list", "payment-area-claims"])
def test_claim_lists_omit_payers_outside_staff_scope(route):
    space, _, staff, (inside, outside, _), _ = _setup("fx-claim-scope")
    switch(space, "billing.offline_claims")
    mine, theirs = (_charge(space, member) for member in (inside, outside))
    for payment in (mine, theirs):
        submit_claim(payment, claimant=payment.member, reference=f"bank-{payment.pk}", paid_on=timezone.localdate())
    response = authenticated_client(staff).get(reverse(route, args=[space.pk]))
    assert response.status_code == 200
    assert [row["payment_id"] for row in response.json()["results"]] == [mine.pk]
    assert list(area_payments(staff, space.pk).values_list("pk", flat=True)) == [mine.pk]


def test_refund_decision_rechecks_visibility_of_previously_loaded_case():
    space, manager, staff, (_, outside, _), _ = _setup("fx-refund-scope")
    case = RefundCase.objects.create(payment=_charge(space, outside), kind=RefundCase.Kind.REQUEST,
                                     area=RefundCase.Area.MEMBERSHIP)
    loaded = get_visible_case(manager, space.pk, case.pk)
    with pytest.raises(NotFound) as refused:
        decline_case(loaded, actor=staff, note="Out of scope")
    assert (refused.value.status_code, refused.value.get_codes()) == (404, "not_found")
    case.refresh_from_db()
    assert case.status in RefundCase.ACTIVE_STATUSES


def test_erasure_queue_omits_members_outside_staff_scope():
    space, _, staff, (inside, outside, _), _ = _setup("fx-erasure-scope")
    switch(space, "membership.erasure")
    mine = MembershipErasureRequest.objects.create(makerspace=space, membership=inside)
    MembershipErasureRequest.objects.create(makerspace=space, membership=outside)
    response = authenticated_client(staff).get(reverse("admin-membership-erasure-requests", args=[space.pk]))
    assert response.status_code == 200
    assert [row["id"] for row in response.json()["results"]] == [mine.pk]  # the queue is paginated


def test_member_record_writer_enforces_the_member_scope_after_admission():
    from apps.makerspaces.membership_records import update_record
    from apps.makerspaces.models import MembershipRecord
    from django.http import Http404

    space, _, staff, (inside, outside, _), _ = _setup("fx-member-record")
    switch(space, "membership.records")
    update_record(staff, inside, {"staff_notes": "Allowed"})
    assert MembershipRecord.objects.get(membership=inside).staff_notes == "Allowed"

    response = authenticated_client(staff).put(reverse("admin-membership-record", args=[outside.pk]),
                                               {"staff_notes": "Out of scope"}, format="json")
    assert (response.status_code, response.data["code"]) == (404, "not_found")
    with pytest.raises(Http404):
        update_record(staff, outside, {"staff_notes": "Out of scope"})
    assert not MembershipRecord.objects.filter(membership=outside).exists()


def test_machine_charge_authority_does_not_use_a_foreign_job_to_answer_scope(monkeypatch):
    from decimal import Decimal
    from apps.machines import role_scope
    from apps.payments.models import Payment
    from apps.payments.reconciliation_authority import _require_machine_scope
    from rest_framework.exceptions import PermissionDenied
    from tests.machines.eta_helpers import job, world
    from tests.return_helpers import make_space

    foreign_job = job(world("fx-foreign-job", machines=1))
    owner = make_space("fx-job-payment")
    # A broad grant in the job's real tenant must never authorize the other tenant's charge.
    monkeypatch.setattr(role_scope, "scoped_service_requests", lambda actor, rows, space_ids: rows)
    monkeypatch.setattr(role_scope, "manage_scopes_for", lambda *args: {})
    payment = Payment(makerspace=owner, subject_id=foreign_job.pk, subject_type=Payment.SubjectType.MACHINE_SERVICE_REQUEST,
                      amount=Decimal("10"), currency="usd")
    with pytest.raises(PermissionDenied) as refused:
        _require_machine_scope(object(), [payment])
    assert (refused.value.status_code, refused.value.get_codes()) == (403, "permission_denied")


def test_concurrent_merge_starts_leave_only_one_open_intent():
    from threading import Barrier
    from django.db import close_old_connections
    from apps.accounts.account_merge_proofs import OPEN, start
    from apps.accounts.models_account_merge import AccountMergeIntent as Intent
    from tests.accounts.merge_helpers import person
    from tests.support.concurrency import _BoundedThreadPoolExecutor

    survivor, source = person("fx-merge-survivor"), person("fx-merge-source")
    entrants = Barrier(2, timeout=5)

    def begin():
        close_old_connections()
        try:
            entrants.wait()
            return start(survivor, source.username, Intent.Method.CREDENTIALS).pk
        finally:
            close_old_connections()

    with _BoundedThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.submit(begin), pool.submit(begin)
        started = {first.result(timeout=10), second.result(timeout=10)}

    assert len(started) == 2
    assert Intent.objects.filter(survivor=survivor, pk__in=started, state__in=OPEN).count() == 1
    assert Intent.objects.filter(
        survivor=survivor, pk__in=started, state=Intent.State.CANCELLED,
    ).count() == 1


def test_platform_lookup_does_not_let_an_earlier_platform_username_shadow_a_person():
    from apps.accounts.models import User
    from tests.accounts.merge_helpers import person

    staff = User.objects.create_superuser(username="fx-super-root", password="fx-check-password!")
    User.objects.create_superuser(username="FX-PERSON", password="fx-check-password!")
    member = person("fx-person")
    response = authenticated_client(staff).get(reverse("admin-platform-accounts"), {"username": "fx-person"})
    assert response.status_code == 200
    assert [row["id"] for row in response.json()] == [member.pk]


def test_lost_and_found_claim_decision_conceals_members_outside_staff_scope():
    from apps.makerspaces.models_lost_found import LostFoundItem
    space, _, staff, (_, outside, _), _ = _setup("fx-lost-claim")
    switch(space, "membership.lost_found")
    item = LostFoundItem.objects.create(makerspace=space, description="Found item", found_on=timezone.localdate(),
                                        claim_requested_by=outside.user, claim_requested_at=timezone.now())
    url = reverse("admin-lost-found-claim-decline", args=[space.pk, item.pk])
    response = authenticated_client(staff).post(url, {}, format="json")
    assert (response.status_code, response.json()["code"]) == (404, "not_found")
    item.refresh_from_db()
    assert item.claim_requested_by_id == outside.user_id
