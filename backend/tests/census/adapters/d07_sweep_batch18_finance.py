"""Finance report witnesses and committed, encrypted event payout subjects."""
from contextlib import contextmanager
from datetime import date
from decimal import Decimal
from io import BytesIO
from unittest.mock import Mock, patch

from tests.census.adapters.d02_workflow_worlds import envelope
from tests.census.adapters.d07_sweep_batch06_events import new_event


ACCOUNTING = ("finance-accounting-export", "GET")
EVENT = ("finance-event", "GET")
BALANCE = ("finance-opening-balances", "GET")
ATTACHMENT = ("finance-event-attachment-download", "GET")
ACKNOWLEDGE = ("finance-event-payout-acknowledge-eligibility", "POST")
CANCEL = ("finance-event-payout-cancel", "POST")
DASHBOARD = ("finance-event-payout-dashboard", "GET")
HOLD = ("finance-event-payout-hold", "POST")
REPORTS = {ACCOUNTING, EVENT, BALANCE}
COMMITTED = {ATTACHMENT, ACKNOWLEDGE, CANCEL, DASHBOARD, HOLD}
CASES = REPORTS | COMMITTED
AMOUNT = Decimal("12.50")
BUCKET = "d07-private-finance"


@contextmanager
def attachment_io():
    # 1290 sweep: serve the retained file's exact range while the real stream rechecks live finance authority; backend/apps/payments/event_payouts/attachment_storage.py:91-102 and downloads.py:57-65
    from apps.payments.event_payouts import attachment_storage

    objects = {}
    sdk = Mock()

    def get(*, Bucket, Key, Range, VersionId):
        assert (Bucket, VersionId) == (BUCKET, "d07-retained")
        payload = objects[Key]
        assert Range == f"bytes=0-{len(payload) - 1}"
        return {"Body": BytesIO(payload)}

    sdk.get_object.side_effect = get
    with patch.object(attachment_storage, "client", return_value=sdk):
        yield objects


def attachment(world, objects):
    # 1290 sweep: retain the receipt and its permanent bucket locator in the committed encryption fixture; backend/apps/payments/event_payouts/downloads.py:23-39 and attachment_storage.py:26-28
    from apps.payments.event_payouts.cleanup_models import FinanceObjectCleanup
    from tests.census.adapters import d02b_chain as chain
    from tests.event_reimbursements.test_http_receipt_journey import pdf_receipt

    content = pdf_receipt()
    claim = chain.chain(world)["claim"]
    # a verified row's version facts are immutable (finance_attachment_facts_guard), so the version is set at creation
    row = chain.receipt(world, claim, payload=content, final_version_id="d07-retained")
    with chain.boundary(world):
        FinanceObjectCleanup.objects.create(source_makerspace_id=world.space.pk, asset_id=row.pk, bucket=BUCKET,
                                             staging_key=row.staging_key, object_key=row.object_key)
    objects[row.object_key] = content
    return {"asset_id": row.pk}, None, None, row


def committed_control(case, world, objects):
    # 1290 sweep: use real attendance, approved claim, current obligation and pool versions under encryption; backend/apps/payments/event_payouts/eligibility_workflow.py:49-110 and obligation_workflow.py:42-108
    from tests.census.adapters import d02b_chain as chain, d02b_values as values

    if case == ATTACHMENT:
        return attachment(world, objects)
    row = chain.decided(world)
    if case == DASHBOARD:
        return {}, None, None, row
    facts = {ACKNOWLEDGE: values.payout_acknowledge, HOLD: values.payout_hold, CANCEL: values.payout_cancel}[case](world)
    return {"obligation_id": row.pk}, envelope(**facts), None, row


def report_control(case, world):
    # 1290 sweep: seed real opening balances and one ledger receipt for populated, date-scoped reports; backend/apps/payments/ledger_entries.py:25-43 and views_accounting_export.py:84-98
    from apps.payments import ledger_api, ledger_entries

    # 1290 sweep: narrow the journal to a historical fixture day and the balances to that financial year; backend/apps/payments/views_accounting_export.py:77-90 and views_ledger.py:181-191
    on = date(2018, 6, 15)
    if case == BALANCE:
        row = ledger_entries.set_opening_balance(actor=world.actor, makerspace=world.space,
            fy_start_date=on, currency="inr", cash_amount=AMOUNT, bank_amount=Decimal("22.50"))
        return {}, None, {"fy": on.isoformat()}, row
    event = new_event(world)
    row = ledger_api.record_receipt(world.space, "events", None, AMOUNT, "inr", "cash", "D07 receipt", None,
                                    "manual", "", world.actor, entry_date=on, event=event)
    if case == EVENT:
        return {"event_id": event.pk}, None, None, row
    return {}, None, {"date_from": on.isoformat(), "date_to": on.isoformat(), "currency": "INR"}, row


def assert_control(case, response, witness):
    # 1290 sweep: require the recorded monetary amount, balanced journal, attached PDF or addressed revision; backend/apps/payments/reports_finance_ledger.py:105-130, views_accounting_export.py:84-98 and event_payouts/transactions.py:60-68
    data = getattr(response, "data", None)
    if case == ACCOUNTING:
        lines = [line for line in data["preview"] if line["reference"] == f"ledger:{witness.pk}"]
        assert [(Decimal(line["debit"]), Decimal(line["credit"]), line["currency"]) for line in lines] == [
            (AMOUNT, Decimal(0), "INR"), (Decimal(0), AMOUNT, "INR")]
    elif case == EVENT:
        row, = data
        assert (row["event_id"], row["currency"], Decimal(row["other_income"])) == (
            witness.event_id, witness.currency, AMOUNT)
    elif case == BALANCE:
        row, = data
        assert (row["fy_start"], row["currency"], Decimal(row["cash_amount"]), Decimal(row["bank_amount"])) == (
            witness.fy_start.isoformat(), witness.currency, witness.cash_amount, witness.bank_amount)
    elif case == ATTACHMENT:
        assert response.streaming and response["Content-Type"] == "application/pdf"
        assert (response["Content-Length"], response["Cache-Control"]) == (str(witness.actual_bytes), "private, no-store")
    elif case == DASHBOARD:
        row, = data["currencies"]
        assert (row["currency"], row["approved_minor"], row["paid_minor"], row["approved_unpaid_minor"]) == (
            witness.currency, witness.approved_minor, 0, witness.approved_minor)
    else:
        assert (data["id"], data["version"], data["state"]) == (
            str(witness.pk), witness.version + 1, "cancelled" if case == CANCEL else "open")
        if case == ACKNOWLEDGE:
            assert data["eligibility_revision"] == witness.eligibility_revision + 1
        elif case == CANCEL:
            assert data["sequence"] == witness.current_revision.sequence + 1 and data["cancellation_revision_id"] > 0
        else:
            from uuid import UUID

            assert UUID(data["hold_id"]).version == 4
