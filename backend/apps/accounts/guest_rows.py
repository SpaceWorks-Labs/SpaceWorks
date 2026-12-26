"""Whether a space that erased a guest wrote something about them since (decision 2387).

The erasure blanks rows and leaves them, because loans, payments and passes stay as history. Told by when a row was made and
never by empty text: a guest who gave no name is still known. A row that carries no time of its own is judged by the row
that names the person; when neither has one, the space knows the person.
"""

from django.db.models import DateTimeField, Q
from django.utils import timezone

#: The other times of these rows can lie in the future of an old visit.
MADE = {"presence.PresenceSession": ("started_at",)}


def _made(model):
    """The columns that say when a row was made."""
    if model._meta.label in MADE:
        return MADE[model._meta.label]
    times = [field for field in model._meta.concrete_fields if isinstance(field, DateTimeField)]
    made = [field for field in times if field.auto_now_add or field.default is timezone.now]
    for chosen in (made, [field for field in times if field.auto_now], times):
        if chosen:
            return tuple(field.name for field in chosen)
    return ()


def _since(model, path, when):
    """Q for the rows made after ``when``; ``path`` leads to the person. None when no time is known on the way."""
    prefix, steps = "", path.split("__")
    for step in steps:
        if names := _made(model):
            result = Q()
            for name in names:
                result |= Q(**{f"{prefix}{name}__gt": when})
            return result
        model, prefix = model._meta.get_field(step).related_model, f"{prefix}{step}__"
        if step == steps[-1]:
            return None
    return None


def knows_again(user, makerspace_id, when):
    """True when the space holds a live pass, an open obligation or any row about the person made after ``when``."""
    from apps.accounts.account_deletion_blockers import obligations_in_space
    from apps.accounts.account_deletion_discovery import address_tenant_ids, aliases, owned_rows
    from apps.makerspaces.models import GuestPass

    accounts = aliases(user)
    passes = GuestPass.objects.filter(makerspace_id=makerspace_id, holder__in=accounts, status__in=GuestPass.LIVE_STATUSES)
    if (passes.exists() or obligations_in_space([user], makerspace_id).get(user.pk)):
        return True
    for account in accounts:
        if makerspace_id in address_tenant_ids(account):
            return True
        for model, rows, owners, tenants in owned_rows(account):
            here = Q()
            for path in tenants:
                here |= Q(**{path: makerspace_id})
            for owner in owners:
                found = rows.filter(here, **{owner: account.pk})
                newer = _since(model, owner, when)
                if (found if newer is None else found.filter(newer)).exists():
                    return True
    return False
