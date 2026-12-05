"""MEMBER-FINISH-B (1221): PATCH of a makerspace, who reaches it and what a closed space answers.

`MakerspaceDetailView.get_object` resolves through `gate_local_action` over `servable_queryset()` (593): a manager of another
space and the own manager of an archived space get exactly what an unknown id gets (404 `not_found`), staff standing in the
space without `manage_makerspace` is 403 `permission_denied`, anonymous is 401, and a refused PATCH writes no audit row. The
home control is the space's own manager, whose PATCH is a 200 with one `makerspace.updated` audit row.
"""
import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace
from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import authenticated_client, make_member, make_space

pytestmark = pytest.mark.django_db


def test_a_makerspace_patch_is_the_managers_act_and_foreign_archived_and_unprivileged_callers_are_refused_exactly():
    space, other, gone = make_space("fb-ms-a"), make_space("fb-ms-b"), make_space("fb-ms-c")
    manager = authenticated_client(make_member("fb-ms-manager", space))
    outsider = authenticated_client(make_member("fb-ms-outsider", other))
    url = reverse("admin-makerspace", args=[space.pk])
    unknown = outsider.patch(reverse("admin-makerspace", args=[10**9]), {}, format="json")
    assert (unknown.status_code, unknown.data["code"]) == (404, "not_found")
    home = manager.patch(url, {}, format="json")
    assert home.status_code == 200
    assert AuditLog.objects.filter(action="makerspace.updated", makerspace=space).count() == 1
    assert APIClient().patch(url, {}, format="json").status_code == 401
    reader = authenticated_client(staff_account(space, "fb-ms-reader", "inventory_manager"))
    refused = reader.patch(url, {}, format="json")
    assert (refused.status_code, refused.data["code"]) == (403, "permission_denied")
    foreign = outsider.patch(url, {}, format="json")
    assert (foreign.status_code, foreign.data) == (unknown.status_code, unknown.data)
    closed = authenticated_client(make_member("fb-ms-closed-manager", gone))
    Makerspace.objects.filter(pk=gone.pk).update(archived_at=timezone.now())
    archived = closed.patch(reverse("admin-makerspace", args=[gone.pk]), {}, format="json")
    assert (archived.status_code, archived.data) == (unknown.status_code, unknown.data)
    assert AuditLog.objects.filter(action="makerspace.updated").count() == 1


def test_clearing_the_cover_removes_the_key_releases_the_object_and_audits_once(monkeypatch, django_capture_on_commit_callbacks):
    from tests.test_public_images import cover_url, mock_public_storage

    delete = mock_public_storage(monkeypatch)
    space = make_space("fb-ms-cover")
    space.cover_image_key = f"makerspace/{space.id}/old-cover.png"
    space.save(update_fields=["cover_image_key"])
    user = make_member("fb-ms-cover-user", space)
    with django_capture_on_commit_callbacks(execute=True):
        response = authenticated_client(user).delete(cover_url(space))
    assert response.status_code == 200
    space.refresh_from_db()
    assert space.cover_image_key == ""
    delete.assert_called_once_with(f"makerspace/{space.id}/old-cover.png")
    assert AuditLog.objects.filter(action="makerspace.cover_cleared", makerspace=space).count() == 1
