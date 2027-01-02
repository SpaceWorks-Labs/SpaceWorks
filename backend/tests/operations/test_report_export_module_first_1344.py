"""Decision 1344: report exports check module state after tenant standing."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace
from tests.fixed_roles.helpers import staff_account
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import client_for
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes


pytestmark = [pytest.mark.django_db, pytest.mark.area_reports]


def export_url(makerspace_id):
    return reverse("report-export", args=[makerspace_id, "fablab-health"])


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_reports_off_precedes_export_action_refusals(native):
    space = live_space("export-1344-off", MODULE_KEYS - {"reports"})
    # Inventory scope resolves the space for one role. The other reaches the local staff refusal.
    for role in ("inventory_manager", "event_manager"):
        actor = staff_account(space, f"export-1344-{role}", role)
        client = client_for(actor, space, native)
        audit_count = AuditLog.objects.count()
        with no_domain_writes():
            response = client.get(export_url(space.pk), {"format": "csv"})
        assert (response.status_code, response.data) == (404, {
            "detail": "reports is turned off for this makerspace.",
            "code": "module_disabled",
            "module": "reports",
        }), role
        assert AuditLog.objects.count() == audit_count


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_reports_on_requires_the_export_action(native):
    space = live_space("export-1344-on", MODULE_KEYS)
    actor = staff_account(space, "export-1344-local", "event_manager")
    response = client_for(actor, space, native).get(export_url(space.pk), {"format": "csv"})
    assert (response.status_code, response.data) == (403, {
        "detail": "You do not have permission to perform this action.",
        "code": "permission_denied",
    })


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_export_outsider_and_missing_makerspace_get_the_same_refusal(native):
    space = live_space("export-1344-target", MODULE_KEYS - {"reports"})
    away = live_space("export-1344-away", MODULE_KEYS)
    actor = staff_account(away, "export-1344-outsider", "space_manager")
    client = client_for(actor, away, native)
    missing_id = max(space.pk, away.pk) + 100_000
    assert not Makerspace.objects.filter(pk=missing_id).exists()

    with no_domain_writes():
        foreign = client.get(export_url(space.pk), {"format": "csv"})
        missing = client.get(export_url(missing_id), {"format": "csv"})

    if native:
        expected = (403, {
            "detail": "Account context does not match this makerspace.",
            "code": "permission_denied",
        })
    else:
        expected = (404, {"detail": "Not found.", "code": "not_found"})
    assert (foreign.status_code, foreign.data) == expected
    assert (missing.status_code, missing.data) == expected
    assert foreign.content == missing.content
