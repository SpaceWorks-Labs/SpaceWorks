"""UX-D B4: the public availability answer names archived and moved spaces; hidden and missing stay one 404.

A slug is public, so confirming "archived" / "moved" discloses nothing new. A missing space, a space
that never went live (importing) and an archived space hidden from the directory all answer the same
404 body, and `moved` carries no destination (none is recorded publicly)."""

import pytest
from cryptography.fernet import Fernet
from django.urls import reverse

from apps.makerspaces import lifecycle
from apps.makerspaces.models import Makerspace
from apps.tenant_migration import cutover
from apps.tenant_migration.models import MigratedOutHandoff
from tests.tenant_migration.protocol_helpers import source_pairing, superadmin
from tests.tenant_migration.test_cutover import _quiesce_source

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def encryption_key(settings):
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode("ascii")


def _get(slug):
    from rest_framework.test import APIClient

    return APIClient().get(reverse("public-makerspace-availability", args=[slug]))


def test_active_and_paused_keep_their_answers():
    space = Makerspace.objects.create(name="Live", slug="uxd-live")
    assert _get("uxd-live").data == {"state": "active"}
    Makerspace.objects.filter(pk=space.pk).update(lifecycle_state=Makerspace.LifecycleState.SUSPENDED)
    assert _get("uxd-live").data == {"state": "paused"}


def test_archived_space_answers_archived():
    actor = superadmin("avail-archived")
    space = Makerspace.objects.create(name="Closed", slug="uxd-closed")
    lifecycle.archive(space, actor)
    response = _get("uxd-closed")
    assert response.status_code == 200
    assert response.data == {"state": "archived"}


def test_migrated_space_answers_moved_without_a_destination():
    actor = superadmin("avail-moved")
    space = Makerspace.objects.create(name="Moved", slug="uxd-moved")
    pairing, _target, _key = source_pairing(actor, space)
    _quiesce_source(space, actor)
    cutover.retire_source(pairing=pairing, makerspace=space, actor=actor)
    assert MigratedOutHandoff.objects.filter(source_tenant=space).exists()
    response = _get("uxd-moved")
    assert response.status_code == 200
    assert response.data == {"state": "moved"}


def test_hidden_and_missing_spaces_are_the_same_404():
    actor = superadmin("avail-hidden")
    hidden = Makerspace.objects.create(name="Hidden", slug="uxd-hidden", hidden_from_central_directory=True)
    lifecycle.archive(hidden, actor)
    Makerspace.objects.create(name="Never live", slug="uxd-importing",
                              lifecycle_state=Makerspace.LifecycleState.IMPORTING)
    missing = _get("uxd-does-not-exist")
    assert missing.status_code == 404
    for slug in ("uxd-hidden", "uxd-importing"):
        response = _get(slug)
        assert response.status_code == 404
        assert response.content == missing.content
