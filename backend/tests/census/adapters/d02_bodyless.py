"""Exact natural-state replay oracles; no-input never exempts D02 (581).

The sampler cannot infer the opposite initial state or domain audit action.
These two semantic cases still use the shared binding/request/auth factory.
"""
from dataclasses import dataclass

from django.urls import resolve
from django.utils import timezone

from tests.census.effects_census_D02 import unchanged

OWNER = "apps.admin_api.views_membership_plan_archive.MembershipPlanArchiveView"
BROADCAST = "apps.events.views_broadcasts.EventBroadcastActionView"
EXPORT = "apps.accounts.saved_details.views.ExportCreateView"
APPROVE = "apps.admin_api.views_membership_renewal_approval.MembershipTermApproveRenewalView"
REASONS = {
    EXPORT + ":POST": "request body is an empty closed object; the operation identity is the Idempotency-Key header "
                      "(saved_details.views.OwnerView.command), so there is no body to change (decision 581).",
    BROADCAST + ":POST#queue": "legacy v1 queue: the request body is an empty closed object (EmptyActionSerializer) and the transition is bound to state "
                         "(draft -> queued), not to an operation key, so there is no body to change; the v2 cancel of the same view carries "
                         "operation_id and is a keyed input operation (decision 581).",
    APPROVE + ":POST": "request=None; approves the URL-selected active term's held renewal, with no operation key or mutable "
                       "body; the stamp is natural-state idempotent (decision 581).",
    OWNER + ":POST": "request=None; archives the URL-selected plan, with no operation key or mutable body (decision 581).",
    OWNER + ":DELETE": "request=None; restores the URL-selected plan, with no operation key or mutable body (decision 581).",
}


@dataclass(frozen=True)
class BodylessContract:
    source: str = "backend/apps/admin_api/views_membership_plan_archive.py:30 (_set_archived)"


def assert_export_replay(request):
    """Keyed no-body writer: the first key creates ONE export job (+ one audit row); the same key returns the stored answer."""
    from apps.accounts.saved_details.models import AccountSavedDetailsExportJob
    from apps.audit.models import AuditLog

    world, key = request.prepared.world, request.headers["HTTP_IDEMPOTENCY_KEY"]
    jobs = AccountSavedDetailsExportJob.objects.filter(user=world.actor)
    audits = AuditLog.objects.filter(action="account.saved_details_export_requested", actor_id=world.actor.pk)
    assert (jobs.count(), audits.count()) == (0, 0), key
    first = request.send()
    assert (first.status_code, first.data.get("code")) == (202, None), first.data
    job = jobs.get()
    assert (first.data["job_id"], first.data["state"]) == (str(job.job_uuid), "queued"), first.data
    assert audits.count() == 1
    before = request.effects()
    replay = request.send()
    assert (replay.status_code, replay.data) == (202, first.data)
    assert (jobs.count(), audits.count()) == (1, 1)
    unchanged(before)


def assert_queue_replay(request):
    """Natural-state replay of the legacy queue action: the first call queues the draft, an identical second call is
    refused by state (only drafts can be queued) and changes nothing."""
    from apps.events.models_broadcasts import EventBroadcast
    world = request.prepared.world
    campaign = EventBroadcast.objects.get(pk=resolve(request.prepared.url).kwargs["campaign_id"], event=world.objects["event"])
    assert (campaign.status, campaign.render_schema_version) == ("draft", 1)
    first = request.send()
    assert (first.status_code, first.data.get("code")) == (200, None), first.data
    campaign.refresh_from_db()
    assert (campaign.status, first.data["status"]) == ("queued", "queued")
    before = request.effects()
    replay = request.send()
    assert replay.status_code == 400, (replay.status_code, getattr(replay, "data", None))
    unchanged(before)


def assert_approve_renewal_replay(request):
    """Natural-state replay: the first call stamps the held renewal and audits it once; the second answers the same."""
    from apps.audit.models import AuditLog
    from apps.makerspaces.models import MembershipTerm, MembershipPlan

    world = request.prepared.world
    term = MembershipTerm.objects.select_related("plan").get(pk=resolve(request.prepared.url).kwargs["pk"])
    MembershipPlan.objects.filter(pk=term.plan_id).update(renewal_requires_approval=True)
    MembershipTerm.objects.filter(pk=term.pk).update(status=MembershipTerm.Status.ACTIVE, renewal_approved_at=None)
    prior = set(AuditLog.objects.values_list("pk", flat=True))
    first = request.send()
    assert (first.status_code, first.data.get("code")) == (200, None), first.data
    term.refresh_from_db()
    assert term.renewal_approved_at is not None
    assert list(AuditLog.objects.exclude(pk__in=prior).values_list("action", "actor_id", "makerspace_id")) == [
        ("membership.renewal_approved", world.actor.pk, term.membership.makerspace_id)]
    before = request.effects()
    replay = request.send()
    assert (replay.status_code, replay.data) == (200, first.data)
    unchanged(before)


def assert_replay(request):
    from django.urls import resolve
    view = resolve(request.prepared.url).func.cls
    if f"{view.__module__}.{view.__qualname__}" == APPROVE:
        return assert_approve_renewal_replay(request)
    if f"{view.__module__}.{view.__qualname__}" == BROADCAST:
        return assert_queue_replay(request)
    if f"{view.__module__}.{view.__qualname__}" == EXPORT:
        return assert_export_replay(request)
    from apps.audit.models import AuditLog
    from apps.makerspaces.models import MembershipPlan

    assert request.input_kind == "bodyless"
    assert request.body == {}
    assert request.prepared.serializer is None
    world, method = request.prepared.world, request.prepared.method
    plan = MembershipPlan.objects.get(pk=resolve(request.prepared.url).kwargs["pk"], makerspace=world.space)
    # Establish a genuine change, rather than claiming replay from two no-ops.
    plan.archived_at = None if method == "POST" else timezone.now()
    plan.save(update_fields=["archived_at", "updated_at"])
    prior = set(AuditLog.objects.values_list("pk", flat=True))
    first = request.send()
    assert (first.status_code, first.data.get("code")) == (200, None), first.data
    assert first.data["id"] == plan.pk
    plan.refresh_from_db()
    assert (plan.archived_at is not None) is (method == "POST")
    action = "membership.plan_archived" if method == "POST" else "membership.plan_restored"
    assert list(AuditLog.objects.exclude(pk__in=prior).values_list("action", "actor_id", "makerspace_id")) == [
        (action, world.actor.pk, world.space.pk)]
    before = request.effects()
    replay = request.send()
    assert (replay.status_code, replay.data) == (200, first.data)
    unchanged(before)


def reason_for(operation):
    """The reviewed no-input reason for this operation: per view, or per mounted action where one view mounts a keyed
    input action beside a bodyless one (EventBroadcastActionView: cancel is a versioned command, queue is empty)."""
    from tests.census.adapters.d02_dispatch import contract_key
    action = (getattr(operation.callback, "initkwargs", None) or {}).get("action")
    return REASONS.get(contract_key(operation)) or REASONS.get(f"{contract_key(operation)}#{action}")
