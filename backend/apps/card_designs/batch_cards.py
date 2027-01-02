"""Load holder relations and live render inputs in bounded, tenant-scoped queries."""
from collections import defaultdict

from django.db.models import prefetch_related_objects
from django.utils import timezone

from apps.makerspaces.servability import servable_q

from .holders import spec_for
from .holders_member import is_revoked as member_card_is_revoked
from .models import CardHolderExtras, CardPhotoRequest, CardVerifyToken
from .models_cutout import CardPhotoCutout

RELATIONS = {
    "member_card": ("makerspace", "membership__makerspace", "membership__user", "membership__assigned_role"),
    "staff_card": ("makerspace", "membership__makerspace", "membership__user", "membership__assigned_role"),
    "programme_card": ("makerspace", "programme__organization", "user"),
    "event_card": ("makerspace", "event__makerspace", "registration__ticket_type", "person"),
}


def load(kind, makerspace_id, ids, *, scope_id=None, scoped=False, skip_revoked=None):
    filters = {"makerspace_id": makerspace_id, "pk__in": ids}
    parent = {"programme_card": "programme_id", "event_card": "event_id"}.get(kind)
    if scoped and parent:
        filters[parent] = scope_id
    spec = spec_for(kind)
    rows = spec.model().objects.filter(**filters)
    if kind == "member_card":
        rows = rows.filter(servable_q("makerspace"))
    # A member card's terms determine expiry, while revocation only needs
    # the joined membership. Term state is batched later for rendering.
    is_revoked = member_card_is_revoked if kind == "member_card" else lambda row: spec.standing(row) == "revoked"
    cards = {}
    for row in rows.select_related(*RELATIONS[kind]):
        if skip_revoked is not None and is_revoked(row):
            skip_revoked.append(row.pk)
        else:
            cards[row.pk] = row
    return [cards[pk] for pk in ids if pk in cards]


def prepare(kind, cards, *, for_list=False):
    if not cards:
        return
    ids = [card.pk for card in cards]
    spaces = {card.makerspace_id for card in cards}
    filters = {"makerspace_id__in": spaces, f"{kind}_id__in": ids}
    fields = [(CardVerifyToken, "_render_token", {"retired_at__isnull": True})]
    if for_list:
        fields.append((CardPhotoRequest, "_render_photo_request", {"resolved_at__isnull": True}))
    else:
        fields.append((CardHolderExtras, "_render_extras", {"consent_at__isnull": False}))
        if kind != "staff_card":
            fields.append((CardPhotoCutout, "_render_cutout", {}))
    for model, attr, conditions in fields:
        rows = model.objects.filter(**filters, **conditions)
        by_holder = {(row.makerspace_id, getattr(row, f"{kind}_id")): row for row in rows}
        for card in cards:
            setattr(card, attr, by_holder.get((card.makerspace_id, card.pk)))
    if kind == "event_card" and not for_list:
        from apps.events.id_cards_holder import prepare_chunk
        prepare_chunk(cards)
    if kind == "member_card":
        _members(cards)
    if kind == "staff_card":
        _staff(cards)
    if kind in ("member_card", "staff_card"):
        prefetch_related_objects(cards, "membership__unit_assignment__unit__parent__parent__parent")
        for card in cards:
            if card.membership:
                card.membership._render_unit = getattr(card.membership, "unit_assignment", None)


def _members(cards):
    from apps.boxes.models import QrCode
    from apps.makerspaces.membership_renewals import grace_end
    from apps.makerspaces.models import MembershipRequest
    from apps.makerspaces.models_membership_records import MembershipTitleAssignment
    from apps.makerspaces.models_membership_terms import MembershipTerm

    membership_ids = {card.membership_id for card in cards if card.membership_id}
    memberships = [card.membership for card in cards if card.membership_id]
    terms = MembershipTerm.objects.filter(membership_id__in=membership_ids)
    with_terms = set(terms.values_list("membership_id", flat=True).distinct())
    now = timezone.now()
    current = {}
    for row in terms.filter(status="active", starts_at__lte=now).select_related("plan", "membership__makerspace", "renewal_payment"):
        previous = current.get(row.membership_id)
        if grace_end(row) > now and (previous is None or previous.ends_at < row.ends_at):
            current[row.membership_id] = row
    titles = {}
    assignments = MembershipTitleAssignment.objects.filter(
        servable_q("membership__makerspace"), membership_id__in=membership_ids, title__archived_at__isnull=True,
    )
    for row in assignments.select_related("title").order_by("-is_primary", "title__sort_order", "title__name", "pk"):
        titles.setdefault(row.membership_id, row.title)
    requests = {}
    for row in MembershipRequest.objects.filter(makerspace_id__in={m.makerspace_id for m in memberships},
            user_id__in={m.user_id for m in memberships}, state="active").exclude(
            application_schema__isnull=True).order_by("makerspace_id", "user_id", "-decided_at", "-pk").distinct(
            "makerspace_id", "user_id"):
        requests[(row.makerspace_id, row.user_id)] = row
    for membership in memberships:
        term = current.get(membership.pk)
        membership._render_term_state = ("current", term) if term else (
            "ended" if membership.pk in with_terms else "open", None)
        membership._render_title = titles.get(membership.pk)
        membership._render_request = requests.get((membership.makerspace_id, membership.user_id))
    qr = {(row.makerspace_id, row.target_id): row.payload for row in QrCode.objects.filter(
        makerspace_id__in={card.makerspace_id for card in cards}, target_id__in=[card.pk for card in cards],
        target_type=QrCode.TargetType.MEMBER_CARD, status=QrCode.Status.ACTIVE)}
    for card in cards:
        card._render_desk_payload = qr.get((card.makerspace_id, card.pk))


def _staff(cards):
    from apps.makerspaces.models import MemberCard
    from .staff_card_roles import MACHINE_ROLES, role_slugs

    prefetch_related_objects(cards, "membership__additional_roles__role")
    memberships = [card.membership for card in cards if card.membership_id]
    membership_ids = {row.pk for row in memberships if MACHINE_ROLES.intersection(role_slugs(row))}
    names = _machine_names(membership_ids)
    photos = {}
    rows = MemberCard.objects.filter(makerspace_id__in={m.makerspace_id for m in memberships},
                                     membership__user_id__in={m.user_id for m in memberships},
                                     revoked_at__isnull=True).exclude(photo_object_key="").select_related("membership", "makerspace")
    for row in rows.order_by("pk"):
        photos.setdefault((row.makerspace_id, row.membership.user_id), row)
    for card in cards:
        if card.membership:
            card.membership._render_machine_names = names[card.membership_id]
            card._render_member_photo = photos.get((card.makerspace_id, card.membership.user_id))
    if photos:
        rows = CardPhotoCutout.objects.filter(member_card_id__in=[row.pk for row in photos.values()])
        by_holder = {(row.makerspace_id, row.member_card_id): row for row in rows}
        for photo in photos.values():
            photo._render_cutout = by_holder.get((photo.makerspace_id, photo.pk))


def _machine_names(membership_ids):
    names = defaultdict(list)
    if membership_ids:
        from apps.machines.models_membership_scope import MembershipMachineScope, MembershipMachineTypeScope
        for model, field in ((MembershipMachineTypeScope, "machine_type__name"),
                             (MembershipMachineScope, "machine__name")):
            for pk, name in model.objects.filter(membership_id__in=membership_ids).values_list("membership_id", field):
                names[pk].append(name)
    return names
