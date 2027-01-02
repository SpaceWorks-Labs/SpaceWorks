"""INTEGRATE-4: time operation added by the certificate studio that a derived inert premise covers.

``issue_plan.plan`` only stamps ``timezone.now()`` into the issue-date label (decision 627, ``merge.issue_date_label``
renders it on the space clock); it decides nothing by time itself, so the derived premise covers it.
"""
OPERATIONS = {
    'apps/events/certificates/issue_plan.py::plan': 'c05589fb5c342fd9c4b6b0e1ca0ecdfee3d1e2d30176798691d2de7e68d355a5',
    # Decision 1011 (D04-R27 shard round11_int4_orghours): the bank period is the tenant's local month / year; proved, no longer gap rows.
    'apps/bookings/organization_hours.py::quote_allowance': '2faef3a3991d07cc57949940ab9dd5f132b8bbe4b25a9a2e5beaf84323e6b548',
    'apps/bookings/organization_hours_admin.py::adjust': 'b251741803ef3d204680d237125f8237cdc74f802a6f1264457fa706c1e0581f',
    'apps/bookings/organization_hours_admin.py::state': '9eda205f5ce067c90a70c38a0142d9f1aab715a3dd77a25338c31116b0c99e63',
}
