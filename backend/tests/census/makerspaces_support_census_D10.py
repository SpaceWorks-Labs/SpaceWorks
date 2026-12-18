"""Real tenant/member/staff worlds for the makerspaces state matrices; no authority or gate doubles."""
from types import SimpleNamespace
from uuid import uuid4

from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.makerspaces.local_time import to_local
from apps.makerspaces.models import CommunityPolicy, MakerspaceRole
from apps.payments.models import MakerspacePaymentSettings
from tests.accounts.account_factories import make_membership, make_staff
from tests.modules.switch_matrix_helpers import LIVE_FEATURES, MODULE_KEYS, live_space


def world(*, volunteer=True, kind="discount", amount=5, days=0, block=60):
    """A tenant with `membership` on, one manager, one active member and a volunteer policy."""
    tag = uuid4().hex[:12]
    features = set(LIVE_FEATURES) if volunteer else set(LIVE_FEATURES) - {"membership.volunteer_credit"}
    space = live_space("d10-ms-" + tag, MODULE_KEYS, features=features)
    actor = make_staff(space, username="d10-ms-manager-" + tag)
    member = User.objects.create_user(username="d10-ms-member-" + tag, password=None)
    make_membership(member, space)
    CommunityPolicy.objects.update_or_create(makerspace=space, defaults={
        "volunteer_minutes_per_credit": block, "volunteer_credit_kind": kind,
        "volunteer_credit_amount": amount, "volunteer_credit_days": days})
    currency = MakerspacePaymentSettings.for_makerspace(space).default_currency
    return SimpleNamespace(space=space, actor=actor, member=member, currency=currency.lower(),
                           member_role=MakerspaceRole.objects.get(makerspace=space, slug="member"))


def today(space):
    return to_local(space, timezone.now()).date()


def audits_since(offset):
    return [(row.action, row.actor_id, row.makerspace_id, row.target_type, row.target_id, row.meta)
            for row in AuditLog.objects.order_by("pk")[offset:]]


def audit_row(actor, space, action, row, meta):
    return (action, actor.pk if actor is not None else None, space.pk, row._meta.label_lower, str(row.pk), meta)


def messages(detail):
    """A DRF ValidationError/APIException detail as plain strings (codes are checked separately)."""
    if isinstance(detail, dict):
        return {key: messages(value) for key, value in detail.items()}
    if isinstance(detail, list):
        return [messages(value) for value in detail]
    return str(detail)
