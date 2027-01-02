"""Decision 2198: a refund the provider later reports as failed is amended, never edited.

The refund guard admitted amendments for manual receipts only. It now also admits one
shape for provider refunds: a FAILED row amending a SUCCEEDED one of the same money.
"""
from importlib import import_module

from django.db import migrations, models

PREVIOUS = import_module("apps.payments.migrations.0020_billing_due_refund_amendments").GUARD_SQL.split(
    "CREATE FUNCTION payments_due_date_guard")[0]
MANUAL_ONLY = "IF NEW.amends_id IS NOT NULL THEN RAISE EXCEPTION 'only manual receipts can amend'; END IF;"
LATE_FAILURE = """IF NEW.amends_id IS NOT NULL THEN
      SELECT * INTO previous FROM payments_refund WHERE id = NEW.amends_id;
      IF NOT FOUND OR NEW.status <> 'failed' OR previous.status <> 'succeeded' OR
         previous.provider <> NEW.provider OR previous.payment_id <> NEW.payment_id OR
         previous.amount <> NEW.amount OR previous.currency <> NEW.currency THEN
        RAISE EXCEPTION 'only a provider failure can amend a succeeded provider refund';
      END IF;
    END IF;"""
assert MANUAL_ONLY in PREVIOUS
# The reverse puts back the direct predecessor, 0053. The forward text stays as servers applied it.
BEFORE = import_module("apps.payments.migrations.0053_capture_refund_balances").GUARD


class Migration(migrations.Migration):
    dependencies = [("payments", "0062_submission_fee_generation")]

    operations = [
        migrations.RunSQL(PREVIOUS.replace(MANUAL_ONLY, LATE_FAILURE), BEFORE),
        migrations.AlterField(
            model_name="refundcase",
            name="reason_code",
            field=models.CharField(
                choices=[
                    ("event_cancelled", "Event cancelled by the space"),
                    ("registration_cancelled", "Registration cancelled"),
                    ("booking_cancelled", "Booking cancelled"),
                    ("staff_cancelled", "Cancelled by staff"),
                    ("membership_cancelled", "Membership term cancelled"),
                    ("member_request", "Member request"),
                    ("capture_flagged", "Unexpected online capture"),
                    ("fee_waived", "Loan fee waived by staff"),
                    ("order_unfulfilled", "Order could not be seated"),
                    ("ticket_type_changed", "Changed to a cheaper ticket"),
                    ("pass_occurrence_cancelled", "Pass occurrence cancelled"),
                    ("donation_returned", "Gift returned to the giver"),
                    ("submission_disqualified", "Project disqualified"),
                    ("team_rejected", "Team rejected"),
                    ("price_drop", "Price lowered after payment"),
                    ("job_cancelled", "Prepaid job cancelled before it started"),
                    ("quote_difference", "Actual cost below the prepaid quote"),
                    ("shop_return", "Shop items returned"),
                    ("shop_uncollected", "Shop order not collected"),
                    ("shop_unfulfilled", "Shop order could not be filled"),
                    ("submission_withdrawn", "Project withdrawn"),
                    ("not_shortlisted", "Team not shortlisted"),
                    ("deposit_returned", "Deposit returned after the event"),
                    ("loan_not_collected", "Loan closed before pickup"),
                    ("provider_refund_failed", "Refund failed at the provider"),
                ],
                max_length=32,
            ),
        ),
    ]
