"""Calendar sites read 1 January: each takes its day or zone from the right clock."""

EXEMPTIONS = {
    'apps/accounts/mfa_hold.py::refusal#calendar-bypass:1': ('c8be097444678b5cbfb91d25ddc63aaf2485ac7c1105f7c7b77ee4b58d299c0c',
        'An account-level hold with no space: the deployment zone is the only zone there is, and the text names it (format e).'),
    'apps/accounts/security_alert_delivery.py::_dated#calendar-bypass:1': ('a8bbccc2143977328d7a1a85c707ff30003835e2203c8563dcf005adcbf8c860',
        'A late account security notice with no space: dated on the deployment clock with the zone named in the text (format e).'),
    'apps/admin_api/bulk_import_parsers.py::_typed#date-extraction:1': ('4d695b502bb42951f9701b46181e5e95043620cd928d1bfc58411ba8eb33bc80',
        'A spreadsheet cell datetime carries no zone; midnight is written as its day, anything else in full, as the same CSV would hold it.'),
    'apps/maintenance/repairs/views_maintenance.py::MyMaintenanceView.get#date-extraction:1': ('042e67ad7a523df08d9259607ada87057074fb2326a4616f8203b7719d4e016a',
        "local_now(space) is the canonical space clock; schedule due days are compared with the space's own day."),
    'apps/makerspaces/local_time.py::in_zone#zone-construction:1': ('75a4cf8114dde8ebb15934d978a1f8a181243d4dc16790ffff185cca3e79cb98',
        'This is the canonical conversion module itself: it builds the named zone, falls back to UTC for an unknown name and converts an aware instant.'),
    'apps/operations/scheduled_skip_notices.py::_next_month#aware-clock:1': ('860213cb5a19c37b9c8d11d9dc4e5e27af8e2f9f8a1604bc9f19aceeb7e861b0',
        "Monthly counts are kept on the UTC calendar, so the next start is computed in UTC and written on the space's clock by clock_text."),
}

GAPS = {}
DEFECTS = {}
