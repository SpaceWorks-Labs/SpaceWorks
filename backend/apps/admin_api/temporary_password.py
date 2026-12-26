"""Decision 2255: when may a manager be shown a temporary password for someone's account?

Only when a manager of one space created the account, nobody ever signed in to it, no contact on it is
confirmed, and nothing outside that space refers to it. Everything the account can open is then what that
space recorded itself. Anyone else receives a reset e-mail at their own address.
"""

from django.apps import apps
from django.db.models import Q

from apps.accounts.login_security_contract import ALERT_PASSWORD_CHANGED
from apps.accounts.merge_registry import discovered
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace

# Rows the platform itself keeps for an account, whoever created it: its profile shell and its keys.
_PLATFORM_ROWS = {
    ("makerspaces.AccountProfile", "user"),
    ("encryption.AccountPiiKey", "user"),
    ("encryption.PiiAccountWriteFence", "user"),
}


def creating_space_id(target, space_ids):
    """The one space among `space_ids` whose manager created this account, or None."""
    return AuditLog.objects.filter(
        action="staff.created", makerspace_id__in=space_ids,
        target_type=User._meta.label_lower, target_id=str(target.pk),
    ).exclude(Q(actor__is_superuser=True) | Q(actor__role=User.Role.SUPERADMIN)).values_list(
        "makerspace_id", flat=True).first()


def may_show_temporary_password(target, space_ids):
    """Call with the account row locked FOR UPDATE: a new row referring to it then waits for this answer."""
    if (target.last_login or target.email_verified_at or target.phone_verified_at or target.phone_e164
            or not target.is_active):
        return False
    space_id = creating_space_id(target, space_ids)
    return space_id is not None and not _has_records_outside(target, space_id)


def _has_records_outside(target, space_id):
    """Fail closed: a row counts as outside unless it names this space. Sign-ins, devices and linked
    providers name no space, so they are found here too. Tokens, networks and devices are deleted after a
    time; the lasting proof that someone signed in is the audit row with the person as its actor."""
    relations, columns = discovered()
    for label, name in sorted(relations | columns):
        model = apps.get_model(label)
        if (label, name) in _PLATFORM_ROWS or model._meta.proxy or not model._meta.managed:
            continue
        rows = model._base_manager.filter(**{name: target.pk})
        if label == "accounts.SecurityAlert":
            rows = rows.exclude(kind=ALERT_PASSWORD_CHANGED)  # an earlier reset told the person
        if label == "audit.AuditLog":  # and noted each step of that (queued, skipped, sent) under the person's own name
            rows = rows.exclude(action__startswith="auth.security_alert_", meta__kind=ALERT_PASSWORD_CHANGED)
        spaces = [field.name for field in model._meta.concrete_fields
                  if field.related_model is Makerspace]
        if "makerspace" in spaces:
            inside = Q(makerspace=space_id)
            for other in spaces:  # a payment or pass taken through another space belongs there too
                inside &= Q(**{other: space_id}) | Q(**{f"{other}__isnull": True})
            rows = rows.exclude(inside)
        if rows.exists():
            return True
    return False
