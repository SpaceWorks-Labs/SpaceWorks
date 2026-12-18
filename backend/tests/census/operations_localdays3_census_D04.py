"""Reviewed operation fingerprints moved by decision 1045 (lane FIX-LOCAL-DAYS-3).

Quote validity (``service_workflow_review.send_quote``) and the booking advance horizon (``services_rules.enforce_booking_rules``) now count
CALENDAR days in the space zone through ``add_local_days``; the proofs are ``round11_r33c_06`` and ``round11_ad_05`` plus the DST regression tests
``tests/machines/test_quote_validity_local_days.py`` and ``tests/bookings/test_booking_advance_local_days.py``. The other rows only moved because the
files' import block changed (``timedelta`` dropped or ``add_local_days`` added), which is part of every operation's fingerprint in the file.
``programme_workflow.create_or_get`` is not listed: it no longer has a time signal and left the inventory (see ``round11_r33c_15``).
"""
OPERATIONS = {
    'apps/machines/service_workflow_review.py::request_changes': 'dd37ed923186f9823c529364a956a9fbd020b1e49f3a3d287a3fdff95d4e406c',
    'apps/machines/service_workflow_review.py::send_quote': '675235aa3dd91fd63eae223aae38100b5be55d7d90f5932cc3f2487e28cd91e5',
    'apps/machines/service_workflow_review.py::approve_quote': '9eb0295a9ce8dfa28f47e411dfa66af347a9de38af99a6bd715908e34b118af7',
    'apps/machines/service_workflow_review.py::_enter_queue': '07c099a3e5632d207e0fa0aab58cc1c6decddb53b9ae6f6301f9a9184db37564',
    'apps/machines/service_workflow_review.py::promote_prepaid': '32273b1edebcf748d894394a3fde928ba6f35ae62838547659ca2b2e7b6cc730',
    'apps/machines/service_workflow_review.py::decline_quote': '0c074777d354c0a9d7b295da42ca2d67f3e434c7081d681e9514d2ef233e2022',
    'apps/bookings/services_rules.py::enforce_booking_rules': '22bbd77a70039f06fa4f1c2ce15201f1bf9dc4f0bf35c064dd53c0356d3ff743',
    'apps/bookings/services_rules.py::update_booking_rules': '42ec0f0440c5709c990c78aac438bac85fe0ffb93f9b837f8a6a93682304eaa6',
}
