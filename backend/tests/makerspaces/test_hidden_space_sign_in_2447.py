"""F61: a refusal about the caller's own sign-in keeps its reason for the space's own people in a hidden space."""
import pytest
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.accounts.authentication import SpaceWorksJWTAuthentication
from apps.hardware_requests.models import HardwareRequest
from apps.makerspaces.models import Makerspace
from tests.api_r2.test_person_credentials import _manager
from tests.makerspaces.test_membership_j1 import user
from tests.makerspaces.test_space_relation_routes_r2 import _space
from tests.return_helpers import make_user
from tests.stage4.helpers import bearer_client


@pytest.mark.parametrize("state", [{"archived_at": timezone.now()}, {"lifecycle_state": "migrated_out"}])
@pytest.mark.django_db
def test_own_staff_and_the_operator_keep_the_sign_in_reason(state, monkeypatch):
    space = _space("sign-in")
    staff = _manager(space)
    operator = make_user("sign-in-operator", role="superadmin", access_status="active", is_superuser=True)
    stranger = user("sign-in-stranger")
    loan = HardwareRequest.objects.create(makerspace=space, requester=staff, requester_username="s", status="issued")
    clients = [bearer_client(person) for person in (staff, operator, stranger)]
    Makerspace.objects.filter(pk=space.pk).update(**state)

    def authenticate(self, request, **kwargs):  # second factor not set up: raised while signing in, on any address
        raise PermissionDenied({"detail": "Set up a second factor.", "code": "mfa_enrolment_required"})

    monkeypatch.setattr(SpaceWorksJWTAuthentication, "_authenticate", authenticate)
    url = "/api/v1/admin/requests/{}/{}"
    for client in clients:  # strangers too: they get it for a missing number as well
        for method, tail in (("get", "timeline"), ("post", "accept")):
            real = getattr(client, method)(url.format(loan.pk, tail))
            missing = getattr(client, method)(url.format(2147483647, tail))
            assert real.json()["code"] == "mfa_enrolment_required", (method, real.content)
            assert (real.status_code, real.content) == (missing.status_code, missing.content), method
