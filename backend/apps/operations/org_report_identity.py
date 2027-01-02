"""Identity-aware organization totals that cannot be derived from public rows."""

from django.contrib.auth import get_user_model
from django.db.models import Q

from apps.makerspaces.models import MakerspaceMembership, MembershipRequest
from apps.operations.report_scope import ReportScope, scope_queryset
from apps.operations.reports_j_common import space_window


def _in_each_window(queryset, field, scope, date_range):
    """The same calendar dates, cut at each space's own midnights."""
    if not date_range:
        return queryset
    condition = Q(pk__in=[])
    for space_id in scope.makerspace_ids:
        start, end = space_window(date_range, space_id)
        bounds = {f"{field}__gte": start, f"{field}__lt": end}
        condition |= Q(makerspace_id=space_id, **{key: at for key, at in bounds.items() if at is not None})
    return queryset.filter(condition)


def distinct_member_activity(scope: ReportScope, *, date_range):
    memberships = scope_queryset(
        MakerspaceMembership.objects.all(), scope, makerspace_field="makerspace_id"
    )
    requests = scope_queryset(
        MembershipRequest.objects.all(), scope, makerspace_field="makerspace_id"
    )
    return [{
        "new_members": _distinct_users(_in_each_window(memberships, "activated_at", scope, date_range)),
        "active_members": _distinct_users(memberships.filter(status="active")),
        "revoked_members": _distinct_users(_in_each_window(memberships, "revoked_at", scope, date_range)),
        "pending_requests": _distinct_people(requests.filter(
            kind=MembershipRequest.Kind.REQUEST,
            state=MembershipRequest.State.REQUESTED,
        )),
        "open_invites": _distinct_people(requests.filter(
            kind=MembershipRequest.Kind.INVITE,
            state=MembershipRequest.State.INVITED,
        )),
        "referred_joins": _distinct_people(_in_each_window(requests.filter(
            auto_activate_on_claim=True,
            state=MembershipRequest.State.ACTIVE,
        ), "decided_at", scope, date_range)),
        "verified_members": _distinct_users(memberships.filter(verified_at__isnull=False)),
    }]


def _distinct_users(queryset):
    return queryset.values("user_id").distinct().count()


def _normalized_email(value):
    return value.strip().lower() if value else ""


def _distinct_people(queryset):
    """Count a person once across the organization, reconciling user and email identities.

    Stage 4 [P2]: keying a row as ("user", id) when it has a user and ("email", addr)
    otherwise double-counts anyone invited to one owned makerspace BEFORE they had an
    account and to another AFTER signing up -- the pre-signup row is email-keyed, the
    post-signup row is user-keyed, and the same human counts twice. That is precisely
    the error a distinct-person metric exists to avoid.

    Reconciliation costs ONE extra query, not one per row: the account emails of every
    user referenced in this queryset are fetched in a single pass, and an email that
    belongs to a known account collapses onto that account's key.
    """
    rows = list(queryset.values_list("pk", "user_id", "invite_email"))
    user_ids = {user_id for _pk, user_id, _email in rows if user_id is not None}
    email_to_user = {}
    if user_ids:
        for user_id, email in (
            get_user_model()
            .objects.filter(pk__in=user_ids)
            .values_list("pk", "email")
        ):
            normalized = _normalized_email(email)
            if normalized:
                email_to_user[normalized] = user_id

    people = set()
    for pk, user_id, invite_email in rows:
        if user_id is not None:
            people.add(("user", user_id))
            continue
        normalized = _normalized_email(invite_email)
        if not normalized:
            people.add(("request", pk))
        elif normalized in email_to_user:
            # Same human as an account-backed row above; collapse onto the account.
            people.add(("user", email_to_user[normalized]))
        else:
            people.add(("email", normalized))
    return len(people)
