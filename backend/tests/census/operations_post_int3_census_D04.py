"""POST-INT3 (decision 1000): the three report builders whose window proofs a lane shard registers.

They carry no clock call of their own (the caller's ``date_range`` goes through ``apply_range``), so the inventory lists them
through ``inventory_census_D04.REPORT_WINDOW_OPERATIONS``; these are their reviewed fingerprints, covered by the
``round11_r22b_04`` window proofs.
"""
OPERATIONS = {
    'apps/operations/reports_completeness_ops.py::build_incidents_register': 'a61a9bf6fd7782db470439907e6433f8951484a2c4e8d5354a3e69d5ba17d3b1',
    'apps/operations/reports_completeness_ops.py::build_machine_jobs': '5701d1640fa19dc35d6433bdc97c457aaf0764020fbf58c91b4e8dbe6b08c736',
    'apps/operations/reports_completeness_people.py::build_guest_passes_export': 'bef019253a8a60db7e369e3a88a7e9448e6d5136b6312553a721d145aa238ed9',
}
