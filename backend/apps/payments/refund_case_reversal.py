"""What a refund case still owes when one decision behind it is taken back."""

from decimal import Decimal

from apps.payments.refund_case_money import shares_of

ZERO = Decimal("0")


def take_off(case, reason_code):
    """Take what `reason_code` added off the case, and say how much is left. Zero: nothing else is in it.

    A price drop or a refund that failed is other money and stays owed. The caller saves the case."""
    shares = shares_of(case)
    rest = [share for share in shares if share.get("reason_code") != reason_code]

    def total(rows):
        return sum((Decimal(str(row.get("share") or 0)) for row in rows), ZERO)

    unshared = max(case.due_amount - total(shares), ZERO)  # what the case was opened with, before anything joined
    snapshot = dict(case.policy_snapshot or {})
    if case.reason_code == reason_code:
        unshared, snapshot = ZERO, {}
    left = min(case.due_amount, total(rest) + unshared)
    if left > 0:
        if case.reason_code == reason_code:
            case.reason_code = rest[-1].get("reason_code") or case.reason_code
        case.due_amount, case.policy_snapshot = left, {**snapshot, "shares": rest}
    return left
