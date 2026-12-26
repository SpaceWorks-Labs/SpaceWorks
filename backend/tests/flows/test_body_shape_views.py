"""Views that look into the body before the serializer does still answer a body that is no object with a 400."""
from types import SimpleNamespace

import pytest
from django.urls import reverse
from rest_framework.exceptions import ValidationError

from apps.audit.models import AuditLog
from apps.tenant_migration.http_tenant_authority_machines import _operator_target
from tests.accounts.account_factories import make_staff
from tests.accounts.reauth_helpers import force_recent_authenticate
from tests.return_helpers import make_space

BODIES = ([1], ["user_id"], "x", 5)


@pytest.mark.parametrize("method", ["POST", "PATCH"])
@pytest.mark.parametrize("body", BODIES)
def test_the_operator_write_check_refuses_a_body_that_is_no_object(method, body):
    view = SimpleNamespace(request=SimpleNamespace(method=method, data=body), kwargs={"pk": 1, "user_pk": 2})
    with pytest.raises(ValidationError) as refused:
        _operator_target(view)
    assert set(refused.value.detail) == {"non_field_errors"}


@pytest.mark.django_db
def test_payment_settings_refuse_a_body_that_is_no_object():
    from rest_framework.test import APIClient

    space = make_space("body-shape-payments")
    client = APIClient()
    force_recent_authenticate(client, make_staff(space, username="body-shape-manager"))
    for body in BODIES:
        answer = client.patch(reverse("admin-makerspace-payment-settings", args=[space.pk]), body, format="json")
        assert answer.status_code == 400 and "non_field_errors" in answer.data, (body, answer.data)
    assert not AuditLog.objects.filter(action="payments.settings_updated").exists()
