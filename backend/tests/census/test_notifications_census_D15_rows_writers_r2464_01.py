"""Reviewed rows of the money a provider reports that cannot be booked (decision 2464); AST hashes."""
SITES = (
    ('apps/payments/unbooked_money.py::_tell_staff', ('ca5050f931ce8690f55d1b3486b3b1571887fff4702bec9d4f8313827dfb4c9c', ('apps.notifications.emit.emit_notification',))),
)
CALLERS = (
    ('apps/payments/unbooked_money.py::_tell_operator.send', '4753b3ae974af0d0b2000c3e7008b951b4367ee57ab16d92c5fde0913ddf9326'),
    ('apps/payments/unbooked_money.py::tell', 'ea4916d6bdb3a9aeab99f263084b80c5e2b947ff3e7419677f57fd2fdfed7cee'),
    ('apps/backup/last_complete_notice.py::_mail', 'ff48875df52324222e044f367b6a091b87cd52048637f882781abfdb21082b7e'),
)
WRITERS = (
    ('apps/payments/unbooked_money.py::report_moved', '3cc965e61ea1be25b2958a9007460be7f571b636eba5231684ab44e157155124'),
    ('apps/payments/unbooked_money.py::tell', 'ea4916d6bdb3a9aeab99f263084b80c5e2b947ff3e7419677f57fd2fdfed7cee'),
)
