"""EVT-GAP-B2 states cells for the event and series website staff routes (decisions 1123, 1150, 1169): content PUT,
release POST, delay POST, asset upload POST and asset DELETE, each driven over HTTP on a LIVE event/series and on a
CANCELLED and a COMPLETED one.

Contract (services_website.locked_target): a terminal event or series is read-only, so every write answers 400
"Terminal events are read-only." and leaves the page, its revision, its delay and its assets untouched.
"""
from datetime import timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.events.models import Event, EventSeries
from apps.events.models_website import EventPage, EventPageAsset, EventPageSection, EventSession
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import l6_space, make_staff
from tests.events.test_series_passes import _series
from tests.events.test_website_assets import image_bytes, objects  # noqa: F401  (the `objects` storage fixture)
from tests.events.website_helpers import content, make_page, make_session, section, website_fixture

pytestmark = pytest.mark.django_db(transaction=True)
TERMINAL = "Terminal events are read-only."
CLOSED = ["cancelled", "completed"]


def _event_world(status):
    space, actor, event, page, _section = website_fixture()
    make_session(page=page, slug="talk", title="Talk", starts_at=event.starts_at,
                 ends_at=event.starts_at + timedelta(minutes=30), visibility="published")
    page.refresh_from_db()
    Event.objects.filter(pk=event.pk).update(status=status)
    return client_for(actor), f"/api/v1/admin/events/{event.pk}/website/", page


def _series_world(status):
    space = l6_space("evtb2-web")
    space.enabled_features = sorted({*space.enabled_features, "events.website"})
    space.save(update_fields=["enabled_features"])
    actor = make_staff(space)
    series = _series(space, actor)
    page = make_page(makerspace=space, series=series, released=True)
    start = series.occurrences.order_by("starts_at").first().starts_at  # a session must sit inside an occurrence window
    make_session(page=page, slug="talk", title="Talk", starts_at=start, ends_at=start + timedelta(minutes=30),
                 visibility="published")
    page.refresh_from_db()
    EventSeries.objects.filter(pk=series.pk).update(status=status)
    return client_for(actor), f"/api/v1/admin/event-series/{series.pk}/website/", page


WORLDS = [pytest.param(_event_world, id="event"), pytest.param(_series_world, id="series")]


def _upload(client, base):
    return client.post(base + "assets/", {"file": SimpleUploadedFile("a.png", image_bytes(), content_type="image/png"),
                                          "alt_text": "Portrait"}, format="multipart")


def _refused(response):
    assert response.status_code == 400 and TERMINAL in str(response.data), (response.status_code, response.data)


@pytest.mark.parametrize("world", WORLDS)
def test_website_content_saves_live_and_is_read_only_when_terminal(world, objects):
    client, base, page = world("published")
    before = page.revision
    saved = client.put(base, content(page, [section()]), format="json")
    assert saved.status_code == 200, saved.data
    page.refresh_from_db()
    assert page.revision == before + 1 and EventPageSection.objects.filter(page=page, slug="intro").exists()


@pytest.mark.parametrize("status", CLOSED)
@pytest.mark.parametrize("world", WORLDS)
def test_website_content_is_refused_when_terminal(world, status, objects):
    client, base, page = world(status)
    before = page.revision
    _refused(client.put(base, content(page, [section()]), format="json"))
    page.refresh_from_db()
    assert page.revision == before and not EventPageSection.objects.filter(page=page, slug="intro").exists()


@pytest.mark.parametrize("world", WORLDS)
def test_website_release_toggles_live(world, objects):
    client, base, page = world("published")
    response = client.post(base + "release/", {"released": False, "revision": page.revision}, format="json")
    assert response.status_code == 200, response.data
    page.refresh_from_db()
    assert page.released is False


@pytest.mark.parametrize("status", CLOSED)
@pytest.mark.parametrize("world", WORLDS)
def test_website_release_is_refused_when_terminal(world, status, objects):
    client, base, page = world(status)
    _refused(client.post(base + "release/", {"released": False, "revision": page.revision}, format="json"))
    page.refresh_from_db()
    assert page.released is True


@pytest.mark.parametrize("world", WORLDS)
def test_website_delay_applies_live(world, objects):
    client, base, page = world("published")
    session = EventSession.objects.get(page=page, slug="talk")
    response = client.post(f"{base}sessions/{session.slug}/delay/", {"delay_minutes": 15}, format="json")
    assert response.status_code == 200, response.data
    assert EventSession.objects.get(page=page, slug="talk").delay_minutes == 15


@pytest.mark.parametrize("status", CLOSED)
@pytest.mark.parametrize("world", WORLDS)
def test_website_delay_is_refused_when_terminal(world, status, objects):
    client, base, page = world(status)
    session = EventSession.objects.get(page=page, slug="talk")
    _refused(client.post(f"{base}sessions/{session.slug}/delay/", {"delay_minutes": 15}, format="json"))
    assert EventSession.objects.get(page=page, slug="talk").delay_minutes == 0


@pytest.mark.parametrize("world", WORLDS)
def test_website_asset_uploads_and_deletes_live(world, objects):
    client, base, page = world("published")
    created = _upload(client, base)
    assert created.status_code == 201, created.data
    assert EventPageAsset.objects.filter(page=page).count() == 1
    deleted = client.delete(base + f"assets/{created.data['id']}")
    assert deleted.status_code == 204 and EventPageAsset.objects.filter(page=page).count() == 0


@pytest.mark.parametrize("status", CLOSED)
@pytest.mark.parametrize("world", WORLDS)
def test_website_asset_upload_is_refused_when_terminal(world, status, objects):
    client, base, page = world(status)
    _refused(_upload(client, base))
    assert not EventPageAsset.objects.filter(page=page).exists() and not objects


@pytest.mark.parametrize("status", CLOSED)
@pytest.mark.parametrize("world", WORLDS)
def test_website_asset_delete_is_refused_when_terminal(world, status, objects):
    client, base, page = world("published")
    created = _upload(client, base)
    assert created.status_code == 201, created.data
    (EventSeries if "event-series" in base else Event).objects.filter(pk=base.split("/")[5]).update(status=status)
    _refused(client.delete(base + f"assets/{created.data['id']}"))
    assert EventPageAsset.objects.filter(page=page).count() == 1
