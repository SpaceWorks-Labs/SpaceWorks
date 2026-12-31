"""Decision 2425: a changed payment account is a security warning, so it also goes by mail.

The same durable platform mail as the other account security notices: an audit receipt, one outbox row per
reader and a registered source that writes the text when it is sent. It is platform mail, so no space switch,
category or personal mute stops it, and a space frozen for a move does not lose it.
"""

import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import formats, timezone
from django.utils.translation import gettext, gettext_noop

from apps.accounts import rbac
from apps.accounts.models import User
from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.makerspaces.colleague_names import namer
from apps.makerspaces.models import Makerspace, MakerspaceMembership
from apps.makerspaces.servability import public_availability_queryset

logger = logging.getLogger(__name__)

SOURCE = "payments.account_changed"
EVENT = "payment_account_changed"
ACTION = "payments.account_change_notice_queued"
PROVIDERS = {"stripe": "Stripe", "razorpay": "Razorpay", "connect": "Stripe Connect", "hosting": "hosting billing"}
# What members read or follow when they pay, outside any provider. Named by kind only, never by value.
DETAILS = {
    "upi": gettext_noop("the UPI ID or payee name"),
    "instructions": gettext_noop("the payment instructions"),
    "unit_instructions": gettext_noop("the payment instructions of a member unit"),
    "plan_instructions": gettext_noop("the payment instructions of a membership plan"),
    "footer": gettext_noop("the text at the foot of bills"),
}
SETTLED = timedelta(days=7)
ROLE_CHANGES = ("staff.created", "staff.roles_changed", "staff.membership_updated", "membership.role_changed",
                "staff_role.granted", "staff_role.changed", "staff_role.restored", "staff_role.invitation_accepted")


def _manager_accounts(space):
    """Everybody who holds the Space Manager role here, whatever they chose to be told about.

    Each carries ``held_since``: the latest moment their standing here was made or changed.
    """
    role = MakerspaceMembership.Role.SPACE_MANAGER
    rows = MakerspaceMembership.staff_tracks.filter(
        Q(assigned_role__isnull=True, role=role) | Q(assigned_role__legacy_role=role, assigned_role__makerspace=space),
        makerspace=space, status="active", user__is_active=True,
        user__access_status=User.AccessStatus.ACTIVE, user__is_tenant_dump_stub=False,
    ).select_related("user").order_by("user_id")
    people = []
    for row in rows:
        user = row.user
        user.held_since = _held_since(space, row)
        people.append(user)
    return people


def _held_since(space, row):
    """No time of the right itself is stored: the membership's own dates, or a later audit row about it."""
    changed = AuditLog.objects.filter(
        Q(target_type="accounts.user", target_id=str(row.user_id))
        | Q(target_type="makerspaces.makerspacemembership", target_id=str(row.pk)),
        makerspace=space, action__in=ROLE_CHANGES,
    ).order_by("-created_at").values_list("created_at", flat=True).first()
    return max(at for at in (row.created_at, row.activated_at, changed) if at is not None)


def _platform_admins():
    return list(User.objects.filter(
        is_superuser=True, is_active=True, access_status=User.AccessStatus.ACTIVE,
    ).exclude(email="").order_by("pk"))


def recipients(space, actor):
    """Managers with a confirmed address; the platform's administrators too, unless one of those managers
    is somebody other than the actor and has held the role for a week."""
    people = {user.pk: user for user in _manager_accounts(space) if user.email and user.email_verified_at}
    settled = timezone.now() - SETTLED
    actor_id = getattr(actor, "pk", None)
    if not any(user.pk != actor_id and user.held_since <= settled for user in people.values()):
        people.update({user.pk: user for user in _platform_admins()})
    return list(people.values())


def _queue_space(space, actor, by, provider):
    from apps.integrations.platform_mail_intents import queue as queue_mail

    people = recipients(space, actor)
    if not people:
        return
    # The action is written out: the move check reads it from the source (tenant_migration.E015).
    receipt = audit.record(actor, "payments.account_change_notice_queued", target=space,
                           meta={"provider": provider, "by": by})
    for user in people:
        queue_mail(receipt, user, source_kind=SOURCE, event=EVENT)


def queue(spaces, actor, by, provider):
    """``spaces`` filters the spaces whose money moved. ``by`` is "user", "platform" or "stripe".

    Written inside the change's own transaction; a failure here never undoes the change.
    """
    try:
        # Paused spaces too: platform mail needs nothing from the space. Archived ones are left out.
        for space in public_availability_queryset(Makerspace.objects.filter(**spaces)).order_by("pk"):
            with transaction.atomic():
                _queue_space(space, actor, by, provider)
    except Exception:  # no exception text: it can carry addresses
        logger.warning("payment_account_change_mail_failed", extra={"provider": provider})


def _who(receipt, space, reader):
    by = receipt.meta.get("by")
    if by == "platform":
        return gettext("The platform team")
    if by == "stripe" or receipt.actor is None:
        return "Stripe"
    known = namer(reader, space.pk, rbac.Action.MANAGE_MAKERSPACE)  # decision 2375
    return known(receipt.actor, receipt.actor.display_name or receipt.actor.get_username())


def _text(space, receipt, reader):
    from apps.makerspaces.local_time import to_local

    at = to_local(space, receipt.created_at)
    kind = receipt.meta["provider"]
    check = gettext(
        "If you do not know about this change: sign in, open the space settings and check the payment details, "
        "change your password, turn on two-step sign-in, and contact the platform operator.")
    if kind in DETAILS:
        body = gettext("{who} changed {what} that members of {space} use to pay, on {when}.")
    else:
        body = gettext("{who} changed the {provider} account or keys that payments of {space} go through, on {when}.")
        if receipt.meta.get("by") == "platform":  # their own account and settings hold nothing to repair
            check = gettext("If you did not expect this change, ask the platform operator. "
                            "There is nothing to change in your own account.")
    body = body.format(who=_who(receipt, space, reader), provider=PROVIDERS.get(kind), what=gettext(DETAILS.get(kind, "")),
                       space=space.name, when=f"{formats.date_format(at, 'DATETIME_FORMAT')} {at.tzname()}")
    return gettext("Where payments go has changed"), f"{body}\n\n{check}"


def prepare(log):
    receipt = AuditLog.objects.filter(pk=log.source_id, action=ACTION).first()
    if receipt is None or log.event != EVENT or receipt.meta.get("provider") not in {*PROVIDERS, *DETAILS}:
        return False
    space = Makerspace.objects.filter(pk=receipt.target_id).first()
    user = User.objects.filter(pk=log.recipient_id, is_tenant_dump_stub=False,
                               merged_into__isnull=True, retired_at__isnull=True).first()
    if space is None or user is None or not user.email or not (user.email_verified_at or user.is_superuser):
        return False
    from apps.integrations.delivery_content import render
    from config.locale_resolution import override_for

    with override_for(user=user):
        subject, body = _text(space, receipt, user)
        render(log, to_email=user.email, subject=subject, text_body=body)
    return True


def register():
    from apps.integrations.delivery_sources import DeliverySource, register as register_source

    register_source(SOURCE, DeliverySource(prepare, digestible=False))
