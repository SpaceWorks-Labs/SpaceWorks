"""Reviewed operation fingerprints moved by decision 1042 (lane FIX-RENTAL-DST).

``loan_charges_rental.raise_rental`` and ``build_loans.late_lines`` count billable days by LOCAL wall-clock duration through the one
shared ``build_loans.local_days``; proofs are ``round11_r34d_03`` (raise_rental), ``round11_r12_11`` (late_lines),
``round11_fixrentaldst_01`` (local_days) and ``tests/hardware_requests/test_rental_days_dst.py``.
"""
OPERATIONS = {
    'apps/hardware_requests/loan_charges_rental.py::raise_rental': '772f8cd3053ff2f7a01d7fffa0efe6df954f5e2d5a9e62b6ed2991e063ca5b5f',
    'apps/payments/pricing/build_loans.py::late_lines': '32358a3b22b3c62c54dce1690f6083f3a2201b7e996525393793b4a9f06e9ea8',
    'apps/payments/pricing/build_loans.py::local_days': '79ec8ff61ea2f3a2038d1829d6f0327e1aa9ba69c33080ec2541e092f9c4450c',
}
