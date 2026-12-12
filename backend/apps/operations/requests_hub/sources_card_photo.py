"""Requests-hub source for member-supplied card photos waiting for approval (JOIN-D, decision 12).

Kept in its own file (the people sources belong to the join-flow lane) and registered additively in `__init__`. Listed
only while the space has `cards.photo_approval` on, to an actor holding MANAGE_MEMBER_CARDS, narrowed through
`rbac.scope_by_action` and the actor's member-unit scope (a unit-scoped manager sees only their units' cards). It
offers no inline decision: the reviewer must look at the photo, so the row opens the Cards tab (the card desk).
"""

from apps.accounts import rbac

from .registry import Source, hub_row

A = rbac.Action


def _available(actor, space):
    from apps.makerspaces.member_card_photo_review import approval_on
    return approval_on(space) and rbac.can(actor, A.MANAGE_MEMBER_CARDS, space.pk)


def _pending(actor, space, now):
    from apps.makerspaces.member_unit_scope import narrow_by_unit_lookup
    from apps.makerspaces.models import MemberCard

    rows = rbac.scope_by_action(actor, A.MANAGE_MEMBER_CARDS, MemberCard.objects.filter(
        makerspace=space, revoked_at__isnull=True, membership__isnull=False, photo_review_state="pending"))
    return narrow_by_unit_lookup(rows, actor, space.pk, "membership__unit_assignment__unit__path",
                                 A.MANAGE_MEMBER_CARDS).select_related("membership__user")


CARD_PHOTO = Source(
    key="card_photo", area="people", statuses=("pending",), status_field="photo_review_state",
    created="photo_consent_at", requester="membership__user",
    available=_available, queryset=_pending,
    project=lambda row, now: hub_row(CARD_PHOTO, row, title="", status=row.photo_review_state,
                                     created_at=row.photo_consent_at, requester=row.membership.user, now=now,
                                     tab="cards", filters={"cardId": row.pk}),
)

SOURCES = (CARD_PHOTO,)
