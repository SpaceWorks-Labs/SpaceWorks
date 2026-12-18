"""D15 notice proof for `api_key_request_resolved`.

The real writers are `key_request_decisions.approve` / `.reject` (shared by /control/ and the web console). Each
decision tells the requester (audience `requester`) and the space's `manage_makerspace` staff (audience `staff`); a
refused or replayed decision tells nobody. The rows written are `NotificationEnvelope`s.
"""
import pytest
from cryptography.fernet import Fernet
from django.core.exceptions import ValidationError

from apps.apiclients import key_request_decisions as decisions
from apps.apiclients.models import ApiKeyRequest
from apps.integrations.models_contract import NotificationEnvelope
from apps.makerspaces.models import Makerspace
from tests.accounts.account_factories import make_staff
from tests.accounts.ua1_helpers import platform
from tests.return_helpers import make_user

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications]


def _request(space, requester, label):
    return ApiKeyRequest.objects.create(makerspace=space, requester=requester, label=label,
                                        allowed_origins=["https://integration.test"])


def _rows(space, row):
    return NotificationEnvelope.objects.filter(
        makerspace=space, event="api_key_request_resolved", source_id=str(row.pk))


def test_api_key_request_resolved_reaches_the_requester_and_the_space_managers_once_per_decision(settings):
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    space = Makerspace.objects.create(name="D15 keys", slug="d15-key-request")
    other_space = Makerspace.objects.create(name="D15 other keys", slug="d15-key-request-other")
    first_manager = make_staff(space, username="d15-key-manager-1", access_status="active")
    second_manager = make_staff(space, username="d15-key-manager-2", access_status="active")
    foreign_manager = make_staff(other_space, username="d15-key-foreign", access_status="active")
    root = platform("d15-key-root")
    requester = make_user("d15-key-requester", access_status="active")
    rejected, approved = _request(space, requester, "Rejected"), _request(space, requester, "Approved")
    assert not NotificationEnvelope.objects.filter(makerspace=space, event="api_key_request_resolved").exists()
    decisions.reject(root, rejected)
    rows = _rows(space, rejected)
    assert rows.count() == 3
    assert set(rows.filter(audience="requester").values_list("recipient_id", flat=True)) == {requester.pk}
    assert set(rows.filter(audience="staff").values_list("recipient_id", flat=True)) == {
        first_manager.pk, second_manager.pk}
    assert set(rows.values_list("source_kind", flat=True)) == {"apiclients.request"}
    assert not NotificationEnvelope.objects.filter(recipient=foreign_manager).exists()  # another tenant hears nothing
    assert not NotificationEnvelope.objects.filter(recipient=root).exists()
    with pytest.raises(ValidationError):  # replay: already decided
        decisions.reject(root, rejected)
    with pytest.raises(ValidationError):
        decisions.approve(root, rejected)
    assert _rows(space, rejected).count() == 3
    assert not _rows(space, approved).exists()  # the other open request is untouched
    decisions.approve(root, approved)
    rows = _rows(space, approved)
    assert rows.count() == 3
    assert set(rows.filter(audience="requester").values_list("recipient_id", flat=True)) == {requester.pk}
    assert set(rows.filter(audience="staff").values_list("recipient_id", flat=True)) == {
        first_manager.pk, second_manager.pk}
    assert NotificationEnvelope.objects.filter(makerspace=space, event="api_key_request_resolved").count() == 6
