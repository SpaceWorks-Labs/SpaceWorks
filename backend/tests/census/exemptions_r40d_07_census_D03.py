"""Reviewed D03 reasons for the two writes fixed on 31 December: each names what stops two callers."""

EXEMPTIONS = {
    'apps/card_designs/wallet/devices.py::register_device::get_or_create#1': (
        '802510c9d0d982f3e429b1a8ca7b335c117cd8c6eeaa6087905deade3070c6b0',
        'The pass row is FOR NO KEY UPDATE before the device count, so two new devices queue; the unique (pass, device) key backs the same device.',
    ),
    'apps/operations/report_delivery_mail.py::settle::save#1': (
        '01e1a5966da6dca9b3689568258a799a92e040814e1de6d9f33d6b57c577f4b2',
        'settle locks the delivery row before reading the mail logs, and every answer path locks the same row, so a later answer is applied after this write.',
    ),
}
