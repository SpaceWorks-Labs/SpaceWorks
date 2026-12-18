import pytest
from django.db import connection

from apps.tenant_rls.role_contract import effective_mode

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _only_under_narrow_role(request):
    # The session reconnects as the narrow role only under the LOCAL-ONLY --narrow-role option (tests/conftest.py).
    if not request.config.getoption("--narrow-role"):
        pytest.skip("needs --narrow-role")


def test_suite_runs_as_the_narrow_role_with_rls_enforced():
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_user, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
        assert cursor.fetchone() == ("spaceworks_app", False, False)
        cursor.execute("SELECT count(*) FROM pg_policies WHERE policyname = 'spaceworks_rls_tenant'")
        assert cursor.fetchone()[0] > 100
    assert effective_mode(connection) == "enforce"
