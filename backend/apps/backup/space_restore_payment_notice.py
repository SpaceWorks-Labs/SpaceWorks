"""A space restore can put an old payment account back (backend-B09-r10 F2, decision 2369).

The preview names the providers it would change, and the payment managers are told afterwards as for any
other change. A paused space is not told: nothing is sent from it meanwhile.
"""

import logging

from apps.backup.capture_managers import every_row
from apps.makerspaces.models_member_units import MemberUnit
from apps.makerspaces.models_membership_plans import MembershipPlan
from apps.payments import account_change_notice as notice
from apps.payments.models import MakerspaceBillingSettings, MakerspacePaymentSettings

LABEL = "payments.MakerspacePaymentSettings"
logger = logging.getLogger(__name__)


def _live(makerspace):
    return (MakerspacePaymentSettings.objects.filter(makerspace=makerspace).first()
            or MakerspacePaymentSettings(makerspace=makerspace))


class _Before(dict):
    """The provider snapshot, carrying the other payment details beside it."""

    details = None


def _details(makerspace):
    """What members read or follow when they pay, by kind; blank entries do not count."""
    policy = (MakerspaceBillingSettings.objects.filter(makerspace=makerspace).first()
              or MakerspaceBillingSettings(makerspace=makerspace))
    texts = {kind: {row.pk: row.payment_instructions for row in every_row(model).filter(makerspace=makerspace)
                    if row.payment_instructions.strip()}
             for kind, model in (("unit_instructions", MemberUnit), ("plan_instructions", MembershipPlan))}
    return {**notice.billing_snapshot(policy), **texts}


def account_before(makerspace):
    """Read before the rows are replaced."""
    before = _Before(notice.snapshot(_live(makerspace), notice.SPACE_FIELDS))
    before.details = _details(makerspace)
    return before


def preview_change(makerspace, archive):
    """The providers whose account or keys the restore would change."""
    if not archive.carries(LABEL):  # an older backup keeps the live row
        return []
    rows = archive.rows(LABEL)
    fields = rows[0]["fields"] if rows else {}
    restored = MakerspacePaymentSettings(
        **{name: fields[name] for name in notice.SPACE_FIELDS if fields.get(name) is not None})
    return notice.changed_providers(notice.snapshot(_live(makerspace), notice.SPACE_FIELDS), restored)


def tell_after_restore(before, makerspace, actor):
    """Called once the restore is committed and its gate is open again; never fails the restore."""
    try:
        notice.space_settings_saved(before, _live(makerspace), actor)
        if getattr(before, "details", None) is not None:
            after = _details(makerspace)
            for kind, value in before.details.items():
                if value != after[kind]:
                    notice.space_account_changed(makerspace.pk, actor, kind)
    except Exception:
        logger.warning("space_restore_payment_notice_failed", extra={"makerspace_id": makerspace.pk})
