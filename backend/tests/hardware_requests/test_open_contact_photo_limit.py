"""aud-security-3-r2 F1 (decision 2278): one proven address holds the photos of one loan, and never staff's room."""
from types import SimpleNamespace

import pytest
from django.core.cache import cache
from django.test import override_settings
from rest_framework.exceptions import Throttled
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from apps.hardware_requests import self_checkout_views as views
from apps.hardware_requests.contact_verification import email_key
from apps.hardware_requests.throttles import AnonymousRequestIpBurstThrottle
from apps.makerspaces.models import StorageQuotaReservation
from apps.makerspaces.storage_reservations import MAX_OPEN_CONTACT_PHOTOS, reserve, reserved_bytes
from tests.test_r1_contact_self_checkout import _code, _fresh, _post, _space, _storage, mailbox  # noqa: F401

ADDRESS = "ada@example.test"


@pytest.mark.parametrize("contact", [True, False])
def test_an_account_gives_no_extra_budget_on_the_contact_path_only(contact, monkeypatch):
    cache.clear()
    monkeypatch.setattr(views, "get_public_makerspace", lambda slug: SimpleNamespace(pk=4))
    monkeypatch.setattr(views, "uses_contact_path", lambda request, space: contact)
    request = Request(APIRequestFactory().post("/", REMOTE_ADDR="203.0.113.10"))
    request._user = SimpleNamespace(is_authenticated=True, pk=7)

    def view():
        made = views.PublicToolEvidenceUploadUrlView()
        made.request, made.kwargs = request, {"makerspace_slug": "space"}
        return made
    throttle = AnonymousRequestIpBurstThrottle()
    answers = [throttle.allow_request(request, view()) for _ in range(throttle.num_requests + 1)]
    assert answers == [True] * throttle.num_requests + [not contact]


def _photo(space, mailbox, code, email=ADDRESS):  # noqa: F811
    cache.clear()
    return _post(space, "tools/evidence-url", {"evidence_type": "issue", "content_type": "image/png",
                                               "size": 100, "contact_email": email, "email_code": code})


@pytest.mark.django_db
@pytest.mark.usefixtures("_storage", "_fresh")
@override_settings(API_CLIENT_AUTH_REQUIRED=False)
def test_the_seventh_photo_is_refused_and_a_new_code_does_not_reset_the_count(mailbox):  # noqa: F811
    space = _space("open-photo-limit")
    code = _code(space, mailbox)
    assert [_photo(space, mailbox, code).status_code for _ in range(MAX_OPEN_CONTACT_PHOTOS)] == [201] * 6
    refused = _photo(space, mailbox, code)
    assert (refused.status_code, refused.data["code"]) == (429, "open_photo_limit")
    assert _photo(space, mailbox, _code(space, mailbox)).status_code == 429
    rows = StorageQuotaReservation.objects.filter(makerspace=space, proven_address=email_key(space, ADDRESS))
    assert rows.count() == 6
    # A used photo no longer counts, and its fingerprint is gone.
    from apps.makerspaces.storage_reservations import convert
    first = rows.first()
    from django.db import transaction
    with transaction.atomic():
        convert(space, first.object_key, 100, "evidence")
    first.refresh_from_db()
    assert first.proven_address == ""
    assert _photo(space, mailbox, _code(space, mailbox)).status_code == 201


@pytest.mark.django_db
@pytest.mark.parametrize("limit", ["storage", "storage_evidence_bytes"])
def test_staff_evidence_still_uploads_after_the_public_route_was_looped(limit, settings):
    settings.MANAGED_PLANS_ENABLED = False
    space = _space("staff-room")
    space.resource_limit_overrides = {limit: 1000}
    space.save(update_fields=["resource_limit_overrides"])

    def add(number, size=100, address=""):
        key = f"evidence/{space.pk}/{number}"
        return reserve(space.pk, key, size, bucket="b", staging_key=f"staging/{key}", ttl=60, kind="evidence",
                       proven_address=address)
    for number in range(10):  # two people without accounts fill the whole limit between them
        add(number, address="first" if number < 5 else "second")
    with pytest.raises(Exception) as full:
        add("eleventh", address="third")
    assert full.value.status_code in (400, 409)
    assert add("staff", size=1000).size_bytes == 1000
    assert (reserved_bytes(space), reserved_bytes(space, contact=True)) == (1000, 1000)


@pytest.mark.django_db
def test_the_repair_route_shares_the_same_count():
    space = _space("repair-photo-limit")

    def add(number):
        key = f"repairs/{space.pk}/{number}.png"
        return reserve(space.pk, key, 1, bucket="b", staging_key=f"staging/{key}", ttl=60, proven_address="same")
    for number in range(MAX_OPEN_CONTACT_PHOTOS):
        add(number)
    with pytest.raises(Throttled):
        add("seventh")


def test_the_repair_route_names_the_proven_address(monkeypatch):
    from apps.hardware_requests import contact_verification
    from apps.maintenance.repairs import views_public
    seen = {}
    monkeypatch.setattr(views_public, "_space", lambda slug: SimpleNamespace(pk=4))
    monkeypatch.setattr(contact_verification, "check_code", lambda *args: None)
    monkeypatch.setattr(views_public.PublicIssuePhotoUploadView, "throttle_classes", [])
    monkeypatch.setattr(views_public.photos, "issue_upload", lambda space, mime, owner, **kw: seen.update(kw, owner=owner) or {})
    request = APIRequestFactory().post("/", {"content_type": "image/png", "contact_email": ADDRESS, "email_code": "123456"}, format="json")
    assert views_public.PublicIssuePhotoUploadView.as_view()(request, makerspace_slug="space").status_code == 201
    key = email_key(SimpleNamespace(pk=4), ADDRESS)
    assert seen == {"proven_address": key, "owner": f"email:{key}"}
