"""Reviewed operation fingerprints moved by decision 1042 (lane FIX-RENTAL-DST).

``loan_charges_rental.raise_rental`` and ``build_loans.late_lines`` count billable days by LOCAL wall-clock duration through the one
shared ``build_loans.local_days``; proofs are ``round11_r34d_03`` (raise_rental), ``round11_r12_11`` (late_lines),
``round11_fixrentaldst_01`` (local_days) and ``tests/hardware_requests/test_rental_days_dst.py``.
"""
OPERATIONS = {
    'apps/hardware_requests/loan_charges_rental.py::raise_rental': '772f8cd3053ff2f7a01d7fffa0efe6df954f5e2d5a9e62b6ed2991e063ca5b5f',
    'apps/payments/pricing/build_loans.py::late_lines': '5ec4c66b97dd019bb9dda1287296dc5a342a2d89411a61e4ab7fa715ac4893e8',
    'apps/payments/pricing/build_loans.py::local_days': '811fa40138d175c51da4f1c6de3f3d1e911b336ee0d91067e6d08bf7b296cec8',
}
