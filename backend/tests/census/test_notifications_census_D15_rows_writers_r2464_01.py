"""Reviewed rows of the money a provider reports that cannot be booked (decision 2464); AST hashes."""
SITES = (
    ('apps/payments/unbooked_money.py::_tell_staff', ('ca5050f931ce8690f55d1b3486b3b1571887fff4702bec9d4f8313827dfb4c9c', ('apps.notifications.emit.emit_notification',))),
)
CALLERS = (
    ('apps/payments/unbooked_money.py::_tell_operator.send', '228e4ce387a60c09fd191295ae8207dd8382cb7c2953ad5b2044f6adfcc214b9'),
    ('apps/payments/unbooked_money.py::report_unbooked', 'a1a66ad8caf563682c1ab6cc7534ac6e562600be874aed3146de16e2e5db74bf'),
    ('apps/backup/last_complete_notice.py::_mail', 'ff48875df52324222e044f367b6a091b87cd52048637f882781abfdb21082b7e'),
)
WRITERS = (
    ('apps/payments/unbooked_money.py::report_moved', '4bbea6123ed315fcc26a55edd1f8152bd50b8bad7bff62cbf68b524230982703'),
    ('apps/payments/unbooked_money.py::report_unbooked', 'a1a66ad8caf563682c1ab6cc7534ac6e562600be874aed3146de16e2e5db74bf'),
)
