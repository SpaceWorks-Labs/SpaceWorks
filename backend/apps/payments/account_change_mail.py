"""Decision 2425: a changed payment account is a security warning, so it also goes by mail.

The same durable platform mail as the other account security notices: an audit receipt, one outbox row per
reader and a registered source that writes the text when it is sent. It is platform mail, so no space switch,
category or personal mute stops it, and a space frozen for a move does not lose it.
"""

import logging

from django.db import transaction
from django.db.models import Q
from django.utils import formats
from django.utils.translation import gettext

from apps.accounts.models import User
from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace, MakerspaceMembership
from apps.makerspaces.servability import public_availability_queryset

logger = logging.getLogger(__name__)

SOURCE = "payments.account_changed"
EVENT = "payment_account_changed"
ACTION = "payments.account_change_notice_queued"
PROVIDERS = {"stripe": "Stripe", "razorpay": "Razorpay", "connect": "Stripe Connect", "hosting": "hosting billing"}


def _manager_accounts(space):
    """Everybody who holds the Space Manager role here, whatever they chose to be told about."""
    role = MakerspaceMembership.Role.SPACE_MANAGER
    held = MakerspaceMembership.objects.filter(
        Q(assigned_role__isnull=True, role=role) | Q(assigned_role__legacy_role=role, assigned_role__makerspace=space),
        makerspace=space, status="active", user__is_active=True,
        user__access_status=User.AccessStatus.ACTIVE, user__is_tenant_dump_stub=False,
    )
    return list(User.objects.filter(pk__in=held.values("user_id")).order_by("pk"))


def _platform_admins():
    return list(User.objects.filter(
        is_superuser=True, is_active=True, access_status=User.AccessStatus.ACTIVE,
    ).exclude(email="").order_by("pk"))


def recipients(space):
    """Managers with a confirmed address; with at most one manager the platform's administrators too."""
    managers = _manager_accounts(space)
    people = {user.pk: user for user in managers if user.email and user.email_verified_at}
    if len(managers) <= 1:
        people.update({user.pk: user for user in _platform_admins()})
    return list(people.values())


def _queue_space(space, actor, by, provider):
    from apps.integrations.platform_mail_intents import queue as queue_mail

    people = recipients(space)
    if not people:
        return
    receipt = audit.record(actor, ACTION, target=space, meta={"provider": provider, "by": by})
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


def _who(receipt):
    by = receipt.meta.get("by")
    if by == "platform":
        return gettext("The platform team")
    if by == "stripe" or receipt.actor is None:
        return "Stripe"
    return receipt.actor.display_name or receipt.actor.get_username()


def _text(space, receipt):
    from apps.makerspaces.local_time import to_local

    at = to_local(space, receipt.created_at)
    body = gettext(
        "{who} changed the {provider} account or keys that payments of {space} go through, on {when}.\n\n"
        "If you do not know about this change: sign in, open the space settings and check the payment account, "
        "change your password, turn on two-step sign-in, and contact the platform operator."
    ).format(who=_who(receipt), provider=PROVIDERS[receipt.meta["provider"]], space=space.name,
             when=f"{formats.date_format(at, 'DATETIME_FORMAT')} {at.tzname()}")
    return gettext("Where payments go has changed"), body


def prepare(log):
    receipt = AuditLog.objects.filter(pk=log.source_id, action=ACTION).first()
    if receipt is None or log.event != EVENT or receipt.meta.get("provider") not in PROVIDERS:
        return False
    space = Makerspace.objects.filter(pk=receipt.target_id).first()
    user = User.objects.filter(pk=log.recipient_id, is_tenant_dump_stub=False,
                               merged_into__isnull=True, retired_at__isnull=True).first()
    if space is None or user is None or not user.email or not (user.email_verified_at or user.is_superuser):
        return False
    from apps.integrations.delivery_content import render
    from config.locale_resolution import override_for

    with override_for(user=user):
        subject, body = _text(space, receipt)
        render(log, to_email=user.email, subject=subject, text_body=body)
    return True


def register():
    from apps.integrations.delivery_sources import DeliverySource, register as register_source

    register_source(SOURCE, DeliverySource(prepare, digestible=False))
