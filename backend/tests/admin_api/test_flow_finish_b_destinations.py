"""MEMBER-FINISH-B (1221): notification destination create and secret rotation, refusals pinned exactly.

Create resolves the space through `rbac.scope_by_visibility_or_action(servable_queryset())`, so a manager of another space
and a manager of an archived space get byte-for-byte what an unknown space id gets (404 `not_found`); a plain member sees
the space and is refused 403 `permission_denied`; anonymous is 401; nothing is stored. The home control is the space's own
manager (201). Rotation of a secret in an archived space is the decided 403 (`require_action` runs before the lookup, GAP-
MEMBER2C) where an unknown space is 404, and writes no audit row.
"""
import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.integrations.models_destinations import NotificationDestination
from apps.makerspaces.models import Makerspace
from tests.r2_superadmin_local.helpers import api, superadmin
from tests.test_notification_admin_api import client_for, make_space, make_user, public_webhook_dns  # noqa: F401  (fixture)

pytestmark = pytest.mark.django_db
BODY = {"channel": "discord", "label": "Workshop", "webhook_url": "https://hooks.example/super-secret"}
MISSING = 987654


def _url(space_pk):
    return reverse("admin-notification-destinations", args=[space_pk])


def test_a_manager_creates_a_destination_and_every_other_caller_is_refused_exactly_with_nothing_stored():
    space, other, gone = make_space("fb-dest-a"), make_space("fb-dest-b"), make_space("fb-dest-c")
    manager = client_for(make_user("fb-dest-manager", space))
    outsider = client_for(make_user("fb-dest-outsider", other))
    unknown = outsider.post(_url(MISSING), BODY, format="json")
    assert (unknown.status_code, unknown.data["code"]) == (404, "not_found")
    created = manager.post(_url(space.pk), BODY, format="json")
    assert created.status_code == 201 and created.data["credential_set"] is True
    assert "super-secret" not in str(created.data)
    assert NotificationDestination.objects.filter(makerspace=space).count() == 1
    assert APIClient().post(_url(space.pk), BODY, format="json").status_code == 401
    plain = client_for(make_user("fb-dest-plain", space, role_slug="member"))
    refused = plain.post(_url(space.pk), BODY, format="json")
    assert (refused.status_code, refused.data["code"]) == (403, "permission_denied")
    foreign = outsider.post(_url(space.pk), BODY, format="json")
    assert (foreign.status_code, foreign.data) == (unknown.status_code, unknown.data)
    closed_manager = client_for(make_user("fb-dest-closed", gone))
    Makerspace.objects.filter(pk=gone.pk).update(archived_at=timezone.now())
    archived = closed_manager.post(_url(gone.pk), BODY, format="json")
    assert (archived.status_code, archived.data) == (unknown.status_code, unknown.data)
    assert NotificationDestination.objects.count() == 1


def test_rotating_a_destination_secret_in_an_archived_space_is_the_decided_403_and_an_unknown_space_is_404():
    space = make_space("fb-dest-rotate")
    client = api(superadmin("fb-dest-rotate-root"))
    Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())
    before = AuditLog.objects.count()
    closed = client.post(reverse("admin-notification-destination-rotate-secret", args=[space.pk, 1]), {}, format="json")
    missing = client.post(reverse("admin-notification-destination-rotate-secret", args=[MISSING, 1]), {}, format="json")
    assert closed.status_code == 403 and missing.status_code == 404
    assert AuditLog.objects.count() == before
