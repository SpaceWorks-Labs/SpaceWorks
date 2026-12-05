"""GAP-MEMBER3B (1150, 1169): the applicant upload routes, with foreign ids, closed requests and the anonymous challenge.

An applicant needs no membership of the space they apply to (decisions 486/494), so these routes authorize on the
signed-in account, the servable space and the ``membership`` module BEFORE the serializer, and then every id the body
names (request, upload key, asset) is resolved to the caller's OWN rows: someone else's id answers exactly like a missing one.
"""
import uuid

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.makerspaces.models import MembershipApplicationFile as File
from tests.makerspaces.test_application_files_989 import apply, png, store, upload, user, world  # noqa: F401
from tests.accounts.reauth_helpers import force_recent_authenticate
from apps.evidence import storage

pytestmark = pytest.mark.django_db(transaction=True)


def _client(person):
    client = APIClient()
    force_recent_authenticate(client, person)
    return client


def _body(**extra):
    return {"question_id": "doc", "size": len(png()), "content_type": "image/png", **extra}


def test_the_anonymous_caller_gets_401_on_every_upload_route_and_nothing_is_created(store):
    space, _, applicant = world()
    reference = upload(store, applicant, space)
    anon = APIClient()
    before = File.objects.count()
    for response in (
        anon.post(reverse("member-admission-file-presign", args=[space.pk]), _body(), format="json"),
        anon.post(reverse("member-admission-file-complete", args=[space.pk]), _body(file_key="x"), format="json"),
        anon.post(reverse("member-admission-photo", args=[space.pk]), {"content_type": "image/png"}, format="json"),
        anon.delete(reverse("member-admission-file", args=[space.pk, reference["asset_id"]])),
    ):
        assert response.status_code == 401, response.content
    assert File.objects.count() == before


def test_a_foreign_request_id_answers_exactly_like_a_missing_one_on_presign_and_complete(store):
    space, _, applicant = world()
    row = apply(applicant, space, upload(store, applicant, space))
    stranger = _client(user("gm3x-upl-stranger"))
    for name, extra in (("member-admission-file-presign", {}), ("member-admission-file-complete", {"file_key": "1-" + "a" * 32})):
        real = stranger.post(reverse(name, args=[space.pk]), _body(request_id=row.pk, **extra), format="json")
        ghost = stranger.post(reverse(name, args=[space.pk]), _body(request_id=10**9, **extra), format="json")
        assert real.status_code == ghost.status_code == 404 and real.json() == ghost.json(), name


def test_a_closed_request_refuses_complete_with_the_exact_code_and_a_foreign_upload_key_is_not_found(store):
    space, _, applicant = world()
    row = apply(applicant, space, upload(store, applicant, space))
    owner = _client(applicant)
    closed = owner.post(reverse("member-admission-file-complete", args=[space.pk]),
                        _body(request_id=row.pk, file_key=f"{applicant.pk}-" + "b" * 32), format="json")
    assert closed.status_code == 400 and closed.json()["code"] == "application_file_closed"
    created = owner.post(reverse("member-admission-file-presign", args=[space.pk]), _body(), format="json").json()
    store.objects[storage.staging_key(f"application-files/{space.pk}/{created['file_key']}")] = png()
    thief_user = user("gm3x-upl-thief")
    thief = _client(thief_user)
    stolen = thief.post(reverse("member-admission-file-complete", args=[space.pk]),
                        _body(file_key=created["file_key"]), format="json")
    unknown = thief.post(reverse("member-admission-file-complete", args=[space.pk]),
                        _body(file_key=f"{uuid.uuid4().int % 10**6}-" + uuid.uuid4().hex), format="json")
    assert stolen.status_code == unknown.status_code == 400
    assert stolen.json()["code"] == unknown.json()["code"] == "application_file_not_uploaded"
    assert not File.objects.filter(owner=thief_user).exists()


def test_complete_is_idempotent_and_discard_is_204_once_then_404_and_a_stranger_cannot_discard(store):
    space, _, applicant = world()
    owner = _client(applicant)
    created = owner.post(reverse("member-admission-file-presign", args=[space.pk]), _body(), format="json").json()
    store.objects[storage.staging_key(f"application-files/{space.pk}/{created['file_key']}")] = png()
    url = reverse("member-admission-file-complete", args=[space.pk])
    first = owner.post(url, _body(file_key=created["file_key"]), format="json")
    again = owner.post(url, _body(file_key=created["file_key"]), format="json")
    assert first.status_code == again.status_code == 200 and first.json() == again.json()
    assert File.objects.filter(owner=applicant).count() == 1
    asset = reverse("member-admission-file", args=[space.pk, first.json()["asset_id"]])
    stranger = _client(user("gm3x-upl-discard"))
    real, missing = stranger.delete(asset), stranger.delete(reverse("member-admission-file", args=[space.pk, 10**9]))
    assert real.status_code == missing.status_code == 404 and real.json() == missing.json()
    assert File.objects.filter(owner=applicant).count() == 1
    assert owner.delete(asset).status_code == 204
    assert owner.delete(asset).status_code == 404
    assert not File.objects.filter(owner=applicant).exists()


def test_with_the_membership_module_off_every_upload_route_is_the_module_404_and_creates_nothing(store):
    space, _, applicant = world()
    reference = upload(store, applicant, space)
    space.enabled_modules = [m for m in space.enabled_modules if m != "membership"]
    space.save(update_fields=["enabled_modules"])
    owner, before = _client(applicant), File.objects.count()
    for response in (
        owner.post(reverse("member-admission-file-presign", args=[space.pk]), {}, format="json"),
        owner.post(reverse("member-admission-file-complete", args=[space.pk]), {}, format="json"),
        owner.post(reverse("member-admission-photo", args=[space.pk]), {}, format="json"),
        owner.delete(reverse("member-admission-file", args=[space.pk, reference["asset_id"]])),
    ):
        assert response.status_code == 404 and response.json()["code"] == "module_disabled", response.content
    assert File.objects.count() == before
