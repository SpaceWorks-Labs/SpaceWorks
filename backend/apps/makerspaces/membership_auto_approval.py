"""Decision 975 (4): auto-approval conditions -- a typed allow-list of predicates, never free-form rules.

A condition is `{"type": <key>, ...params}`. `PREDICATES` is the whole vocabulary:

    form_complete    the required form is done (no params)
    verified_email   the applicant's email is verified (no params)
    verified_phone   the applicant's phone is verified (no params)
    age_range        `{min?, max?}` whole years; the date of birth is self-declared, so this always routes to staff review
    smart_group      `{smart_group_id}` the applicant is ALREADY a member matching the saved smart group (a rejoin)
    payment_received the admission charge is settled, or nothing is owed
    invite_code      the request came through an invite link or invitation
    unit             `{unit_id}` the unit the applicant chose is that unit or beneath it

`evaluate` never raises for an unmet condition: it returns what passed and what failed, the caller audits both
(`membership.auto_approval_checked`) and an unmet set simply leaves the request in the staff queue.
"""
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.makerspaces.membership_features import membership_feature_on
from apps.payments.constants import PAID_OR_WAIVED_PAYMENT_STATUSES

MAX_CONDITIONS = 12


def _form_complete(row, policy, params):
    return row.form_completed_at is not None


def _verified_email(row, policy, params):
    return bool(row.user and row.user.email_verified_at)


def _verified_phone(row, policy, params):
    return bool(row.user and row.user.phone_verified_at)


def _age_range(row, policy, params):
    """Never passes on its own: the date of birth is the applicant's own claim (a form answer or an uncleared minor
    record), and nothing here verifies it, so a configured age condition always sends the request to staff, who see
    the date in the application (SECURITY-REVIEW-JOIN F-5). The audit entry records that as `self_declared_dob`."""
    return False


def _smart_group(row, policy, params):
    from apps.groupings.models import SmartGroup
    from apps.groupings.smart import evaluate
    from apps.makerspaces.models import MakerspaceMembership
    group = SmartGroup.objects.filter(makerspace=row.makerspace, pk=params["smart_group_id"],
                                      archived_at__isnull=True).first()
    # Only a live membership counts: a revoked or lapsed one must not let a removed member rejoin automatically.
    membership = MakerspaceMembership.objects.filter(makerspace=row.makerspace, user=row.user, status="active").first()
    return bool(group and membership and evaluate(group, membership))


def _payment_received(row, policy, params):
    if row.admission_payment_id is None:
        from apps.makerspaces.membership_admission_payments import owes_nothing
        return owes_nothing(row, policy)
    return row.admission_payment.status in PAID_OR_WAIVED_PAYMENT_STATUSES


def _invite_code(row, policy, params):
    return bool(row.via_invite)


def _unit(row, policy, params):
    from apps.makerspaces.models_member_units import MemberUnit, MembershipRequestUnit
    chosen = MembershipRequestUnit.objects.filter(request=row).select_related("unit").first()
    target = MemberUnit.objects.filter(makerspace=row.makerspace, pk=params["unit_id"]).first()
    return bool(chosen and target and target.path and chosen.unit.path.startswith(target.path))


PREDICATES = {
    "form_complete": (_form_complete, {}),
    "verified_email": (_verified_email, {}),
    "verified_phone": (_verified_phone, {}),
    "age_range": (_age_range, {"min": int, "max": int}),
    "smart_group": (_smart_group, {"smart_group_id": int}),
    "payment_received": (_payment_received, {}),
    "invite_code": (_invite_code, {}),
    "unit": (_unit, {"unit_id": int}),
}
_REQUIRED = {"smart_group": ("smart_group_id",), "unit": ("unit_id",)}


def clean_conditions(makerspace, raw):
    """The validated list to store (a 400 naming the bad entry), only keys from `PREDICATES`."""
    if raw in (None, ""):
        return []
    if not isinstance(raw, list) or len(raw) > MAX_CONDITIONS:
        raise ValidationError({"auto_approval_conditions": gettext("Send a list of at most %(n)s conditions.") % {
            "n": MAX_CONDITIONS}})
    cleaned, seen = [], set()
    for index, item in enumerate(raw):
        kind = item.get("type") if isinstance(item, dict) else None
        if not isinstance(kind, str) or kind not in PREDICATES:
            raise ValidationError({"auto_approval_conditions": gettext("Condition %(n)s is not a known condition.") % {
                "n": index + 1}})
        if kind in seen:
            raise ValidationError({"auto_approval_conditions": gettext("Each condition can be used once.")})
        seen.add(kind)
        params = {}
        for name, caster in PREDICATES[kind][1].items():
            value = item.get(name)
            if value is None or value == "":
                if name in _REQUIRED.get(kind, ()):
                    raise ValidationError({"auto_approval_conditions": gettext("Condition %(n)s needs %(name)s.") % {
                        "n": index + 1, "name": name}})
                continue
            try:
                params[name] = caster(value)
                if isinstance(value, bool) or (isinstance(value, float) and value != params[name]) or params[name] < 0:
                    raise ValueError
            except (TypeError, ValueError, OverflowError):
                raise ValidationError({"auto_approval_conditions": gettext("Condition %(n)s has an invalid %(name)s.") % {
                    "n": index + 1, "name": name}}) from None
        if kind == "age_range" and not params:
            raise ValidationError({"auto_approval_conditions": gettext("An age condition needs a minimum or a maximum.")})
        if kind == "age_range" and "min" in params and "max" in params and params["min"] > params["max"]:
            raise ValidationError({"auto_approval_conditions": gettext("The minimum age is above the maximum.")})
        _check_target(makerspace, kind, params, index)
        cleaned.append({"type": kind, **params})
    return cleaned


def _check_target(makerspace, kind, params, index):
    """A smart group or unit must belong to THIS space (a tenant can never point a rule at another's data)."""
    if kind == "smart_group":
        from apps.groupings.models import SmartGroup
        found = SmartGroup.objects.filter(makerspace=makerspace, pk=params["smart_group_id"],
                                          archived_at__isnull=True).exists()
    elif kind == "unit":
        from apps.makerspaces.models_member_units import MemberUnit
        found = MemberUnit.objects.filter(makerspace=makerspace, pk=params["unit_id"], archived_at__isnull=True).exists()
    else:
        return
    if not found:
        raise ValidationError({"auto_approval_conditions": gettext("Condition %(n)s points at something that is not in this makerspace.") % {
            "n": index + 1}})


def enabled(makerspace, policy):
    return bool(policy.auto_approve) and membership_feature_on(makerspace, "auto_approval")


def evaluate(row, policy, conditions=None):
    """`(ok, passed, failed)` as lists of condition keys. An empty list passes (approve on submit)."""
    conditions = policy.auto_approval_conditions if conditions is None else conditions
    passed, failed = [], []
    for item in conditions or []:
        kind = item.get("type") if isinstance(item, dict) else None
        entry = PREDICATES.get(kind) if isinstance(kind, str) else None
        if entry is None:
            failed.append(kind if isinstance(kind, str) else "invalid")
            continue
        try:
            ok = bool(entry[0](row, policy, item))
        except Exception:  # noqa: BLE001 -- an unevaluable predicate fails closed, to the staff queue
            ok = False
        (passed if ok else failed).append(item["type"])
    return not failed, passed, failed
