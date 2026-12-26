"""Exact source-discovered ledger seams and their owning tracking boundary.

This manifest describes architecture, not execution of each caller's entire workflow.
"""
SEAMS = {
    "bookings/service_payments.py:_get_or_create": ("bookings", "bookings/service_payments.py:create_for_confirmed_booking"),
    "bookings/service_payments.py:raise_moved_charge": ("bookings", "bookings/booking_move_hours.py:retake_hours_for_move"),
    "events/orders_checkout.py:_payment": ("events", "events/orders_checkout.py:_payment"),
    "events/programme_charges.py:raise_charge": ("events", "events/programme_charges.py:raise_charge"),
    "events/service_payments.py:_get_or_create": ("events", "events/service_payments.py:create_for_registered_registration"),
    "events/venue_fees.py:charge": ("events", "events/venue_fees.py:charge"),
    "hardware_requests/loan_charges_common.py:_get_or_create": ("loans", "hardware_requests/loan_charges_common.py:loans_enabled"),
    "machines/job_charges.py:_raise_frozen": ("machines", "machines/job_charges.py:_raise_frozen"),
    "machines/service_payments.py:_raise": ("machines", "machines/service_payments.py:_raise"),
    "machines/sessions_billing.py:raise_charge": ("machines", "machines/sessions_billing.py:billing_active"),
    "makerspaces/guest_pass_day.py:sell_day_pass": ("membership", "makerspaces/guest_pass_day.py:require_on_sale"),
    "makerspaces/membership_admission_payments.py:charge_admission": ("membership", "makerspaces/membership_admission_payments.py:charge_admission"),
    "makerspaces/membership_payments.py:_get_or_create": ("membership", "makerspaces/membership_payments.py:create_for_active_membership"),
    "makerspaces/membership_renewal_charges.py:raise_renewal": ("membership", "makerspaces/membership_renewal_charges.py:raise_renewal"),
    "makerspaces/membership_term_charges.py:raise_term_start": ("membership", "makerspaces/membership_term_charges.py:raise_term_start"),
    "payments/donations/services.py:create_gift": ("donations", "payments/donations/gates.py:require_tracking"),
    "payments/donations/sponsors.py:raise_charge": ("donations", "payments/donations/gates.py:require_tracking"),
    "shop/orders_core.py:raise_charge": ("shop", "shop/pricing.py:priced_basket"),
    "shop/orders_core.py:raise_charge.create": ("shop", "shop/pricing.py:priced_basket"),
}

# Expected subject adapters are joined to the live enum/domain registry in the test.
SUBJECT_SEAMS = {
    "machine_service_request": "machines/service_payments.py:_raise",
    "booking": "bookings/service_payments.py:_get_or_create",
    "event_registration": "events/service_payments.py:_get_or_create",
    "makerspace_membership": "makerspaces/membership_payments.py:_get_or_create",
    "membership_term": "makerspaces/membership_renewal_charges.py:raise_renewal",
    "membership_term_start": "makerspaces/membership_term_charges.py:raise_term_start",
    "membership_request": "makerspaces/membership_admission_payments.py:charge_admission",
    "guest_pass": "makerspaces/guest_pass_day.py:sell_day_pass",
    "loan_deposit": "hardware_requests/loan_charges_common.py:_get_or_create",
    "loan_late_fee": "hardware_requests/loan_charges_common.py:_get_or_create",
    "loan_rental": "hardware_requests/loan_charges_common.py:_get_or_create",
    "loan_damage": "hardware_requests/loan_charges_common.py:_get_or_create",
    "loan_lost": "hardware_requests/loan_charges_common.py:_get_or_create",
    "machine_session": "machines/sessions_billing.py:raise_charge",
    "event_order": "events/orders_checkout.py:_payment",
    "event_venue_fee": "events/venue_fees.py:charge",
    "donation": "payments/donations/services.py:create_gift",
    "sponsorship": "payments/donations/sponsors.py:raise_charge",
    "submission_fee": "events/programme_charges.py:raise_charge",
    "team_registration": "events/programme_charges.py:raise_charge",
    "event_deposit": "events/programme_charges.py:raise_charge",
    "shop_order": "shop/orders_core.py:raise_charge",
}

# These helpers are deliberately below a gate; their reason cannot admit a new seam.
SEAM_EXEMPTIONS = {
    "bookings/service_payments.py:raise_moved_charge": "Reached only through booking_move_money.apply, which retake_hours_for_move calls after its tracking gate.",
    "hardware_requests/loan_charges_common.py:_get_or_create": "Loan-specific callers own loans_enabled before handing in a priced quote; common helper only persists it.",
    "makerspaces/guest_pass_day.py:sell_day_pass": "The sale itself calls require_on_sale, which holds the tracking gate, in the transaction that records the charge.",
    "payments/donations/services.py:create_gift": "require_fundraising_locked(money=True) invokes the require_tracking gate.",
    "payments/donations/sponsors.py:raise_charge": "require_fundraising_locked(money=True) invokes the require_tracking gate.",
    "shop/orders_core.py:raise_charge": "Only priced_basket admits shop orders; this core consumes the already validated basket.",
    "shop/orders_core.py:raise_charge.create": "Nested adapter adds frozen line tax to its parent's one ledger call; it is not a second charge.",
}
