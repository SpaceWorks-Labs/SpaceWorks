"""Reviewed operation fingerprints moved by decision 1045 (lane FIX-LOCAL-DAYS-3).

Quote validity (``service_workflow_review.send_quote``) and the booking advance horizon (``services_rules.enforce_booking_rules``) now count
CALENDAR days in the space zone through ``add_local_days``; the proofs are ``round11_r33c_06`` and ``round11_ad_05`` plus the DST regression tests
``tests/machines/test_quote_validity_local_days.py`` and ``tests/bookings/test_booking_advance_local_days.py``. The other rows only moved because the
files' import block changed (``timedelta`` dropped or ``add_local_days`` added), which is part of every operation's fingerprint in the file.
``programme_workflow.create_or_get`` is not listed: it no longer has a time signal and left the inventory (see ``round11_r33c_15``).
"""
OPERATIONS = {
    'apps/machines/service_workflow_review.py::request_changes': '64d4f83d881d3daaed1d1a0fec04fc77dfca84039cee935b9613221db86f7913',
    'apps/machines/service_workflow_review.py::send_quote': '66d30b466194256f71d75a535a8f3926a00345d7c0bcb4d8a21db0dc98fbd919',
    'apps/machines/service_workflow_review.py::approve_quote': '15de5522ab2ea1361f6d749102dccdd42578950d7e33bc7ceb31a3e62370ba03',
    'apps/machines/service_workflow_review.py::_enter_queue': '2687eedf2484c9e6fd251bc9336154722386abad213680e5bc8fda10d9b13c8c',
    'apps/machines/service_workflow_review.py::promote_prepaid': '6267c928d6391ac14083ddbac5f11a2cc708108c5d12bb74d312526a76e5ad61',
    'apps/machines/service_workflow_review.py::decline_quote': '1a6743ad2f69caa1a8a216dd4e1f11e9beacbb174e3e7a6818c30d1a4b28fba0',
    'apps/bookings/services_rules.py::enforce_booking_rules': '92256fb030493f9a70623987fc1f45b1fd1cdf1bfd09d8665298069d02dc76a7',
    'apps/bookings/services_rules.py::update_booking_rules': '99a9f63c301d4accd8874f8308962e73ca2807128b475377205b11477cb6d6cb',
}
