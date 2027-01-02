"""Minors and co-membership on the global profile (SECURITY-REVIEW H4, decision 336a/b).

A person is a minor when any space recorded them as one (an uncleared `MinorProfile` that is still
under that space's age of majority). Their global profile is never platform-wide: only the person
and members of one of the minor's own spaces read it, and the open web additionally needs a
CURRENT guardian consent in every space that recorded them (the existing guardian flow). The
minors switch of a space is deliberately not consulted: switching the feature off does not make a
child an adult, so the check fails closed.

`shares_space` is also the "co-member" test of decision 336b: people who share an active space see
role titles and vouches; everyone else sees only what is public about the person.
"""

from django.db.models import Exists, OuterRef

from .models import MakerspaceMembership
from .models_account_profile import AccountProfile


def minor_rows(user):
    from .community_policy import policy_for
    from .minors import is_minor
    from .models import MinorProfile

    rows = MinorProfile.objects.filter(user_id=user.pk, cleared_at__isnull=True).select_related("makerspace")
    return [row for row in rows if is_minor(row, policy_for(row.makerspace))]


def is_minor_account(user):
    return bool(minor_rows(user))


def minor_account_ids(user_ids):
    """The batch form of `is_minor_account`: which of these accounts any space still records as a minor."""
    from .community_policy import policy_for
    from .minors import is_minor
    from .models import MinorProfile

    policies, found = {}, set()
    for row in MinorProfile.objects.filter(user_id__in=user_ids, cleared_at__isnull=True).select_related("makerspace"):
        if row.makerspace_id not in policies:
            policies[row.makerspace_id] = policy_for(row.makerspace)
        if is_minor(row, policies[row.makerspace_id]):
            found.add(row.user_id)
    return found


def guardian_consented(user):
    """True when every space that recorded the person as a minor holds a current guardian consent."""
    from .minors import current_consent

    return all(current_consent(row) is not None for row in minor_rows(user))


def minor_without_consent(user):
    """The one rule for withholding a child from the public: a recorded minor lacking a guardian's consent."""
    return is_minor_account(user) and not guardian_consented(user)


def minors_without_consent(user_ids):
    """The batch form of `minor_without_consent`; only recorded minors cost a query of their own."""
    from apps.accounts.models import User

    return {user.pk for user in User.objects.filter(pk__in=minor_account_ids(user_ids))
            if not guardian_consented(user)}


def open_web_profiles():
    """Account profiles flagged with ``recorded_minor``, so an adult costs no extra query."""
    from .models import MinorProfile

    return AccountProfile.objects.annotate(recorded_minor=Exists(
        MinorProfile.objects.filter(user_id=OuterRef("user_id"), cleared_at__isnull=True)))


def active_space_ids(user):
    return set(MakerspaceMembership.all_tracks.filter(user_id=user.pk, status="active")
               .values_list("makerspace_id", flat=True))


def shared_space_ids(user, viewer):
    """Spaces where BOTH are active members; empty for an anonymous or missing viewer."""
    if viewer is None or not getattr(viewer, "is_authenticated", False) or viewer.pk is None:
        return set()
    return active_space_ids(user) & active_space_ids(viewer)


def shares_space(user, viewer):
    return bool(shared_space_ids(user, viewer))
