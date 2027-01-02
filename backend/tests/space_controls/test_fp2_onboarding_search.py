import pytest

from tests.hosting_requests.helpers import invited_row, public_row
from tests.r2_superadmin_local.helpers import api, superadmin
from tests.return_helpers import make_user

pytestmark = pytest.mark.django_db
BASE = "/api/v1/admin/platform/hosting-requests"


@pytest.fixture(autouse=True)
def managed_host(settings):
    settings.PLATFORM_DOMAIN_SUFFIX = ".space-works.test"
    settings.INFRA_HOSTS = {"localhost"}


@pytest.mark.parametrize("term", ["  mArInA  ", "contact+work", "metal WORK"])
def test_onboarding_search_matches_before_pagination_and_combines_with_filters(term):
    match, _ = public_row(applicant_name="Marina Maker", applicant_email="contact+work@example.test",
                          space_name="Metal Workshop")
    public_row(applicant_name="Another Maker", applicant_email="elsewhere@example.test", space_name="Other Workshop")
    public_row(status="accepted", applicant_name=match.applicant_name, applicant_email=match.applicant_email,
               space_name=match.space_name)
    public_row(requested_kind="organization", applicant_name=match.applicant_name, applicant_email=match.applicant_email,
               space_name=match.space_name)
    client = api(superadmin())
    response = client.get(BASE, {"status": "submitted", "requested_kind": "makerspace", "q": term})
    assert response.status_code == 200
    assert response.data["count"] == 1 and response.data["next"] is None
    assert [(row["id"], row["inviter_summary"]) for row in response.data["results"]] == [(match.pk, "Public form")]


def test_onboarding_search_requires_superadmin():
    person = make_user("onboarding-search-person", access_status="active")
    response = api(person).get(BASE, {"q": "match"})
    assert (response.status_code, response.data["code"]) == (403, "permission_denied")


def test_onboarding_summary_for_a_deleted_inviter():
    row, _ = invited_row()
    response = api(superadmin()).get(f"{BASE}/{row.pk}")
    assert response.status_code == 200
    assert response.data["inviter_summary"] == "Invited via organization (deleted)"
