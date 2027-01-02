"""A native erasure decision resolves its row's tenant without loosening binding."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from tests.modules.switch_matrix_object_helpers import response_pair, rolled_back
from tests.modules.test_switch_matrix_objects_ev_support import no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot, world

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership, pytest.mark.area_mobile]


def test_native_erasure_reject_keeps_fixed_tenant_and_missing_target_refusals():
    space, client, foreign_client, rows = world(True)
    actor, own = rows["role"].member, rows["erasure"]
    route = "admin-membership-erasure-reject"
    body = {"note": "Reviewed native decision"}
    before = domain_snapshot()
    with rolled_back():
        response = client.post(reverse(route, kwargs={"pk": own.pk}), body, format="json")
        assert response_pair(response) == (200, None)
        own.refresh_from_db()
        assert (own.status, own.decided_by_id, own.decision_note) == ("rejected", actor.pk, body["note"])
        assert list(AuditLog.objects.filter(makerspace=space, action="membership.erasure_rejected")
            .values_list("actor_id", "target_id")) == [(actor.pk, str(own.pk))]
    assert domain_snapshot() == before
    # A correctly authenticated native staff grant still cannot select a foreign
    # target, and cannot use a nonexistent ID to avoid its fixed tenant check.
    for target in (own.pk, 2147483647):
        with no_domain_writes():
            response = foreign_client.post(reverse(route, kwargs={"pk": target}), body, format="json")
        assert response_pair(response) == (403, "permission_denied")
    with no_domain_writes():
        response = client.post(reverse(route, kwargs={"pk": 2147483647}), body, format="json")
    assert response_pair(response) == (403, "permission_denied")
    assert domain_snapshot() == before
