"""persona-fx-public: database-free checks (F3 ticket shape, F5 payment-due mail line, F7 field, F9 day-pass shape)."""

from apps.events.credentials.serializers_ticket import ProgrammeTicketSerializer
from apps.events.notices_r2_l2 import with_payment_due
from apps.makerspaces.models import Makerspace
from apps.makerspaces.serializers_guest_passes import MemberDayPassSerializer, PublicDayPassSerializer

RENDERED = {"subject": "You are registered", "text": "Your place is booked.", "html": "<p>Your place is booked.</p>"}


def test_confirmation_mail_says_payment_is_due_when_a_fee_is_owed():
    out = with_payment_due(RENDERED, "registration_created", object(), due=True)
    assert "Payment is still due." in out["text"] and "Payment is still due." in out["html"]
    assert RENDERED["text"] == "Your place is booked."  # the input is not mutated


def test_confirmation_mail_is_unchanged_without_a_fee_or_for_other_notices():
    assert with_payment_due(RENDERED, "registration_created", object(), due=False) is RENDERED
    assert with_payment_due(RENDERED, "registration_cancelled", object(), due=True) is RENDERED


def test_ticket_carries_the_cancel_rule():
    fields = ProgrammeTicketSerializer().fields
    assert {"can_cancel", "cancellation_cutoff_at"} <= set(fields)


def test_makerspace_has_optional_bounded_accessibility_notes():
    field = Makerspace._meta.get_field("accessibility_notes")
    assert field.blank and field.default == "" and field.max_length == 1000


def test_member_day_pass_list_shows_entitlements_but_public_list_does_not():
    assert "entitlements" in MemberDayPassSerializer().fields
    assert "entitlements" not in PublicDayPassSerializer().fields
