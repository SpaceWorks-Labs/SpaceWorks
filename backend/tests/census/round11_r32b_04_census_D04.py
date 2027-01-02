"""Round 32 lane B shard 04 (decisions 627, 760, 975, 1016): membership admission request lifetimes (ELAPSED days / the request's own ``expires_at``).

World: a fresh space + manager + applicant per call, configured the way ``tests/makerspaces/test_membership_admission_matrix._setup`` does (unique names so a case may build several).

* ``membership_admission._prepare``  (through ``request_membership``) ``expires_at = now + request_expiry_days`` and ``form_completed_at = now``.
* ``membership_admission.advance``  a request is expired when ``expires_at <= now`` (the boundary instant refuses, one microsecond of life left does not).
* ``membership_admission_changes.request_changes``  stamps ``changes_requested_at = now`` and restarts ``expires_at = now + request_expiry_days``.
* ``membership_admission_changes.resubmit``  refused when ``expires_at <= now``; one microsecond earlier it re-queues the request.
* ``membership_admission_payments.resume_after_payment``  a settled payment on an awaiting-payment request closes it as expired when ``expires_at <= now`` and activates it otherwise.
* ``notifications_p2_members.request_eligible``  a pending-application notice is deliverable while ``expires_at > now`` (one microsecond of life left delivers, the boundary instant does not).
* ``membership_vouching.vouch_for_request``  request expiry is ``expires_at <= now``; voucher tenure is satisfied at exactly ``min_tenure_days`` and refused one microsecond short.
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from decimal import Decimal
from uuid import uuid4

import pytest
from django.db import transaction

from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def admission(mode="approval", paid=False, timing="after_activation", **overrides):
    from apps.makerspaces import membership_services
    from apps.makerspaces.membership_admission_settings import update_settings
    from apps.makerspaces.models import MembershipPlan
    from tests.makerspaces.test_membership_j1 import manager, space, user
    tag = uuid4().hex[:8]
    makerspace = space("adm-" + tag)
    makerspace.enabled_modules = sorted(set(makerspace.enabled_modules or []) | {"membership"})
    makerspace.enabled_features = sorted(set(makerspace.enabled_features or []) | {"charges.enabled", "charges.membership"})
    makerspace.save(update_fields=["enabled_modules", "enabled_features"])
    actor, applicant = manager(makerspace, "mgr-" + tag), user("app-" + tag)
    plan = MembershipPlan.objects.create(makerspace=makerspace, name="Plan " + tag, interval="monthly",
                                         amount=Decimal("20.00") if paid else Decimal("0.00"), currency="usd")
    update_settings(actor, makerspace, {"join_mode": mode, "payment_timing": timing, "default_plan": plan, **overrides})
    makerspace.refresh_from_db()
    return makerspace, actor, applicant, membership_services


def apply_for(makerspace, applicant, services):
    from apps.makerspaces.models import MembershipRequest
    services.request_membership(applicant, makerspace)
    return MembershipRequest.objects.get(makerspace=makerspace, user=applicant)


def expiry_days(makerspace):
    from apps.makerspaces.membership_admission_settings import settings_for
    return timedelta(days=settings_for(makerspace).request_expiry_days)


def set_expiry(row, at):
    from apps.makerspaces.models import MembershipRequest
    MembershipRequest.objects.filter(pk=row.pk).update(expires_at=at)
    row.refresh_from_db()
    return row


def code(refusal):
    return refusal.value.detail["code"]


def prepare(case, patch):
    makerspace, _, applicant, services = admission()
    freeze(patch, case.now)
    row = apply_for(makerspace, applicant, services)
    assert (row.expires_at, row.form_completed_at) == (case.now + expiry_days(makerspace), case.now), case.name


def advance(case, patch):
    from apps.makerspaces.membership_admission import advance as run
    from apps.makerspaces.membership_admission_settings import AdmissionError, settings_for
    makerspace, actor, applicant, services = admission()
    row = apply_for(makerspace, applicant, services)
    freeze(patch, case.now)
    set_expiry(row, case.now)
    with transaction.atomic(), pytest.raises(AdmissionError) as refusal:
        run(actor, row, settings_for(makerspace))
    assert code(refusal) == "membership_request_expired", case.name
    set_expiry(row, case.now + EDGE)
    with transaction.atomic():
        assert run(actor, row, settings_for(makerspace)).pk == row.pk, case.name


def changes(case, patch):
    from apps.makerspaces.membership_admission_changes import request_changes
    from tests.makerspaces.l4_helpers import features_on
    makerspace, actor, applicant, services = admission()
    features_on(makerspace, "ask_changes")
    row = apply_for(makerspace, applicant, services)
    freeze(patch, case.now)
    out = request_changes(actor, row, "Please fix the form")
    assert (out.changes_requested_at, out.expires_at) == (case.now, case.now + expiry_days(makerspace)), case.name


def resubmit(case, patch):
    from apps.makerspaces.membership_admission_changes import request_changes, resubmit as run
    from apps.makerspaces.membership_admission_settings import AdmissionError
    from tests.makerspaces.l4_helpers import features_on
    makerspace, actor, applicant, services = admission()
    features_on(makerspace, "ask_changes")
    row = apply_for(makerspace, applicant, services)
    request_changes(actor, row, "Please fix the form")
    freeze(patch, case.now)
    set_expiry(row, case.now)
    with pytest.raises(AdmissionError) as refusal:
        run(applicant, row)
    assert code(refusal) == "membership_request_expired", case.name
    set_expiry(row, case.now + EDGE)
    assert run(applicant, row).state == "requested", case.name


def resume(case, patch):
    from apps.audit.models import AuditLog
    from apps.makerspaces import membership_plan_promise
    from apps.makerspaces.membership_admission_payments import resume_after_payment
    from apps.payments.models import Payment
    from tests.makerspaces.test_membership_j1 import member_role
    for expired in (True, False):
        makerspace, actor, applicant, services = admission(paid=True, timing="before_activation")
        row = apply_for(makerspace, applicant, services)
        services.approve_request(actor, row, member_role(makerspace))
        row.refresh_from_db()
        assert row.state == "awaiting_payment", (case.name, row.state)
        Payment.objects.filter(pk=row.admission_payment_id).update(status="paid_offline")  # settled, without the reconciler's own resume hook
        freeze(patch, case.now)
        set_expiry(row, case.now if expired else case.now + EDGE)
        if expired:  # the time to pay is over too, not only the application's own expiry
            # A charge's due date cannot be changed (a trigger), so the deadline itself is stood at now.
            patch.setattr(membership_plan_promise, "deadline", lambda _payment: case.now)
        out = resume_after_payment(row.admission_payment_id)
        row.refresh_from_db()
        if expired:
            assert out is not None and row.state != "active", (case.name, row.state)
            assert AuditLog.objects.filter(makerspace=makerspace, action="membership.payment_after_expiry").exists(), case.name
        else:
            assert row.state == "active", (case.name, row.state)


def voucher_for(makerspace, activated_at):
    from apps.makerspaces.models import MakerspaceMembership
    from tests.makerspaces.test_membership_j1 import member_role, user
    voucher = user("vch-" + uuid4().hex[:8])
    membership = MakerspaceMembership.objects.create(makerspace=makerspace, user=voucher, assigned_role=member_role(makerspace),
                                                     role="custom", status="active", activated_at=activated_at)
    return voucher, membership


def vouch(case, patch):
    from apps.makerspaces.membership_admission_settings import AdmissionError, settings_for
    from apps.makerspaces.membership_vouching import vouch_for_request
    from apps.makerspaces.models import MakerspaceMembership, MembershipVouch
    makerspace, _, applicant, services = admission("vouch", vouches_required=2)
    row = apply_for(makerspace, applicant, services)
    tenure = timedelta(days=settings_for(makerspace).voucher_min_tenure_days)
    freeze(patch, case.now)
    voucher, membership = voucher_for(makerspace, case.now - tenure + EDGE)
    with pytest.raises(AdmissionError) as refusal:
        vouch_for_request(voucher, row)
    assert code(refusal) == "membership_voucher_tenure", case.name
    MakerspaceMembership.objects.filter(pk=membership.pk).update(activated_at=case.now - tenure)
    vouch_for_request(voucher, row)
    assert MembershipVouch.objects.filter(request=row, voucher=voucher).count() == 1, case.name
    late, _ = voucher_for(makerspace, case.now - tenure - timedelta(days=1))
    set_expiry(row, case.now)
    with pytest.raises(AdmissionError) as refusal:
        vouch_for_request(late, row)
    assert code(refusal) == "membership_request_expired", case.name
    set_expiry(row, case.now + EDGE)
    vouch_for_request(late, row)
    assert MembershipVouch.objects.filter(request=row).count() == 2, case.name


def eligible(case, patch):
    from apps.makerspaces.notifications_p2_members import request_eligible, request_revision
    makerspace, _actor, applicant, services = admission()
    row = apply_for(makerspace, applicant, services)
    envelope = NS(event="request_pending", stream="membership", audience="member", recipient_id=applicant.pk, makerspace_id=makerspace.pk,
                  source_id=row.pk, revision=request_revision(row, "request_pending"))
    for at, expected in ((case.now - EDGE, True), (case.now, False)):
        set_expiry(row, case.now)
        freeze(patch, at)
        assert request_eligible(envelope) is expected, (case.name, at)


_A = "makerspaces.membership_admission"
CASES = {
    key("makerspaces.notifications_p2_members", "request_eligible"): eligible,
    key(_A, "_prepare"): prepare,
    key(_A, "advance"): advance,
    key(_A + "_changes", "request_changes"): changes,
    key(_A + "_changes", "resubmit"): resubmit,
    key(_A + "_payments", "resume_after_payment"): resume,
    key("makerspaces.membership_vouching", "vouch_for_request"): vouch,
}
TRANSACTIONAL_CASES = set(CASES)
