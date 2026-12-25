"""Which of the source's rows carry staff authority, and when a merge may move them (aud-security P2-F2).

Two emailed codes prove a mailbox, never a second factor. When the source has an authenticator or a passkey, a
merge proven by emailed codes alone moves the person's member data but none of the rows below: they stay on the
shell and are revoked there. Proving that factor (``credentials``: password with the authenticator code or a
passkey) moves them, unless a factor was added since the earliest security alert still open.
"""

from django.db.models import Q

from apps.accounts.models_account_merge import AccountMergeIntent as Intent

_ANY = Q()
#: ``(model label, user column)`` -> the rows of that reference that carry authority.
AUTHORITY = {
    ("makerspaces.MakerspaceMembership", "user_id"): Q(track="staff"),
    ("organizations.OrganizationMembership", "user_id"): ~Q(granted_actions=[]) | ~Q(governance_actions=[]),
    ("makerspaces.ModuleSettingsGrant", "grantee_id"): _ANY,
    ("makerspaces.StationOperatorLease", "actor_id"): _ANY,
    ("bookings.BookingSpaceStaffGrant", "user_id"): _ANY,
    ("machines.MachineOperator", "user_id"): _ANY,
    ("events.EventStaffGrant", "user_id"): _ANY,
    ("events.EventRoleAssignment", "member_id"): ~Q(delegated_permissions=[]),
    ("apiclients.ApiClient", "created_by_id"): _ANY,
    ("apiclients.ApiKeyRequest", "requester_id"): _ANY,
    ("apiclients.OAuthAppRegistration", "created_by_id"): _ANY,
}


def withheld(intent, source):
    """True when this proof may not move staff authority. Read it before the source's credentials are revoked."""
    from apps.accounts.account_merge_preview import has_factor

    return (intent.method != Intent.Method.CREDENTIALS and has_factor(source)) or new_factor(source)


def new_factor(source):
    """Whether a second factor is younger than an alert its owner may not have read: it may not be the owner's.

    New recovery codes count, because they stand in for the authenticator and need only the password. The
    ``credentials`` proof is refused then (``account_merge_proofs``); emailed codes still go to the owner's mailbox.
    """
    from apps.accounts.models import UserMFA, WebAuthnCredential
    from apps.audit.models import AuditLog
    from apps.accounts.security_not_me_methods import open_since

    since = open_since(source.pk)
    return since is not None and (UserMFA.objects.filter(user=source, enabled_at__gte=since).exists()
                                  or WebAuthnCredential.objects.filter(user=source, created_at__gte=since).exists()
                                  or AuditLog.objects.filter(actor=source, action="auth.mfa_recovery_regenerated",
                                                             created_at__gte=since).exists())


def movable_rows(source_id):
    """``(model, column, pk, makerspace_id, label)`` for the membership and authority rows a space should hear about."""
    from django.apps import apps

    found = []
    for (label, column), condition in AUTHORITY.items():
        try:
            model = apps.get_model(label)
        except LookupError:
            continue
        # A person's community membership is not authority, but its managers still see it change hands.
        wanted = _ANY if label == "makerspaces.MakerspaceMembership" else condition
        for row in model._base_manager.filter(wanted, **{column: source_id}).order_by("pk"):
            space_id = getattr(row, "makerspace_id", None) or getattr(getattr(row, "machine", None), "makerspace_id", None)
            if space_id is not None:
                found.append((model, column, row.pk, space_id, label))
    return found


def record_moves(survivor, source_id, record_id, candidates):
    """One ``membership.account_merged`` entry in each space whose rows now belong to the survivor (P2-F22)."""
    from apps.audit import services as audit
    from apps.makerspaces.models import Makerspace

    moved = {}
    for model, column, pk, space_id, label in candidates:
        if model._base_manager.filter(pk=pk, **{column: survivor.pk}).exists():
            moved.setdefault(space_id, set()).add(label)
    for space in Makerspace.objects.filter(pk__in=moved).order_by("pk"):
        audit.record(survivor, "membership.account_merged", makerspace=space, target=survivor, meta={
            "source_id": source_id, "record_id": record_id, "record_types": sorted(moved[space.pk])})


def rows(model, column, source_id):
    """The source's authority rows behind one classified reference."""
    condition = AUTHORITY.get((model._meta.label, column))
    found = model._base_manager.filter(**{column: source_id})
    return found.none() if condition is None else found.filter(condition)
