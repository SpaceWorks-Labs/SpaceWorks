"""INTEGRATE-4: time operation added by the certificate studio that a derived inert premise covers.

``issue_plan.plan`` only stamps ``timezone.now()`` into the issue-date label (decision 627, ``merge.issue_date_label``
renders it on the space clock); it decides nothing by time itself, so the derived premise covers it.
"""
OPERATIONS = {
    'apps/events/certificates/issue_plan.py::plan': '934d783c1d30dce386675a74bd417e43eaaaf2ef9f2429d9c56d640beb128aa9',
    # Decision 1011 (D04-R27 shard round11_int4_orghours): the bank period is the tenant's local month / year; proved, no longer gap rows.
    'apps/bookings/organization_hours.py::quote_allowance': 'e452c32f0f28cbff0362208c847ebdaa80282ef69c06a02fc4cd5e6d3589a003',
    'apps/bookings/organization_hours_admin.py::adjust': '21f295b612af0caa98d4df46bffe227680833ff0a4cce1aed354c3139470b25d',
    'apps/bookings/organization_hours_admin.py::state': '2adc2981bff45b6d085792a313af141fb62cbd023b11909d6ce155a87182ca70',
}
