"""One source/fence/event/authority boundary for every lane A command."""
from django.utils.translation import gettext
import hashlib
import json
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from django.apps import apps
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from apps.audit import services as audit
from apps.events import event_authority
from apps.events.contracts.providers import LockedContext
from apps.events.models import Event
from apps.events.registration_access import require_registration_access
from apps.makerspaces.platform import feature_enabled, module_enabled
from apps.tenant_migration.gate_runtime import boundary_tenant_write
from .admission_errors import ProgrammeError, fail
from .admission_models import HackathonApplication, HackathonConfig
from .admission_ports import ports


@dataclass
class CommandContext:
    event: object
    config: HackathonConfig
    actor: object
    locks: LockedContext
    receipt: object
    reference: dict | None
    created_config: bool = False
    input_sha256: str = ""

    def finish(self, kind, pk, *, status=200, **metadata):
        self.receipt.response_reference = {**metadata, "kind": kind, "id": pk, "status": status, "input_sha256": self.input_sha256}
        self.receipt.save(update_fields=["response_reference"] if self.receipt.pk is not None else None)


def require_member(actor):
    from apps.accounts.account_kind_guards import require_member_account
    require_member_account(actor)
    if not actor.is_active or actor.access_status != "active" or getattr(actor, "is_tenant_dump_stub", False):
        from apps.hardware_requests.lending_privacy import about_person
        raise about_person(ProgrammeError("account_inactive", gettext("An active member account is required."),
                                          status=403), "account_inactive")


def admission_enabled(makerspace):
    """Hackathons, or applications for any one-off event (#128 C-32), open the admission engine."""
    return feature_enabled(makerspace, "events.hackathons") or feature_enabled(makerspace, "events.applications")


def require_programme(event):
    if not admission_enabled(event.makerspace):
        fail("not_found", gettext("Not found."), status=404)
    config = get_object_or_404(HackathonConfig, event=event, enabled=True)
    return config


def require_review_owner(event, review_id, actor):
    from .review_models import ApplicationReviewAssignment
    return get_object_or_404(ApplicationReviewAssignment, event=event, pk=review_id, reviewer=actor)


def leaving(action, data):
    """Decision 2315: giving up an entry is never refused by the audience or eligibility gate."""
    return action == "application.withdraw" or (action == "application.rsvp" and data.get("decision") == "decline")


def member_event(actor, event_id, makerspace_id, *, own_entry=False):
    """``own_entry`` (read or give up one's own application) passes the audience gate when there is one."""
    require_member(actor)
    event = get_object_or_404(Event.objects.select_related("makerspace"), pk=event_id, makerspace_id=makerspace_id)
    ports().context_gate(event=event, actor=actor)
    if not (own_entry and HackathonApplication.objects.filter(event=event, member=actor).exists()):
        require_registration_access(event, actor)
    return event, require_programme(event)


def record(ctx, action, target, **meta):
    audit.record(ctx.actor, "event.hackathon." + action, makerspace=ctx.event.makerspace,
                 target=target, meta=meta)


def notice(ctx, application, kind):
    # Provider inserts a durable envelope/work item in this transaction. It may
    # enqueue on_commit; no SMTP/chat/network I/O is permitted here.
    ports().enqueue_notice(event_id=ctx.event.pk, member_id=application.member_id,
                           application_id=application.pk, revision=application.version, kind=kind)
    if kind.startswith("application_"):
        # Lane L21a: the status also reaches staff rooms and webhooks, IDs only.
        from .admission_webhooks import application_changed
        application_changed(ctx.event, application, kind)


def lock_accounts(integration, event, accounts):
    if integration.lock_actor is None:
        return {}
    from apps.accounts.models import User
    return {candidate.pk: integration.lock_actor(candidate, event)
            for candidate in User.objects.filter(pk__in=accounts).order_by("pk")}


@contextmanager
def command(*, event_id, actor, data, action, permission=None, owner=False, account_ids=(), configuration=False,
            normalized_body=None, gate=None, capability_command="hackathons.admission_transactions.command", capability_context=None):
    integration = ports()
    event = get_object_or_404(Event, pk=event_id)
    if owner:
        require_member(actor)
    else:
        event = event_authority.get_event(actor, event_id, permission)
    from apps.makerspaces.guards import require_module
    if owner and not module_enabled(event.makerspace, "events"):
        # Standing first (decisions 625/494): an account with no standing in the event's space must get
        # the same 404 as a missing event, never a typed module_disabled that proves the event exists.
        from apps.makerspaces.models import MakerspaceMembership
        if not (MakerspaceMembership.objects.filter(user=actor, makerspace=event.makerspace, status="active").exists()
                or event_authority.visible_events(actor, Event.objects.filter(pk=event.pk)).exists()):
            # exactly what a missing event raises above (625/648)
            raise Http404(
                "No Event matches the given query."  # i18n-ignore: byte-identical to Django's untranslated get_object_or_404 detail (concealment)
            )
    # The module switch then answers before any owner metadata (context gate, registration access) can.
    require_module(event.makerspace, "events")
    if owner:
        owner_standing(event, actor, action, data, replay=replay_receipt(event_id, actor, action, data))
    if not admission_enabled(event.makerspace):
        fail("not_found", gettext("Not found."), status=404)
    if gate is not None:
        gate(event)
    tenants, accounts = integration.event_scopes(event_id=event_id, account_ids=tuple(sorted(set((*account_ids, actor.pk)))))
    tenants, accounts = tuple(sorted(set(tenants))), tuple(sorted(set(accounts)))
    if event.makerspace_id not in tenants or actor.pk not in accounts:
        raise RuntimeError("Incomplete admission fence declaration.")
    integration.assert_encryption_ready(event_id=event_id)
    def hashed(body):
        return hashlib.sha256(json.dumps({"action": action, "body": body}, sort_keys=True,
                                         separators=(",", ":"), default=str).encode()).hexdigest()
    input_digest = hashed(data)
    digest = hashed(data if normalized_body is None else normalized_body)
    verb, _, target = action.partition(":")
    review_submit = verb == "reviews.submit"
    from apps.events.services_write_boundary import write_boundary
    from apps.events.programme_locks import current_locks
    def revalidate(fresh):
        from apps.events.services_preflight import fresh_actor
        live = fresh_actor(actor)
        if owner:
            require_member(live)
        else:
            event_authority.require(live, fresh, permission)
        if owner:
            owner_standing(fresh, live, action, data, replay=replay_receipt(event_id, live, action, data))
        if not admission_enabled(fresh.makerspace):
            fail("not_found", gettext("Not found."), status=404)
        if gate is not None:
            gate(fresh)
        if review_submit:
            require_review_owner(fresh, target, live)

    with ExitStack() as stack:
        stack.enter_context(write_boundary(event, lock_only_tenants=tenants,
            pii_tenants=(event.makerspace_id,), write_tenants=(event.makerspace_id,),
            actor=actor, account_ids=accounts,
            command=capability_command, capability_context=capability_context, revalidate=revalidate))
        held = current_locks(event_id)
        tenants, accounts = held.tenant_ids, held.account_ids
        locked = Event.objects.select_related("makerspace").get(pk=event_id)
        if locked.pk != event_id or locked.makerspace_id != event.makerspace_id:
            raise RuntimeError("Event scope changed; restart before acquiring locks.")
        if integration.lock_actor is not None:
            actor = lock_accounts(integration, locked, accounts).get(actor.pk)
            if actor is None:
                fail("account_inactive", gettext("An active account is required."), status=403)
        if owner:
            require_member(actor)
            owner_standing(locked, actor, action, data, replay=replay_receipt(event_id, actor, action, data))
            integration.context_gate(event=locked, actor=actor)
            if not leaving(action, data):
                require_registration_access(locked, actor)
        else:
            event_authority.require(actor, locked, permission)
        # Recheck the live switch under the event boundary before config or receipt DML.
        if gate is not None:
            gate(locked)
        created_config = False
        if configuration:
            if not admission_enabled(locked.makerspace):
                fail("not_found", gettext("Not found."), status=404)
            config, created_config = HackathonConfig.objects.get_or_create(event=locked, defaults={
                "attendance_required": integration.default_attendance_required(event=locked)})
        else:
            config = require_programme(locked)
        config = HackathonConfig.objects.select_for_update().get(pk=config.pk)
        lock_domain_parents(event_id)
        receipt_model = apps.get_model("events", "EventCommandReceipt")
        receipt = receipt_model.objects.filter(event_id=event_id, actor_id=actor.pk,
                                                operation_uuid=data["operation_id"]).first()
        if receipt and receipt.request_sha256 != digest and (receipt.response_reference or {}).get("input_sha256") != input_digest:
            fail("idempotency_conflict", gettext("This operation was already used for different input."))
        if receipt is None:
            # The review may still fail its locked ownership or conflict check.
            receipt_fields = dict(event_id=event_id, actor_id=actor.pk,
                operation_uuid=data["operation_id"], request_sha256=digest, response_reference=None)
            receipt = receipt_model(**receipt_fields) if review_submit else receipt_model.objects.create(**receipt_fields)
        ctx = CommandContext(locked, config, actor,
            LockedContext(event_id=event_id, tenant_ids=tenants, account_ids=accounts),
            receipt, receipt.response_reference, created_config, input_digest)
        yield ctx


def replay_receipt(event_id, actor, action, data):
    """CENSUS-D02-9 (decision 590): check an owner team command for this actor's receipt.
    A matching digest is eligible for replay subject to owner standing.
    A different digest raises 409 idempotency_conflict."""
    if not action.startswith("teams.") or not data.get("operation_id"):
        return False
    receipt = apps.get_model("events", "EventCommandReceipt").objects.filter(
        event_id=event_id, actor_id=actor.pk, operation_uuid=data["operation_id"]).first()
    if receipt is None:
        return False
    digest = hashlib.sha256(json.dumps({"action": action, "body": data}, sort_keys=True,
                                     separators=(",", ":"), default=str).encode()).hexdigest()
    if digest not in {receipt.request_sha256, (receipt.response_reference or {}).get("input_sha256")}:
        fail("idempotency_conflict", gettext("This operation was already used for different input."))
    return True


def owner_standing(event, actor, action, data, *, replay=False):
    """Resolve addressed owner metadata after the actor-scoped replay lookup.

    ``replay`` skips only the team-object standing; event context gates still run.
    """
    from .admission_models import HackathonApplication
    from .team_models import HackathonTeam, HackathonTeamInvite
    from .team_workflow import require_leader
    from .team_invitations import digest
    from django.utils import timezone
    import hmac
    verb, _, target = action.partition(":")
    if verb in {"application.date_review", "application.repair_consent", "application.withdraw"}:
        get_object_or_404(HackathonApplication, event=event, member=actor)
    elif verb.startswith("teams.") and target and replay and verb != "teams.handover":
        # Decision 590 covers self-removal. A handover replay cannot restore the authority it transferred.
        pass
    elif verb.startswith("teams.") and target:
        team = get_object_or_404(HackathonTeam, event=event, pk=target)
        if verb in {"teams.edit", "teams.invite", "teams.decline", "teams.lock", "teams.handover", "teams.remove", "teams.cancel"}:
            # Preserve the standing member's leader_required refusal; strangers have no object standing.
            if not team.memberships.filter(member=actor, state="active").exists():
                fail("not_found", gettext("Not found."), status=404)
            if verb in {"teams.handover", "teams.remove"}:
                from .team_lifecycle import require_moderation
                require_moderation(event)
            require_leader(team, actor)
        elif verb in {"teams.leave", "teams.comment"}:
            get_object_or_404(team.memberships, member=actor, state="active")
        elif verb == "teams.accept":
            if "request_id" in data:
                if not team.memberships.filter(member=actor, state="active").exists():
                    fail("not_found", gettext("Not found."), status=404)
                require_leader(team, actor)
                get_object_or_404(team.memberships, pk=data["request_id"])
            else:
                invitation = get_object_or_404(HackathonTeamInvite, team=team,
                    token_digest=digest(data["token"], purpose="token"))
                redeemed = invitation.redeemed_by_id == actor.pk and team.memberships.filter(member=actor, state="active").exists()
                if invitation.revoked_at or invitation.expires_at <= timezone.now() or (invitation.redeemed_at and not redeemed):
                    fail("not_found", gettext("Not found."), status=404)
                if invitation.email_digest and (not actor.email_verified_at or not actor.email or not hmac.compare_digest(
                        invitation.email_digest, digest(actor.email.strip().lower(), purpose="email"))):
                    fail("not_found", gettext("Not found."), status=404)
        elif verb != "teams.request":
            raise RuntimeError("Undeclared owner team command.")
    elif target:
        raise RuntimeError("Undeclared owner command.")
    ports().context_gate(event=event, actor=actor)
    if not leaving(action, data):
        require_registration_access(event, actor)


def assert_locked(locks, event_id):
    if not isinstance(locks, LockedContext) or locks.event_id != event_id or not transaction.get_connection().in_atomic_block:
        raise RuntimeError("An existing event lock context is required.")


def lock_domain_parents(event_id):
    # Event serialization makes this stable. Parents precede all application,
    # review and membership children, including downstream eligibility repair.
    from apps.events.models import EventTicketType, EventInvite, EventPromoCode
    from .team_models import HackathonTeam
    from .admission_models import HackathonApplicationCohort
    list(EventTicketType.objects.select_for_update().filter(event_id=event_id).order_by("pk"))
    list(EventInvite.objects.select_for_update().filter(event_id=event_id).order_by("pk"))
    list(EventPromoCode.objects.select_for_update().filter(event_id=event_id).order_by("pk"))
    list(HackathonTeam.objects.select_for_update().filter(event_id=event_id).order_by("pk"))
    list(HackathonApplicationCohort.objects.select_for_update().filter(event_id=event_id).order_by("pk"))
