"""Views that look into the body before the serializer does still answer a body that is no object with a 400."""
import json
from types import SimpleNamespace

import pytest
from django.urls import reverse
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.tenant_migration.http_tenant_authority_machines import _operator_target
from tests.accounts.account_factories import make_staff
from tests.accounts.reauth_helpers import force_recent_authenticate
from tests.return_helpers import make_space

BODIES = (None, [1], ["user_id"], "x", 5)


@pytest.mark.parametrize("method", ["POST", "PATCH"])
@pytest.mark.parametrize("body", BODIES)
def test_the_operator_write_check_refuses_a_body_that_is_no_object(method, body):
    view = SimpleNamespace(request=SimpleNamespace(method=method, data=body), kwargs={"pk": 1, "user_pk": 2})
    with pytest.raises(ValidationError) as refused:
        _operator_target(view)
    assert set(refused.value.detail) == {"non_field_errors"}


def refuse_all(space, method, route, audit_action):
    client = APIClient()
    force_recent_authenticate(client, make_staff(space, username=f"{space.slug}-manager"))
    for body in BODIES:
        # Written out by hand: the test client would turn None into an empty request, not into a JSON null.
        answer = client.generic(method, reverse(route, args=[space.pk]), json.dumps(body), content_type="application/json")
        assert answer.status_code == 400 and "non_field_errors" in answer.data, (body, answer.data)
    assert not AuditLog.objects.filter(action=audit_action).exists()


@pytest.mark.django_db
def test_payment_settings_refuse_a_body_that_is_no_object():
    refuse_all(make_space("body-shape-payments"), "PATCH", "admin-makerspace-payment-settings",
               "payments.settings_updated")


@pytest.mark.django_db
def test_the_stocktake_policy_refuses_a_body_that_is_no_object():
    space = make_space("body-shape-stocktake")
    space.enabled_modules = sorted({*space.enabled_modules, "stocktake"})
    space.save(update_fields=["enabled_modules"])
    space.refresh_from_db()
    space.enabled_features = sorted({*space.enabled_features, "stocktake.discipline"})
    space.save(update_fields=["enabled_features"])
    refuse_all(space, "PUT", "stocktake-policy", "stocktake.policy_updated")
