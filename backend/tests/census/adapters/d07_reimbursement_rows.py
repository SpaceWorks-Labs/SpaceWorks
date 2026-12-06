"""Reimbursement programme/request rows built by their real writers (never a raw insert).

``ReimbursementProgramme.initialization_operation_id`` and its digest are writer-owned, and
``GrantRequest.programme`` / ``GrantAward`` / ``ReimbursementClaim`` / ``FinanceAttachment`` only
make sense downstream of the programme, so the sampler cannot invent them (decision 576: one generic
world). This mirrors tests/event_reimbursements/conftest.py ``make_world`` and helpers.py on the
shared census world: the actor is the finance manager, an ordinary member is the participant.
"""
from uuid import uuid4

LABELS = frozenset({
    "event_reimbursements.ReimbursementProgramme", "event_reimbursements.ReimbursementBudgetPool",
    "event_reimbursements.GrantRequest", "event_reimbursements.GrantAward",
    "event_reimbursements.ReimbursementClaim",
})


GRANT_CHAIN = frozenset({"event_reimbursements.GrantRequest", "event_reimbursements.GrantAward",
                         "event_reimbursements.ReimbursementClaim"})


def reimbursement_rows(world):
    from apps.accounts import reauthentication
    from apps.event_reimbursements import programme_workflow
    from apps.event_reimbursements.budget_models import ReimbursementBudgetPool
    from apps.event_reimbursements.config_models import ReimbursementProgramme
    from tests.accounts.test_reauthentication import request as session_request

    held = world.objects.get("event_reimbursements.ReimbursementProgramme")
    if held is not None:
        return world.objects
    event, actor = world.objects["event"], world.actor
    finance = session_request(actor)
    # The census staff actor is MFA-enrolled, so a password-only verify() refuses (a step-up needs a
    # TOTP); stamp the server-side recent-reauth session directly, as the role matrix re-stamps its own.
    reauthentication.stamp(finance)
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    with boundary_tenant_write(world.space.pk):
        creation = programme_workflow.create_or_get(request=finance, event_id=event.pk, data={
            "operation_id": uuid4(), "expected_version": 0, "currency": "INR",
            "initial_total_minor": 1000000, "initial_settings": {}})
        programme = ReimbursementProgramme.objects.get(pk=creation["id"])
        pool = ReimbursementBudgetPool.objects.get(pk=creation["pool_id"])
        programme_workflow.configure(request=finance, event_id=event.pk, data={
            "operation_id": uuid4(), "expected_version": programme.version,
            "policy_revision": programme.finance_policy_revision, "settings": {"enabled": True},
            "pool_id": pool.pk, "expected_pool_version": pool.version, "budget_delta_minor": 0,
            "reason_code": "approved"})
    programme.refresh_from_db()
    pool.refresh_from_db()
    world.objects.update({"event_reimbursements.ReimbursementProgramme": programme, "programme": programme,
                          "event_reimbursements.ReimbursementBudgetPool": pool, "pool": pool})
    return world.objects


def reimbursement_row(model, world):
    label = model._meta.label
    rows = reimbursement_rows(world)
    if label in GRANT_CHAIN:
        from tests.census.adapters.d07_grant_rows import grant_rows
        return grant_rows(world, rows).get(label)
    return rows.get(label)


def finance_attachment(world):
    """A ready receipt bound to a claim uuid, scoped as payments_financeattachment_rg_guard demands.

    The guard (payments 0030) needs ``event_id_snapshot`` == the event's id, the event inside the
    tenant and a MEMBER-kind owner; a sampled snapshot id fails it ("reimbursement scope mismatch").
    Mirrors tests/event_reimbursements/helpers.py ``receipt``; the claim uuid is only a binding key.
    """
    from apps.payments.event_payouts.attachment_models import FinanceAttachment
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.events.checkin_helpers import make_member

    event = world.objects["event"]
    owner = make_member(world.space, username="d07-receipt-owner")
    identity = uuid4().hex
    with boundary_tenant_write(world.space.pk):
        return FinanceAttachment.objects.create(
            makerspace=world.space, event=event, event_id_snapshot=event.pk, event_title_snapshot=event.title,
            owner_member=owner, purpose="reimbursement_receipt", binding_kind="claim", binding_uuid=uuid4(),
            question_id="receipt", state="ready", expected_bytes=10, actual_bytes=10,
            declared_mime="application/pdf", canonical_mime="application/pdf", sha256="a" * 64,
            original_filename="census-receipt.pdf", staging_key="finance/staging/" + identity,
            object_key="finance/final/" + identity, scan_status="clean", scanner_policy="test",
            retention_policy_revision=1, retention_days_snapshot=2555)
