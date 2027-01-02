"""Parity O-B2: ONE filter contract for the member register, the roster and the card-job resolver.

Every screen that selects members by filter goes through `apply_member_filters`, so "the members this chip shows"
is the same set everywhere (the register table, the roster, "print cards for everyone matching", bulk actions).

Contract (every key optional; an unknown VALUE is ignored like the roster's other optional filters, an unknown KEY
is refused by `clean_params`):

    q                      name / username / email contains, or a member number (``TNK-0042``, ``42``, ``#42``)
    chip                   one standing chip, see CHIPS
    plan                   plan id with a live term            role / standing / joined_after / joined_before
    staff / verified / minor / volunteer = true|false          waiver_needed = true
    title                  member title id (any assignment)    unit   unit id; the unit and everything beneath it
    status                 membership status (default "active" where a caller applies it)
    grouping               "<dimension id>:<value id>" -- members holding that value or one beneath it (membership.groupings)
    smart_group            smart group id -- members matching its saved conditions (membership.groupings)
    details                "incomplete" | "complete" -- members whose answers on file do / do not cover the questions the
                           join form CURRENTLY requires (membership.member_answers; ignored while it is off)

`standing` keeps its roster meaning (account access: active | restricted | suspended); the register's term
standings are the `chip` values. Unit scope (O-B1) is applied here whenever `actor` is passed, so a scoped lead can
never widen the set with a filter.
"""
import re
from datetime import timedelta

from django.db.models import Exists, F, OuterRef, Q, Subquery
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.core.ascii_int import ascii_int
from apps.accounts import rbac

# Term-derived chips (computed like the register's `standing` column) and request-derived chips.
# `active` includes a term ending within 30 days (the register shows that one as `ending_soon`).
TERM_CHIPS = {"active": ("active", "ending_soon"), "expiring": ("ending_soon",), "grace": ("grace",),
              "lapsed": ("lapsed",), "upcoming": ("upcoming",), "no_term": ("no_term",)}
TERM_STANDINGS = {value for values in TERM_CHIPS.values() for value in values}
REQUEST_CHIPS = {"approval": ("requested", "awaiting_vouches"), "payment": ("awaiting_payment",),
                 "changes": ("changes_requested",)}
CHIPS = (*TERM_CHIPS, *REQUEST_CHIPS)
# The register's historical `standing=` values, accepted as chip aliases.
LEGACY_STANDINGS = {"ending_soon": "expiring"}
PARAMS = ("q", "role", "standing", "joined_after", "joined_before", "plan", "staff", "verified", "minor",
          "volunteer", "waiver_needed", "status", "title", "unit", "chip", "grouping", "smart_group", "details")
_NUMBER = re.compile(r"(\d{1,9})\s*$")


def clean_params(raw):
    """-> {key: str} of the documented, non-empty keys. Raises 400 for a key outside the contract."""
    unknown = set(raw) - set(PARAMS)
    if unknown:
        raise ValidationError({"filter": gettext("Unknown filter: {names}.").format(names=", ".join(sorted(unknown)))})
    return {key: str(value) for key, value in raw.items() if value not in (None, "")}


def from_query(query_params):
    """The contract keys out of a request's query string (other keys -- paging, ordering -- are not ours)."""
    return {key: query_params.get(key) for key in PARAMS if query_params.get(key) not in (None, "")}


def chip_from_params(params):
    """`chip`; an unknown chip is a 400."""
    chip = params.get("chip")
    if chip is not None and chip not in CHIPS:
        raise ValidationError({"chip": gettext("Use one of: {value}.").format(value=", ".join(CHIPS))})
    return chip


def register_params(query_params):
    """The register's contract: as `from_query`, but its historical `standing=ending_soon|grace|...` (a TERM
    standing, unlike the roster's account standing) is read as the matching chip."""
    params = from_query(query_params)
    legacy = query_params.get("standing")
    if legacy in (TERM_STANDINGS | set(LEGACY_STANDINGS)) and "chip" not in params:
        params.pop("standing", None)
        params["chip"] = LEGACY_STANDINGS.get(legacy, legacy)
    elif legacy is not None and "chip" not in params and legacy not in ("restricted", "suspended"):
        raise ValidationError({"standing": gettext("Use one of: {value}.").format(
            value=", ".join(sorted(TERM_STANDINGS | set(LEGACY_STANDINGS))))})
    return params


def term_chip_member_ids(space, chip, now=None):
    """Filter on the latest term, including the report's one-second successor tolerance."""
    from apps.makerspaces.membership_renewals import grace_end
    from apps.makerspaces.models import MakerspaceMembership, MembershipTerm
    from apps.makerspaces.models_membership_terms import LIFETIME_ENDS_AT, PlanType
    from apps.makerspaces.platform import feature_enabled

    now = now or timezone.now()
    terms = MembershipTerm.objects.filter(membership_id=OuterRef("pk")).exclude(
        status=MembershipTerm.Status.CANCELLED,
    ).order_by("-ends_at", "-pk")
    members = MakerspaceMembership.objects.filter(makerspace=space).alias(
        term=Subquery(terms.values("pk")[:1]),
        term_status=Subquery(terms.values("status")[:1]),
        term_start=Subquery(terms.values("starts_at")[:1]),
        term_end=Subquery(terms.values("ends_at")[:1]),
    )
    active = Q(term_status=MembershipTerm.Status.ACTIVE)
    current = active & Q(term_start__lte=now)
    if chip == "no_term":
        return members.filter(term__isnull=True).values("pk")
    if chip == "upcoming":
        return members.filter(active, term_start__gt=now).values("pk")
    if chip == "active":
        return members.filter(current, term_end__gt=now).values("pk")
    if chip == "expiring":
        return members.alias(term_plan_type=Subquery(terms.values("plan_type")[:1])).filter(
            current, term_end__gt=now, term_end__lte=now + timedelta(days=30), term_end__lt=LIFETIME_ENDS_AT,
        ).exclude(term_plan_type=PlanType.LIFETIME).values("pk")

    members = members.alias(term_grace=Subquery(terms.values("grace_until")[:1]))
    expired_active = current & Q(term_end__lte=now)
    # Only older unsnapshotted terms need the renewal policy's local-calendar arithmetic.
    legacy_grace = []
    if feature_enabled(space, "membership.auto_renew"):
        legacy_terms = members.filter(expired_active, term_grace__isnull=True).annotate(latest_id=F("term"))
        candidates = MembershipTerm.objects.filter(pk__in=legacy_terms.values("latest_id")).select_related(
            "plan", "membership__makerspace",
        )
        legacy_grace = [term.membership_id for term in candidates if grace_end(term) > now]
    in_grace = Q(term_grace__gt=now) | Q(pk__in=legacy_grace)
    if chip == "grace":
        return members.filter(expired_active & in_grace).values("pk")

    successors = terms.filter(starts_at__gte=OuterRef("term_end") - timedelta(seconds=1)).exclude(pk=OuterRef("term"))
    ended_without_successor = Q(term__isnull=False) & ~active & ~Exists(successors)
    past_grace = Q(term_grace__lte=now) | Q(term_grace__isnull=True)
    return members.filter(ended_without_successor | (expired_active & past_grace & ~Q(pk__in=legacy_grace))).values("pk")


def _search(queryset, term):
    query = (Q(user__username__icontains=term) | Q(user__first_name__icontains=term)
             | Q(user__last_name__icontains=term) | Q(user__email__icontains=term))
    number = _NUMBER.search(term)
    if number:
        query |= Q(member_number=int(number.group(1)))
    return queryset.filter(query)


def _apply_groupings(queryset, params, space):
    """Decision 960: the grouping and smart-group filters. Inert (ignored, like an unknown value) while
    `membership.groupings` is off; the queryset is already scope-narrowed, so a filter can only ever shrink it."""
    from apps.makerspaces.membership_features import membership_feature_on
    if not membership_feature_on(space, "groupings"):
        return queryset
    from apps.groupings.filters import apply_grouping_filter, apply_smart_group_filter
    return apply_smart_group_filter(apply_grouping_filter(queryset, params.get("grouping"), space),
                                    params.get("smart_group"), space)


def _apply_details(queryset, params, space):
    """Join package (decision 10): the "incomplete details" filter. Inert while `membership.member_answers` is off or
    for an unknown value; the queryset is already scope-narrowed, so it can only shrink it. Decrypting answers is
    bounded: more than `MAX_CANDIDATES` members to test is a 400 asking to narrow the list first."""
    wanted = params.get("details")
    if wanted not in ("incomplete", "complete"):
        return queryset
    from apps.member_answers import completeness
    if not completeness.store.feature_on(space):
        return queryset
    try:
        rows = list(queryset[:completeness.MAX_CANDIDATES + 1])
        if len(rows) > completeness.MAX_CANDIDATES:
            raise completeness.TooManyMembers()
        bad = completeness.incomplete_ids(space, rows)
    except completeness.TooManyMembers:
        raise ValidationError({"details": gettext("Too many members to check at once; narrow the list first.")}) from None
    return queryset.filter(pk__in=sorted(bad if wanted == "incomplete" else {m.pk for m in rows} - bad))


def apply_member_filters(queryset, params, space, *, actor=None, action=rbac.Action.MANAGE_MEMBERS, now=None):
    """Narrow a `MakerspaceMembership` queryset (already tenant-scoped) by the contract in `params`."""
    from apps.admin_api.roster_filters import apply_roster_filters
    from apps.admin_api.views_member_memberships import _more_roster_filters
    from apps.makerspaces.member_unit_scope import narrow_memberships
    from apps.makerspaces.membership_features import membership_feature_on
    from apps.makerspaces.models import MembershipRequest
    from apps.makerspaces.models_member_units import MemberUnit
    if actor is not None:
        queryset = narrow_memberships(queryset, actor, space.pk, action)
    if term := (params.get("q") or "").strip():
        queryset = _search(queryset, term)
    rest = {key: value for key, value in params.items() if key != "q"}
    queryset = apply_roster_filters(_more_roster_filters(queryset, rest, space), rest, space)
    if params.get("status"):
        queryset = queryset.filter(status=params["status"])
    if (title_id := ascii_int(params.get("title"))) is not None:
        queryset = queryset.filter(title_assignments__title_id=title_id)
    if (unit_id := ascii_int(params.get("unit"))) is not None and membership_feature_on(space, "units"):
        unit = MemberUnit.objects.filter(makerspace=space, pk=unit_id).first()
        queryset = (queryset.filter(unit_assignment__unit__path__startswith=unit.path) if unit is not None
                    else queryset.none())
    queryset = _apply_groupings(queryset, params, space)
    chip = chip_from_params(params)
    if chip in TERM_CHIPS:
        queryset = queryset.filter(pk__in=term_chip_member_ids(space, chip, now))
    elif chip in REQUEST_CHIPS:
        queryset = queryset.filter(Exists(MembershipRequest.objects.filter(
            makerspace=space, user=OuterRef("user"), state__in=REQUEST_CHIPS[chip])))
    return _apply_details(queryset, params, space)
