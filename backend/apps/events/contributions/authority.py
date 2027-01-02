"""Live entitlement predicates consumed by every G event-authority query path."""
from django.db.models import F, Q
from django.utils import timezone
from apps.accounts.staff_identity import person_q
from apps.events import event_authority
from apps.events.contracts.services import DelegationScope
from .models_roles import EventGrantEntitlement
from .ports import ports

HELPER_PERMISSIONS = {
    "volunteer": frozenset({"check_in", "publish_schedule"}),
    "mentor": frozenset({"mentor_queue"}),
    "judge": frozenset({"judge"}),
    "sponsor_rep": frozenset({"view_sponsor_track"}),
}


def _results_published(event):
    from apps.events.judging.models_results import ResultPublicationState
    return ResultPublicationState.objects.filter(
        event_id=event.pk, current_announcement__isnull=False).exists()


def _candidates(*, at=None, discovery=False):
    at = at or timezone.now()
    from apps.makerspaces.servability import servable_q
    return EventGrantEntitlement.objects.filter(servable_q("makerspace"),
        makerspace__enabled_modules__contains=["events"]).filter(person_q("grant__user__"),
        revoked_at__isnull=True, grant__revoked_at__isnull=True,
        makerspace_id=F("grant__makerspace_id"),
        grant__user__is_active=True,
        grant__user__access_status="active", grant__user__is_tenant_dump_stub=False,
        grant__user__retired_at__isnull=True,
    ).filter(Q(event_id=F("grant__event_id"), event__makerspace_id=F("makerspace_id"))
        | Q(source_kind="manual", series_id=F("grant__series_id"), series__makerspace_id=F("makerspace_id"))
    ).filter(Q(valid_from__isnull=True) | Q(valid_from__lte=at)).filter(
        Q(valid_until__isnull=True) | Q(valid_until__gt=at)).filter(
        Q(source_kind="manual")
        | Q(source_kind="role", role_assignment__state="approved",
            role_assignment__imported_inert=False, role_assignment__event_id=F("event_id"),
            role_assignment__makerspace_id=F("makerspace_id"),
            role_assignment__member_id=F("grant__user_id"))
        | Q(source_kind="shift", shift_signup__state="approved",
            shift_signup__assignment__state="approved", shift_signup__assignment__imported_inert=False,
            shift_signup__assignment__member_id=F("grant__user_id"),
            shift_signup__assignment__event_id=F("event_id"),
            shift_signup__makerspace_id=F("makerspace_id"),
            shift_signup__assignment__makerspace_id=F("makerspace_id"),
            shift_signup__event_id=F("event_id"), shift_signup__member_id=F("grant__user_id"),
            shift_signup__shift__state="open", shift_signup__shift__kind="volunteer",
            shift_signup__shift__starts_at__lte=at, shift_signup__shift__ends_at__gt=at,
            shift_signup__attendance__state__in=["scheduled", "checked_in"])
        | Q(source_kind="speaker", speaker__removed_at__isnull=True, speaker__grants_check_in=True,
            speaker__user_id=F("grant__user_id"), speaker__event_id=F("event_id"),
            speaker__makerspace_id=F("makerspace_id"))
    ).filter(~Q(source_kind="role") | ~Q(role_assignment__role="sponsor_rep")
             | Q(role_assignment__sponsor__active=True))


def active_entitlements(*, at=None, scope_grants=None, event_id=None, series_id=None, discovery=False):
    """Every authority query includes the source and its current issuer chain.

    A cached grant union cannot revive a removed issuer, stale import or cyclic
    delegation. No source may widen its issuer's time or track restrictions.
    """
    rows = _candidates(at=at, discovery=discovery)
    if not discovery:
        rows = rows.filter(grant__user__must_change_password=False)
    if scope_grants is not None:
        # Subqueries, not materialized ID lists: one round trip however many grants.
        from apps.events.models import Event
        events = scope_grants.exclude(event_id=None).values("event_id")
        rows = rows.filter(Q(event_id__in=events) | Q(series_id__in=scope_grants.exclude(
            series_id=None).values("series_id")) | Q(series_id__in=Event.objects.filter(
            pk__in=events).exclude(series_id=None).values("series_id")))
    elif event_id is not None:
        from apps.events.models import Event
        parent = Event.objects.values_list("series_id", flat=True).get(pk=event_id)
        rows = rows.filter(Q(event_id=event_id) | Q(series_id=parent, series__isnull=False))
    elif series_id is not None:
        rows = rows.filter(series_id=series_id)
    candidates = list(rows.select_related("created_by", "grant", "role_assignment", "shift_signup__shift",
        "event__makerspace", "series__makerspace"))
    by_user_target, checked, tenant_issuers = {}, {}, {}

    def issuer_manages(source, target):
        # A tenant Event Manager issuer manages every event and series in the tenant,
        # so that branch of can_manage_grants is decided once per (issuer, tenant);
        # only organizer/series-organizer issuers need the per-target check.
        key = (source.created_by_id, target.makerspace_id)
        if key not in tenant_issuers:
            # Candidates are already restricted in SQL to servable tenants with Events
            # enabled (this code only runs while the deployment ships Events).
            from apps.accounts import rbac
            issuer, space = source.created_by, target.makerspace
            tenant_issuers[key] = bool(event_authority._active(issuer)
                and rbac.can(issuer, rbac.Action.MANAGE_EVENTS, space.pk))
        return tenant_issuers[key] or event_authority.can_manage_grants(source.created_by, target)
    for source in candidates:
        by_user_target.setdefault((source.grant.user_id, source.event_id, source.series_id), []).append(source)

    def live(source, visiting=frozenset()):
        if source.pk in checked:
            return checked[source.pk]
        if source.pk in visiting or not event_authority._active(source.created_by):
            return False
        if source.source_kind == "speaker":
            # A speaker's access is the door only, and lapses with the event.
            if (not set(source.permissions) <= {"check_in"} or source.event.status != "published"
                    or source.event.ends_at <= (at or timezone.now())):
                return False
        if source.source_kind in ("role", "shift"):
            from apps.makerspaces.platform import feature_enabled
            event = source.event
            role_kind = source.role_assignment.role if source.source_kind == "role" else "volunteer"
            feature = {"volunteer": "events.volunteering", "mentor": "events.mentoring"}.get(role_kind, "events.hackathons")
            if role_kind == "judge":
                # Judging outlives the event's end (decision 1187): it lapses only on cancel/unpublish
                # or once results are published; it grants nothing outside the judge permission.
                closed = event.status not in ("published", "completed") or _results_published(event)
            else:
                closed = event.status != "published" or event.ends_at <= (at or timezone.now())
            if closed or not feature_enabled(event.makerspace, feature):
                return False
        if source.source_kind == "role":
            from .sources import ROLE_PERMISSIONS
            role = source.role_assignment
            desired = set(role.delegated_permissions or ROLE_PERMISSIONS.get(role.role, ()))
            if (role.approved_by_id != source.created_by_id or not set(source.permissions) <= desired
                    or set(source.track_ids) != set(role.track_ids)):
                return False
            if role.role == "sponsor_rep":
                from .models_roles import EventSponsorTrack
                tracks = set(EventSponsorTrack.objects.filter(event_id=role.event_id,
                    sponsor_id=role.sponsor_id, track__event_id=role.event_id).values_list("track_id", flat=True))
                if not source.track_ids or not set(source.track_ids) <= tracks:
                    return False
        if source.source_kind == "shift":
            shift = source.shift_signup.shift
            if not set(source.permissions) <= set(shift.permission_preset):
                return False
        target = source.event if source.event_id else source.series
        if issuer_manages(source, target):
            checked[source.pk] = True
            return True
        # Full co-organizer authority must itself have a live coherent issuer.
        parents = by_user_target.get((source.created_by_id, source.event_id, source.series_id), [])
        if source.event_id and target.series_id:
            parents = [*parents, *by_user_target.get((source.created_by_id, None, target.series_id), ())]
        wanted = set(source.permissions)
        for parent in parents:
            if "manage_team" not in parent.permissions or "manage_team" in wanted:
                continue
            if not wanted <= set(parent.permissions):
                continue
            if parent.track_ids and (not source.track_ids or not set(source.track_ids) <= set(parent.track_ids)):
                continue
            if parent.valid_from and (source.valid_from is None or source.valid_from < parent.valid_from):
                continue
            if parent.valid_until and (source.valid_until is None or source.valid_until > parent.valid_until):
                continue
            if live(parent, visiting | {source.pk}):
                checked[source.pk] = True
                return True
        checked[source.pk] = False
        return False

    return rows.filter(pk__in=[row.pk for row in candidates if live(row)])


def grant_ids(*, permission=None, at=None, track_id=None, discovery=False, scope_grants=None):
    rows = active_entitlements(at=at, scope_grants=scope_grants, discovery=discovery)
    if permission:
        rows = rows.filter(permissions__contains=[permission])
    if track_id is not None:
        rows = rows.filter(Q(track_ids=[]) | Q(track_ids__contains=[track_id]))
    elif not discovery:
        # A track-restricted source cannot authorize an unscoped roster operation.
        rows = rows.filter(track_ids=[])
    return rows.values("grant_id")


def permissions_for(*, grant_ids, at=None, track_id=None):
    from apps.events.models_staff_grants import EventStaffGrant
    rows = active_entitlements(at=at,
        scope_grants=EventStaffGrant.objects.filter(pk__in=grant_ids)).filter(grant_id__in=grant_ids)
    rows = rows.filter(Q(track_ids=[]) | Q(track_ids__contains=[track_id])) if track_id else rows.filter(track_ids=[])
    return sorted({p for values in rows.values_list("permissions", flat=True) for p in values})


def inherited_window(*, actor, target, permissions, track_ids=()):
    """The time window a limited co-organizer's helper must stay inside (decision 221i).

    A programme role carries no window of its own, so a helper appointed by a co-organizer
    whose covering source is time-boxed inherits that window (the intersection when several
    sources are needed). Full organizers and Event Managers delegate unwindowed: (None, None).
    """
    if event_authority.can_manage_grants(actor, target):
        return None, None
    sources = active_entitlements(event_id=target.pk).filter(
        Q(event=target) | Q(series_id=target.series_id, series__isnull=False), grant__user=actor)
    start = end = None
    for permission in permissions:
        covering = [source for source in sources.filter(permissions__contains=[permission]).order_by("pk")
                    if not source.track_ids or (track_ids and set(track_ids) <= set(source.track_ids))]
        if not covering:
            continue  # `can_delegate_helpers` refuses this permission
        source = next((row for row in covering if not row.valid_from and not row.valid_until), covering[0])
        if source.valid_from:
            start = max(start, source.valid_from) if start else source.valid_from
        if source.valid_until:
            end = min(end, source.valid_until) if end else source.valid_until
    return start, end


def can_delegate_helpers(*, actor, target, permissions, scope: DelegationScope):
    if scope.event_id != target.pk or scope.helper_role not in HELPER_PERMISSIONS:
        return False
    if not permissions or not set(permissions) <= HELPER_PERMISSIONS[scope.helper_role]:
        return False
    if "manage_team" in permissions or not event_authority._active(actor):
        return False
    if scope.valid_from and scope.valid_until and scope.valid_until <= scope.valid_from:
        return False
    if event_authority.can_manage_grants(actor, target):
        return True
    # A track-limited manage_team is not an unscoped authority (`grant_ids`), so it is asked about
    # the very tracks the invitation would cover; the per-source loop below then checks the limits.
    if not (event_authority.can(actor, target, "manage_team") or (scope.track_ids and all(
            event_authority.can(actor, target, "manage_team", track_id=track) for track in scope.track_ids))):
        return False
    sources = active_entitlements(event_id=target.pk).filter(Q(event=target) | Q(series_id=target.series_id,
        series__isnull=False), grant__user=actor)
    # One coherent source must cover each requested permission for the entire scope, and the
    # inviter's own manage_team grant must cover it too (221i: its track/window is the limit).
    for permission in (*permissions, "manage_team"):
        covered = False
        for source in sources.filter(permissions__contains=[permission]):
            if source.track_ids and (not scope.track_ids or not set(scope.track_ids) <= set(source.track_ids)):
                continue
            if source.valid_from and (scope.valid_from is None or scope.valid_from < source.valid_from):
                continue
            if source.valid_until and (scope.valid_until is None or scope.valid_until > source.valid_until):
                continue
            covered = True
            break
        if not covered:
            return False
    return True


def subset_validator(*, actor, target, permissions, operation, row):
    """Install on the G1 GrantAdapter. G resolves BOTH old and requested scopes.

    Redemption passes the *inviter*, as the shared lifecycle already guarantees.
    A co-organizer cannot extend time/tracks or revoke a broader helper grant.
    """
    if event_authority.can_manage_grants(actor, target):
        return all(event_authority.can(actor, target, p) for p in permissions)
    if event_authority._is_series(target):
        return False
    desired = set(permissions)
    if row is not None:
        if operation in ("update_permissions", "revoke_grant"):
            # Revoking the grant also withdraws a speaker's door access, so the actor must cover it.
            kinds = ("manual", "speaker") if operation == "revoke_grant" else ("manual",)
            old = EventGrantEntitlement.objects.filter(grant_id=row.pk, source_kind__in=kinds,
                revoked_at__isnull=True).values_list("permissions", flat=True)
            desired.update(p for values in old for p in values)
        else:
            desired.update(row.permissions)
    if "manage_team" in desired:
        return False
    if not desired:
        return event_authority.can(actor, target, "manage_team")
    from apps.events import staff_grant_limits
    limit = staff_grant_limits.current_limit(row)
    if limit is not None:  # decision 221(i): an invitation carries its own track/window
        return staff_grant_limits.can_delegate(actor, target, tuple(sorted(desired)), limit)
    return ports().delegation_scope(actor_id=actor.pk, target_id=target.pk,
        permissions=tuple(sorted(desired)), operation=operation,
        row_id=row.pk if row is not None else None) is True
