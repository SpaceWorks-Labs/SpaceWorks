"""Reviewed operation fingerprints moved by decision 1045 (lane FIX-LOCAL-DAYS-3).

Quote validity (``service_workflow_review.send_quote``) and the booking advance horizon (``services_rules.enforce_booking_rules``) now count
CALENDAR days in the space zone through ``add_local_days``; the proofs are ``round11_r33c_06`` and ``round11_ad_05`` plus the DST regression tests
``tests/machines/test_quote_validity_local_days.py`` and ``tests/bookings/test_booking_advance_local_days.py``. The other rows only moved because the
files' import block changed (``timedelta`` dropped or ``add_local_days`` added), which is part of every operation's fingerprint in the file.
``programme_workflow.create_or_get`` is not listed: it no longer has a time signal and left the inventory (see ``round11_r33c_15``).
"""
OPERATIONS = {
    'apps/machines/service_workflow_review.py::request_changes': 'dceb59eb97d7430d5c073b0dc9e32e7682117abd5dd3a6ea90aaaefd7d8b4b6f',
    'apps/machines/service_workflow_review.py::send_quote': 'd7a8e2532a46121edbce700171f3724bd9d036a9e5eb58d4fc5ace8ea5636409',
    'apps/machines/service_workflow_review.py::approve_quote': '45eba0a1d4f12041d5211570853ecec5434ffa17a07b4be02d7d398a4017b97a',
    'apps/machines/service_workflow_review.py::_enter_queue': 'b691b777cfea44498e6d7f2ca151814d22e9c1033e121f78fda630293a2408fd',
    'apps/machines/service_workflow_review.py::promote_prepaid': '54b626ab82a92db8d8ce632d047e2d25737d8c283b7fdf40cc20ed8714c70bf9',
    'apps/machines/service_workflow_review.py::decline_quote': '399f92c0d28daf5a8e0757150d1e25f53ca12e86ce89110c96d934aaee2dce37',
    'apps/bookings/services_rules.py::enforce_booking_rules': '22bbd77a70039f06fa4f1c2ce15201f1bf9dc4f0bf35c064dd53c0356d3ff743',
    'apps/bookings/services_rules.py::update_booking_rules': '42ec0f0440c5709c990c78aac438bac85fe0ffb93f9b837f8a6a93682304eaa6',
}
