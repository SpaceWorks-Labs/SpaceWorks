"""Boundary validation shared by generic and typed manual usage."""

from django.utils.translation import gettext
from datetime import datetime

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts.staff_identity import person_q
from apps.accounts.models import User
from apps.core.lock_order import lock_audited_rows, lock_makerspaces
from apps.machines.models import Machine


def lock_attributed_member(member):
    """Lock the named account before any machine row: users come first in the lock order.

    It decides nothing; ``validate_attribution`` still checks the person afterwards."""
    member_id = member.pk if isinstance(member, User) else member
    if type(member_id) is int and member_id > 0:
        User.objects.select_for_update(of=("self",), no_key=True).filter(pk=member_id).first()


def lock_machine_for_usage(machine, member):
    """The space, then the named account, then the machine row."""
    lock_makerspaces((machine.makerspace_id,), role="write")
    lock_attributed_member(member)
    rows = Machine.objects.filter(pk=machine.pk, makerspace_id=machine.makerspace_id)
    return lock_audited_rows(rows, role="write").get()


def validate_attribution(machine, member=None, started_at=None):
    if member is not None:
        member_id = member.pk if isinstance(member, User) else member
        if type(member_id) is not int or member_id <= 0:
            raise ValidationError({"member": gettext("Choose an active member of this makerspace.")})
        member = User.objects.select_for_update(of=("self",), no_key=True).filter(
            person_q(), pk=member_id,
            is_active=True, access_status="active", is_tenant_dump_stub=False,
            retired_at__isnull=True, deletion_requested_at__isnull=True,
            account_purged_at__isnull=True,
            makerspace_memberships__makerspace_id=machine.makerspace_id,
            makerspace_memberships__status="active",
            makerspace_memberships__track="community",
        ).first()
        if member is None:
            raise ValidationError({"member": gettext("Choose an active member of this makerspace.")})
    if started_at is not None and (not isinstance(started_at, datetime)
            or timezone.is_naive(started_at) or started_at > timezone.now()):
        raise ValidationError({"started_at": gettext("Enter a past time including its timezone.")})
    return member
