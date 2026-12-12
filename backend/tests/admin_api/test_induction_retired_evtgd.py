"""EVT-GAP-D (decisions 1150/1169): the three event-induction routes are a 410 tombstone for every caller.

`RetiredCertificationView.initial` refuses before authentication and before any id is resolved (decision 319 addendum),
so no event state, role or foreign-id distinction can exist. The live and closed events below must answer the same
410 `certifications_retired`, every caller must get it (anonymous included), and nothing may be written.
"""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.machines.models import EventInductionLink
from tests.events.checkin_helpers import make_event
from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import authenticated_client, make_space

pytestmark = pytest.mark.django_db


def _calls(space_id, event_id):
    return [
        ("post", reverse("admin-event-induction", args=[space_id, event_id]), {"certification_type_id": 1}),
        ("post", reverse("admin-event-induction-grant", args=[space_id, event_id]), {"user_ids": [1]}),
        ("delete", reverse("admin-event-induction-unlink", args=[1]), None),
    ]


@pytest.mark.parametrize("status", ["published", "cancelled", "completed"])
@pytest.mark.parametrize("who", ["anonymous", "member", "space_manager"])
def test_induction_routes_answer_410_to_every_caller_on_every_event_state(who, status):
    space = make_space(f"evtgd-ind-{who}".replace("_", "-"))
    foreign = make_space(f"evtgd-ind-foreign-{who}".replace("_", "-"))
    start = timezone.now() - timedelta(hours=1)
    event = make_event(space, status=status, starts_at=start, ends_at=start + timedelta(hours=2))
    client = APIClient() if who == "anonymous" else authenticated_client(staff_account(space, f"evtgd-ind-{who}"[:40], who))
    audits = AuditLog.objects.count()
    # A real, a foreign-space and a missing event id are indistinguishable: no id is looked up.
    for event_id in (event.pk, make_event(foreign).pk, 987654):
        for method, url, body in _calls(space.pk, event_id):
            response = getattr(client, method)(url, body, format="json") if body is not None else getattr(client, method)(url)
            assert (response.status_code, response.data["code"]) == (410, "certifications_retired"), (method, url)
    assert AuditLog.objects.count() == audits
    assert not EventInductionLink.objects.exists()
