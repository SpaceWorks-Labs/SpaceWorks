"""POST-INT3 (decision 1000): the three report builders whose window proofs a lane shard registers.

They carry no clock call of their own (the caller's ``date_range`` goes through ``apply_range``), so the inventory lists them
through ``inventory_census_D04.REPORT_WINDOW_OPERATIONS``; these are their reviewed fingerprints, covered by the
``round11_r22b_04`` window proofs.
"""
OPERATIONS = {
    'apps/operations/reports_completeness_ops.py::build_incidents_register': 'e75b695d9460148b37f3c3ce5b92dfefb9647fc3432cbcd965a7d7f5ab0edfcf',
    'apps/operations/reports_completeness_ops.py::build_machine_jobs': '0ee9adb597058405796661de8a73059cbd3ab07d8e8010b1e4814c93c6be65bf',
    'apps/operations/reports_completeness_people.py::build_guest_passes_export': '2c2f88195217a86f2cef6a66eedca78d7673fd5df14b6cb0f0cd26e3c1b214c9',
}
