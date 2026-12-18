"""MONEY-EVT-B (decision 1226): an ARCHIVED sponsor stays editable, so its logo routes and its event link still work.

Contract (1226): archiving refuses only new money; the profile, the logo and the event link are not money. Each call
below is made on a sponsor whose `archived_at` is set, and the row is re-read: it is still archived. Storage is the one
replaced boundary (a real presign shape, a finalised object of a known size); the key, the quota charge, the audit rows
and the release of the replaced object are the real code.
"""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events.models import EventSponsor
from apps.inventory import public_image_storage as images
from apps.makerspaces.models import Makerspace
from apps.payments.donations.models import Sponsor
from apps.payments.donations.models_sponsors import SponsorEventLink
from tests.events.checkin_helpers import make_event
from tests.l18_local.helpers import client, setup

pytestmark = pytest.mark.django_db


def _logo(space, sponsor):
    return reverse("admin-sponsor-logo", kwargs={"makerspace_id": space.pk, "pk": sponsor.pk})


def _links(space, sponsor):
    return reverse("admin-sponsor-event-links", kwargs={"makerspace_id": space.pk, "pk": sponsor.pk})


def _link(space, link_id):
    return reverse("admin-sponsor-event-link", kwargs={"makerspace_id": space.pk, "pk": link_id})


def _archived(space, manager, name="Retired Co"):
    return Sponsor.objects.create(makerspace=space, name=name, created_by=manager, archived_at=timezone.now())


def _audits(space, action):
    return AuditLog.objects.filter(makerspace=space, action=action).count()


@pytest.mark.django_db(transaction=True)
def test_an_archived_sponsors_logo_is_presigned_attached_and_cleared_and_stays_archived(monkeypatch):
    from tests.lock_order_tracker import track_lock_order

    space, manager, _donor = setup("meb-logo", "finance.sponsors")
    sponsor = _archived(space, manager)
    presign = Mock(return_value={"url": "https://upload.example.test", "fields": {"key": "staging"}})
    release = Mock()
    monkeypatch.setattr(images, "presigned_upload", presign)
    monkeypatch.setattr(images, "finalize_upload", lambda key: SimpleNamespace(status="ok", size=10))
    monkeypatch.setattr(images, "sniff_is_valid_image", lambda key: True)
    monkeypatch.setattr("apps.payments.donations.views_sponsor_logo.images.release_public_image_on_commit", release)
    api = client(manager)
    url = _logo(space, sponsor)

    created = api.post(url, {"filename": "logo.png", "content_type": "image/png"}, format="json")
    assert created.status_code == 201
    key = created.json()["object_key"]
    assert key.startswith(f"sponsor/{space.pk}/") and key.endswith(".png") and presign.call_count == 1
    assert Sponsor.objects.get(pk=sponsor.pk).logo_key == ""  # a presign alone changes nothing

    with track_lock_order(extra_levels={Sponsor._meta.db_table: 5}) as traces:
        attached = api.put(url, {"object_key": key}, format="json")
    assert any(trace[:2] == [(2, "makerspaces_makerspace"), (5, Sponsor._meta.db_table)] for trace in traces)
    assert attached.status_code == 200
    sponsor.refresh_from_db()
    assert sponsor.logo_key == key and sponsor.archived_at is not None
    assert Makerspace.objects.get(pk=space.pk).storage_bytes_used == 10
    assert _audits(space, "sponsor.logo_updated") == 1

    outside = api.put(url, {"object_key": f"sponsor/{space.pk + 1}/x.png"}, format="json")
    assert outside.status_code == 400 and set(outside.json()) >= {"object_key"}
    assert Sponsor.objects.get(pk=sponsor.pk).logo_key == key and _audits(space, "sponsor.logo_updated") == 1

    with track_lock_order(extra_levels={Sponsor._meta.db_table: 5}) as traces:
        cleared = api.delete(url)
    assert any(trace[:2] == [(2, "makerspaces_makerspace"), (5, Sponsor._meta.db_table)] for trace in traces)
    assert cleared.status_code == 200
    sponsor.refresh_from_db()
    assert sponsor.logo_key == "" and sponsor.archived_at is not None
    assert release.call_count == 1 and release.call_args.args[1] == key
    assert _audits(space, "sponsor.logo_removed") == 1

    again = api.delete(url)  # closed: nothing left to clear; no second release, no second audit
    assert again.status_code == 200 and release.call_count == 1 and _audits(space, "sponsor.logo_removed") == 1


def test_an_event_link_unlinks_once_even_on_an_archived_sponsor_and_a_second_unlink_is_the_exact_404():
    space, manager, _donor = setup("meb-link", "finance.sponsors")
    sponsor = _archived(space, manager)
    event = make_event(space, "Robot arena")
    row = EventSponsor.objects.create(event=event, makerspace=space, label="Retired (arena)")
    api = client(manager)
    linked = api.post(_links(space, sponsor), {"event_sponsor": row.pk}, format="json")
    assert linked.status_code == 201
    url = _link(space, linked.json()["id"])
    other_space, other_manager, _ = setup("meb-link-b", "finance.sponsors")
    foreign = client(other_manager).delete(_link(other_space, linked.json()["id"]))
    missing = client(other_manager).delete(_link(other_space, 987654))
    assert (foreign.status_code, foreign.json()) == (missing.status_code, missing.json()) and foreign.status_code == 404
    assert SponsorEventLink.objects.filter(sponsor=sponsor).count() == 1

    assert api.delete(url).status_code == 204  # home control, on an archived sponsor
    assert SponsorEventLink.objects.filter(sponsor=sponsor).count() == 0
    assert Sponsor.objects.get(pk=sponsor.pk).archived_at is not None
    assert _audits(space, "sponsor.event_unlinked") == 1
    closed = api.delete(url)
    assert (closed.status_code, closed.json()["code"]) == (404, "not_found")
    assert _audits(space, "sponsor.event_unlinked") == 1
