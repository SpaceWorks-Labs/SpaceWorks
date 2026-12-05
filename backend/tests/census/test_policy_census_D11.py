"""A successful first policy write must audit the newly persisted policy."""
import pytest
from django.db import connection

from apps.events.certificates.models import EventCertificatePublicationPolicy
from tests.census.audit_contract_census_D11 import assert_delta, audit_rows
from tests.events.conftest import event_test_host  # noqa: F401
from tests.modules.switch_matrix_object_contracts import OPERATIONS
from tests.modules.switch_matrix_object_helpers import object_world, request, response_pair

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_audit, pytest.mark.area_events]


class MissingPolicyAudit(AssertionError):
    """Narrow known mismatch; another failure must remain an ordinary failure."""


@pytest.mark.parametrize("native", [
    pytest.param(value, id=label)
    for value, label in ((False, "browser"), (True, "native"))
])
def test_first_false_signatory_policy_write_is_audited(native):
    _space, client, objects = object_world(native)
    event = objects["event"]
    assert EventCertificatePublicationPolicy.objects.filter(event=event).count() == 0
    op = next(op for op in OPERATIONS if op.name.endswith("signatory-policy") and op.method == "POST")
    before = audit_rows()
    assert connection.get_autocommit() and not connection.in_atomic_block, "D11 HTTP needs committed setup (613)"
    response = request(client, op, objects)
    assert response_pair(response) == (200, None), getattr(response, "data", None)
    assert EventCertificatePublicationPolicy.objects.filter(event=event).count() == 1
    policy = EventCertificatePublicationPolicy.objects.get(event=event)
    assert policy.signatory_approval_required is False
    if audit_rows() == before:
        raise MissingPolicyAudit("Expected exactly one event.certificate_signatory_approval_policy_changed entry")
    assert_delta(before, ["event.certificate_signatory_approval_policy_changed"])
