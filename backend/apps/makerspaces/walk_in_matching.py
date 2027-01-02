"""Find the walk-in a space already holds, by the phone number they gave (decision 2135, persona-fx-borrowers F5).

A walk-in's phone is free text, so numbers are compared by their digits. Only walk-ins of this one space that the
actor may see are ever compared or named. Nothing is said about their standing.
"""
import re

from django.db.models import CharField, F, Func, Q, Value
from django.db.models.lookups import Contains

from apps.accounts import rbac
from apps.accounts.pii_presentation import pii_visible
from apps.accounts.staff_identity import person_q

MIN_DIGITS = 6
MAX_MATCHES = 10


def _digits(value):
    return re.sub(r"[^0-9]", "", value or "").lstrip("0")  # "0151", "0049" and "+49" differ only in what leads


def search_digits(term):
    """The digits to look for when a search text is a phone number, else ''."""
    found = _digits(term) if re.fullmatch(r"[0-9+\s().\-/]+", term or "") else ""
    return found if len(found) >= MIN_DIGITS else ""


def same_phone(one, other):
    """The same number, with or without its country code."""
    one, other = sorted((_digits(one), _digits(other)), key=len)
    if len(one) < MIN_DIGITS:
        return False
    return one == other or (len(one) >= 8 and len(other) - len(one) <= 3 and other.endswith(one))


def phone_q(digits, prefix=""):
    """Walk-ins whose phone contains these digits."""
    stored = Func(F(f"{prefix}phone"), Value("[^0-9]"), Value(""), Value("g"),
                  function="REGEXP_REPLACE", output_field=CharField())
    return Q(**{f"{prefix}is_walk_in": True}) & Q(Contains(stored, digits))


def phone_contains(user, digits):
    """`phone_q` for a row already read."""
    return bool(digits) and user.is_walk_in and digits in re.sub(r"[^0-9]", "", user.phone or "")


def matching_walk_ins(actor, makerspace, phone):
    """Walk-ins of this space with the same number: members the actor's unit reaches, and guests for space-wide staff."""
    from apps.makerspaces.guest_pass_invites import known_to_staff
    from apps.makerspaces.member_unit_scope import is_narrowed, narrow_memberships
    from apps.makerspaces.models import GuestPass, MakerspaceMembership
    digits = _digits(phone)
    if len(digits) < MIN_DIGITS:
        return []
    action = rbac.Action.ISSUE_DIRECT_LOAN
    near = phone_q(digits[-MIN_DIGITS:], "user__")
    members = narrow_memberships(MakerspaceMembership.objects.filter(
        person_q("user__"), near, makerspace=makerspace, status="active", user__is_active=True,
    ).select_related("user"), actor, makerspace.pk, action)
    people = {row.user_id: row.user for row in members}
    if not is_narrowed(actor, makerspace.pk, action):
        passes = known_to_staff(GuestPass.objects).filter(
            person_q("holder__"), phone_q(digits[-MIN_DIGITS:], "holder__"), makerspace=makerspace, holder__is_active=True,
        ).select_related("holder")
        people.update((row.holder_id, row.holder) for row in passes)
    found = [user for user in people.values() if same_phone(user.phone, phone)]
    return sorted(found, key=lambda user: (user.display_name.casefold(), user.pk))[:MAX_MATCHES]


class PossibleDuplicate(Exception):
    """The number belongs to walk-ins this space already holds. ``candidates`` is what the desk may read."""

    def __init__(self, actor, makerspace, people):
        named = pii_visible(actor, makerspace.pk)
        self.candidates = [{"user_id": user.pk, "display_name": user.display_name if named else user.username}
                           for user in people]


def use_existing(actor, makerspace, user_id, phone):
    """The record staff picked from the matches, able to borrow today: their membership, live pass, or a new pass."""
    from django.utils.translation import gettext
    from rest_framework.exceptions import PermissionDenied

    from apps.hardware_requests.lending_privacy import refusals_about
    from apps.makerspaces.guest_pass_issue import issue_staff_pass
    from apps.makerspaces.guest_pass_queries import active_pass_for
    from apps.makerspaces.models import MakerspaceMembership
    from apps.makerspaces.walk_in_services import walk_in_creates_guest_pass
    user = next((person for person in matching_walk_ins(actor, makerspace, phone) if person.pk == user_id), None)
    refused = PermissionDenied(gettext("This record cannot be used for a handout now. Ask someone who manages members."))
    if user is None or user.access_status != user.AccessStatus.ACTIVE:
        raise refused
    membership = MakerspaceMembership.objects.filter(makerspace=makerspace, user=user, status="active").first()
    if membership is not None:
        return membership
    live = active_pass_for(user, makerspace)
    if live is not None:
        return live
    if not walk_in_creates_guest_pass(makerspace):
        raise refused
    with refusals_about(actor, makerspace.pk, user):  # the desk may hand out, not read member rules (2408)
        return issue_staff_pass(actor, makerspace, user)[0]
