"""A generic double-entry journal over one space's money movements, as CSV (lane COMP-5).

Every row `finance_rows.money_rows` yields -- member charges collected (online capture or
offline `ManualSettlement`), refunds that went back, finance-ledger receipts and expenses
and event payouts -- becomes TWO journal lines that always balance. Superseded settlements
and refunds and void ledger entries are already excluded upstream, so each movement is
exported once.

Account codes come from the space's own `MakerspaceBillingSettings.account_codes`, the same
mapping the receipts-based journal report uses; a key the space has not set falls back to
the constants below, so a fresh space exports something usable rather than failing.
The export is a READ of the ledger: it never writes money rows.
"""

from dataclasses import dataclass
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from apps.makerspaces.local_time import local_day_bounds, to_local
from apps.payments.finance_rows import money_rows
from apps.payments.models_billing import default_account_codes
from apps.payments.money import minor_unit_exponent

FIELDS = ("date", "account", "debit", "credit", "memo", "reference", "currency")
MAX_DAYS = 366
#: Fallback codes for keys a space has not mapped (the release-1 keys come from `default_account_codes`).
FALLBACK_CODES = {"other_income": "4900", "expense": "5000", "payout": "5100"}
LABELS = {"income": "Income", "refunds": "Refund", "other_income": "Other income", "expenses": "Expense",
          "payouts": "Payout"}


@dataclass(frozen=True)
class JournalLine:
    date: str
    account: str
    debit: Decimal
    credit: Decimal
    memo: str
    reference: str
    currency: str

    def as_row(self):
        return (self.date, self.account, str(self.debit), str(self.credit), self.memo, self.reference,
                self.currency.upper())


def codes_for(space):
    from apps.payments.models_billing import MakerspaceBillingSettings

    row = MakerspaceBillingSettings.objects.filter(makerspace=space).only("account_codes").first()
    return {**default_account_codes(), **(row.account_codes if row else {})}


def _code(codes, key, fallback):
    return codes.get(key) or fallback


def _cash_account(codes, row):
    if row.account == "cash":
        return codes["cash"]
    if row.provider:
        return codes["online"]
    return _code(codes, "bank", codes["cash"])


def _counter_account(codes, row):
    """The income / expense side of the entry, by the row's category."""
    if row.column == "income" or row.column == "refunds":
        if row.category in codes:
            return codes[row.category]
        return codes["deposit"] if row.category == "loan_deposit" else codes["income"]
    if row.column == "other_income":
        return _code(codes, row.category, _code(codes, "other_income", FALLBACK_CODES["other_income"]))
    if row.column == "payouts":
        return _code(codes, "payout", FALLBACK_CODES["payout"])
    return _code(codes, row.category, _code(codes, "expense", FALLBACK_CODES["expense"]))


def date_window(space, first, last):
    """UTC [start, end) covering the inclusive local dates `first`..`last`."""
    return local_day_bounds(space, first)[0], local_day_bounds(space, last + timedelta(days=1))[0]


def build_journal(space, first, last, currency=None):
    """Journal lines for `first`..`last` (inclusive local dates), oldest first."""
    codes = codes_for(space)
    window = date_window(space, first, last)
    wanted = (currency or "").lower()
    prepared = []
    for row in money_rows(space, window):
        if wanted and row.currency.lower() != wanted:
            continue
        prepared.append(row)
    prepared.sort(key=lambda row: (row.at, row.row_id))
    lines = []
    for row in prepared:
        # The ledger's own rule (receipts, reports): half-up at the currency's exponent, never banker's rounding.
        amount = Decimal(row.amount).quantize(Decimal(1).scaleb(-minor_unit_exponent(row.currency)),
                                              rounding=ROUND_HALF_UP)
        zero = Decimal(0).quantize(amount)
        cash, counter = _cash_account(codes, row), _counter_account(codes, row)
        money_in = row.column in ("income", "other_income")
        debit, credit = (cash, counter) if money_in else (counter, cash)
        memo = f"{LABELS[row.column]}: {row.category or row.domain}"
        base = dict(date=to_local(space, row.at).date().isoformat(), memo=memo, reference=row.row_id,
                    currency=row.currency.lower())
        lines.append(JournalLine(account=debit, debit=amount, credit=zero, **base))
        lines.append(JournalLine(account=credit, debit=zero, credit=amount, **base))
    return lines


def totals(lines):
    """{currency: {debit, credit}} -- equal by construction; the screen shows both."""
    out = {}
    for line in lines:
        bucket = out.setdefault(line.currency.upper(), {"debit": Decimal(0), "credit": Decimal(0)})
        bucket["debit"] += line.debit
        bucket["credit"] += line.credit
    return {code: {key: str(value) for key, value in bucket.items()} for code, bucket in out.items()}
