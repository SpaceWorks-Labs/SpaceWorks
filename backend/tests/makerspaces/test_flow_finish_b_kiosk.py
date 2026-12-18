"""MEMBER-FINISH-B (1221): creating a kiosk station is the space manager's act, and a foreign space is an unknown space.

`test_kiosk_stations.py` asserts the cross-tenant create as `in (403, 404)`, which proves nothing (1133). Here every
refusal is exact: anonymous 401, a plain member and staff without `manage_makerspace` 403 `permission_denied`, and a manager
of ANOTHER space gets byte-for-byte what an unknown space id gets (1169: no existence oracle on a space-addressed write).
A switched-off feature and an archived space are the exact 404. Nothing is stored for any refusal; the home control is the
space's own manager, who gets a 201 with a no-store secret.
"""
import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace, Station
from tests.account_split.sweep_g1_helpers import event_staff as make_staff
from tests.events.checkin_helpers import client_for, make_member
from tests.makerspaces.test_kiosk_stations import kiosk_settings, kiosk_space  # noqa: F401  (autouse fixture)

pytestmark = pytest.mark.django_db
BODY = {"name": "Front desk", "kind": "handover"}


def _url(space_pk):
    return reverse("admin-kiosk-station-list-create", kwargs={"makerspace_id": space_pk})


def test_a_manager_creates_a_station_and_every_other_caller_is_refused_exactly_with_nothing_stored():
    space, other = kiosk_space("fb-kiosk-a"), kiosk_space("fb-kiosk-b")
    manager = make_staff(space)
    outsider = make_staff(other, username="fb-kiosk-outsider")
    plain = make_member(space, username="fb-kiosk-plain")
    unknown = client_for(outsider).post(_url(10**9), BODY, format="json")
    assert (unknown.status_code, unknown.data["code"]) == (404, "not_found")
    created = client_for(manager).post(_url(space.pk), BODY, format="json")
    assert created.status_code == 201 and created["Cache-Control"] == "private, no-store" and len(created.data["pin"]) == 8
    assert Station.objects.filter(makerspace=space).count() == 1
    assert AuditLog.objects.filter(action="kiosk.station_created", makerspace=space).count() == 1
    assert APIClient().post(_url(space.pk), BODY, format="json").status_code == 401
    refused = client_for(plain).post(_url(space.pk), BODY, format="json")
    assert (refused.status_code, refused.data["code"]) == (403, "permission_denied")
    foreign = client_for(outsider).post(_url(space.pk), BODY, format="json")
    assert (foreign.status_code, foreign.data) == (unknown.status_code, unknown.data)
    assert Station.objects.filter(makerspace=space).count() == 1
    assert AuditLog.objects.filter(action="kiosk.station_created").count() == 1


def test_a_switched_off_feature_and_an_archived_space_refuse_a_station_create_with_the_exact_404():
    space = kiosk_space("fb-kiosk-closed")
    manager = make_staff(space)
    client = client_for(manager)
    unknown = client.post(_url(10**9), BODY, format="json")
    space.enabled_features = [f for f in space.enabled_features if f != "inventory.kiosk"]
    space.save(update_fields=["enabled_features"])
    off = client.post(_url(space.pk), BODY, format="json")
    assert (off.status_code, off.data["code"]) == (404, "feature_disabled")
    space.enabled_features = [*space.enabled_features, "inventory.kiosk"]
    space.save(update_fields=["enabled_features"])
    Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())
    archived = client.post(_url(space.pk), BODY, format="json")
    assert (archived.status_code, archived.data) == (unknown.status_code, unknown.data)
    assert not Station.objects.filter(makerspace=space).exists()
