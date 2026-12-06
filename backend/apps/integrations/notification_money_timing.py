"""Bounded G04/G05 controls; fixed security and hosting schedules are excluded."""
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

DEFAULTS = {"reimbursement.award_reminder": (-86400,),
            "reimbursement.claim_reminder": (-604800, -86400),
            "event_payout.details_reminder": (86400, 604800)}
QUEUES = frozenset({"reimbursement.queue", "reimbursement.claim_submitted", "reimbursement.claim_appealed",
                    "event_payout.payee_review_required"})


def validate(value):
    if not isinstance(value, dict) or set(value) - (set(DEFAULTS) | QUEUES):
        raise ValidationError(gettext("Choose a supported reimbursement reminder or review queue."))
    for key, fields in value.items():
        allowed = {"offsets"} if key in DEFAULTS else {"digest"}
        if not isinstance(fields, dict) or set(fields) - allowed:
            raise ValidationError(gettext("Only reminder offsets or queue digest policy may be edited."))
        if "digest" in fields and type(fields["digest"]) is not bool:
            raise ValidationError(gettext("Digest policy must be a boolean."))
        if "offsets" in fields:
            offsets = fields["offsets"]
            sign = 1 if key == "event_payout.details_reminder" else -1
            if (not isinstance(offsets, list) or len(offsets) > 4 or any(type(v) is not int or not 3600 <= v * sign <= 2592000 for v in offsets)
                    or len(set(offsets)) != len(offsets)):
                raise ValidationError(gettext("Choose up to four distinct reminder offsets between one hour and thirty days."))
    return value


def options(space, event):
    from .quiet_hours import timing_policy
    policy = timing_policy(space)
    return policy.event_options.get(event, {}) if policy else {}


def offsets(space, event):
    return tuple(options(space, event).get("offsets", DEFAULTS[event]))


def digest(space, user, feature, event, source_kind):
    if event not in QUEUES or source_kind not in {"event.reimbursement.queue", "finance.event_payout.review"}:
        return False
    from apps.makerspaces.platform import feature_enabled
    if not feature_enabled(space, "notifications.digests") or not options(space, event).get("digest", False):
        return False
    from .notification_resolution import selected_policy
    from types import SimpleNamespace
    channels, _ = selected_policy(SimpleNamespace(makerspace=space, recipient=user, feature=feature,
        recipient_id=user.pk, source_kind=source_kind))
    return channels == ["email"]
