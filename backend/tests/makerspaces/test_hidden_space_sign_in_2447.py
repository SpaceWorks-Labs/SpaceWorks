"""F61: a refusal about the caller's own sign-in keeps its reason for the space's own people in a hidden space."""
import pytest
from django.core import signing
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.accounts.authentication import SpaceWorksJWTAuthentication
from apps.hardware_requests.models import HardwareRequest
from apps.makerspaces.models import Makerspace
from apps.payments import views_documents
from apps.payments.document_delivery import SALT
from apps.tenant_migration import hidden_space_answers
from tests.api_r2.test_person_credentials import _manager
from tests.makerspaces import object_walk_support as support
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
    # Every address refuses alike here, so the answer alone cannot show that it was left unreplaced: count the replacements.
    replaced, replace = [], hidden_space_answers._missing_objects_answer
    monkeypatch.setattr(hidden_space_answers, "_missing_objects_answer",
                        lambda *args: replaced.append(True) or replace(*args))
    url = "/api/v1/admin/requests/{}/{}"
    for client, own in zip(clients, (True, True, False)):  # a stranger gets the missing number's answer
        for method, tail in (("get", "timeline"), ("post", "accept")):
            replaced.clear()
            real = getattr(client, method)(url.format(loan.pk, tail))
            assert bool(replaced) is not own, (method, own, real.content)
            missing = getattr(client, method)(url.format(2147483647, tail))
            assert real.json()["code"] == "mfa_enrolment_required", (method, real.content)
            assert (real.status_code, real.content) == (missing.status_code, missing.content), method


@pytest.mark.parametrize("state", [{"archived_at": timezone.now()}, {"lifecycle_state": "migrated_out"}])
@pytest.mark.django_db
def test_a_document_holder_without_a_membership_is_told_their_own_link_expired(state, monkeypatch):
    space, holder = _space("doc-link"), user("doc-link-holder")
    document = support.Builder(space, holder).get("payments.PaymentDocument")
    client = bearer_client(holder)
    Makerspace.objects.filter(pk=space.pk).update(**state)
    monkeypatch.setattr(views_documents, "DOWNLOAD_TTL", -1)  # every signed link is past its five minutes
    link = signing.dumps({"document": document.pk, "user": holder.pk, "space": space.pk, "audience": "member"},
                         salt=SALT)

    def get(pk, token):
        return client.get(reverse("payment-document-download", args=[pk]), {"token": token})

    assert get(document.pk, link).json()["code"] == "document_url_expired"
    wrong, missing = get(document.pk, link + "x"), get(2147483647, link + "x")
    assert (wrong.status_code, wrong.content) == (missing.status_code, missing.content)
