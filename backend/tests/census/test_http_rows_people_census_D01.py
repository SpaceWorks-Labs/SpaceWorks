"""D01: account and membership writes refuse every wrong body unchanged and accept the border (rows: http_rows_people)."""
import pytest

from tests.accounts.login_risk_helpers import mail  # noqa: F401
from tests.accounts.test_walk_in_contact_f1 import mails as walk_in_mails  # noqa: F401
from tests.census.http_proof_census_D01 import case, prove
from tests.census.http_rows_people_census_D01 import PEOPLE as ROWS
from tests.data_export.test_staff_prepared_export import desk as export_desk, subject_setup  # noqa: F401
from tests.hosting_requests.conftest import managed  # noqa: F401
from tests.makerspaces.test_guardian_link_http_screens07 import mails as guardian_mails  # noqa: F401
from tests.makerspaces.test_guest_invites_2290 import world as sponsored_guest_world  # noqa: F401
from tests.makerspaces.test_guest_staff_invites_2292 import world as staff_guest_world  # noqa: F401


@pytest.mark.parametrize("row", [case(row) for row in ROWS])
def test_the_route_refuses_every_wrong_body_unchanged(row, request, monkeypatch):
    prove(row, request, monkeypatch)
