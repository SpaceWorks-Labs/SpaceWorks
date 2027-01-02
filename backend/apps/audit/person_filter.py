"""Filter the audit list by a person's name (decision 2263f).

A row matches when the person did it, or when it is about them as a member. The filter is applied to rows
already limited to the reader's spaces, areas and member units, so it narrows and never adds. The second
half counts only in spaces where the reader manages members: elsewhere a hit would tell a reader whose
name belongs to a membership number the row shows. For the same reason a platform superadmin finds members only
through an open window on personal data (#111 Q12), as in every other list. "Done by" is a name the row shows.
"""

from django.db.models import CharField, Q
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Cast

from apps.accounts import rbac
from apps.accounts.pii_access import open_windows

from .member_scope import MEMBERSHIP_TARGET, known_actor_q

MAX_WORDS = 6


def name_q(term, prefix):
    """Every word must appear in the person's name or username, so "Ana Silva" finds first and last name."""
    match = Q()
    for word in term.split()[:MAX_WORDS]:
        match &= (Q(**{f"{prefix}__username__icontains": word}) | Q(**{f"{prefix}__first_name__icontains": word})
                  | Q(**{f"{prefix}__last_name__icontains": word}) | Q(**{f"{prefix}__display_name__icontains": word}))
    return match


def filter_person(actor, queryset, term):
    from apps.makerspaces.models import MakerspaceMembership
    term = (term or "").strip()
    if not term:
        return queryset
    named = MakerspaceMembership.all_tracks.filter(name_q(term, "user"))
    windows = open_windows(actor)
    if windows is not None:
        spaces, people = windows
        named = named.filter(Q(makerspace_id__in=spaces) | Q(user_id__in=people))
    members = rbac.scope_by_action(actor, rbac.Action.MANAGE_MEMBERS, named)\
        .order_by().annotate(as_text=Cast("pk", CharField())).values("as_text")
    return queryset.alias(_about_member=KeyTextTransform("membership_id", "meta")).filter(
        (name_q(term, "actor") & known_actor_q(actor)) | Q(target_type=MEMBERSHIP_TARGET, target_id__in=members)
        | Q(_about_member__in=members))
