"""A space restore can put an old payment account back (backend-B09-r10 F2, decision 2369).

The preview names the providers it would change, and the payment managers are told afterwards as for any
other change. A paused space is not told: nothing is sent from it meanwhile.
"""

import logging

from apps.payments import account_change_notice as notice
from apps.payments.models import MakerspacePaymentSettings

LABEL = "payments.MakerspacePaymentSettings"
logger = logging.getLogger(__name__)


def _live(makerspace):
    return (MakerspacePaymentSettings.objects.filter(makerspace=makerspace).first()
            or MakerspacePaymentSettings(makerspace=makerspace))


def account_before(makerspace):
    """Read before the rows are replaced."""
    return notice.snapshot(_live(makerspace), notice.SPACE_FIELDS)


def preview_change(makerspace, archive):
    """The providers whose account or keys the restore would change."""
    if not archive.carries(LABEL):  # an older backup keeps the live row
        return []
    rows = archive.rows(LABEL)
    fields = rows[0]["fields"] if rows else {}
    restored = MakerspacePaymentSettings(
        **{name: fields[name] for name in notice.SPACE_FIELDS if fields.get(name) is not None})
    return notice.changed_providers(account_before(makerspace), restored)


def tell_after_restore(before, makerspace, actor):
    """Called once the restore is committed and its gate is open again; never fails the restore."""
    try:
        notice.space_settings_saved(before, _live(makerspace), actor)
    except Exception:
        logger.warning("space_restore_payment_notice_failed", extra={"makerspace_id": makerspace.pk})
