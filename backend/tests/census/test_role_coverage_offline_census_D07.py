"""D07 guard without a database: a live staff operation never loses its role contract unnoticed.

`test_roles_census_D07.py` is marked for the database, so a run without one never reached its coverage case, and a
regenerated `derived_role_contracts_census_D07.json` that dropped rows went through. The coverage case itself reads only
the URL map and the policy tables, so it runs here too: every dropped row needs a hand row, unless its route is gone.
"""
from tests.census import test_roles_census_D07 as roles


def test_every_live_staff_operation_still_has_a_role_contract():
    roles.test_every_staff_operation_needs_a_reviewed_http_role_case(lambda name, value: None)
