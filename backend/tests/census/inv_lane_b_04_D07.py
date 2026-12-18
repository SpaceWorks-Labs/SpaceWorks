"""D07 inventory lane B, fourth shard (census CEN-BF): published public event website, ticket-shop access code.

`BUILDERS` return path bindings and are also reached by the shared probe, so every hook returns at once for an operation outside its
route set and builds idempotently. `PRESEED` hooks run only in the lane's member world. Imports are lazy (no database at import)."""


def _name(operation):
    return operation.bare_name.split(":")[-1]


WEBSITE_ROUTES = frozenset({"public-event-website", "public-event-website-schedule", "public-event-website-section",
                            "public-event-website-session", "public-event-website-speaker", "public-event-website-image"})
WEBSITE_IMAGE = b"\x89PNG d07 lane b"


def published_website(operation, world):
    """A RELEASED `EventPage` for the home event: a speaker and an FAQ section, one session, one picture owned by the page (the key
    carries the page prefix, which is the ownership proof `website_assets.owns` reads), published through the fixture snapshot
    (`tests/events/website_helpers.snapshot`, the way the website suites publish: production saves never publish implicitly)."""
    if _name(operation) not in WEBSITE_ROUTES:
        return {}
    from apps.events.models import Event
    from apps.events.models_website import EventPage, EventPageAsset, EventPageSection
    from apps.makerspaces import website_assets
    from apps.makerspaces.models import Makerspace
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_models import local_row
    from tests.census.inv_lane_b_02_D07 import NOTICE_IMAGES
    from tests.events.website_helpers import make_session, snapshot
    event = local_row(Event, world)
    space = world.space
    features = sorted({*space.enabled_features, "events.website"})
    Makerspace.objects.filter(pk=space.pk).update(enabled_features=features, public_site_enabled=True)
    space.enabled_features, space.public_site_enabled = features, True
    with boundary_tenant_write(space.pk):
        page = EventPage.objects.filter(event=event).first()
        if page is None:
            page = EventPage.objects.create(makerspace=space, event=event)
            key = website_assets.prefix("events", space.pk, page.pk) + "d07-lane-b.webp"
            asset = EventPageAsset.objects.create(page=page, object_key=key, size_bytes=len(WEBSITE_IMAGE), alt_text="D07 picture")
            EventPageSection.objects.create(page=page, kind="speaker", slug="ada", title="Ada", body="**Welcome**",
                                            visibility="published", asset=asset)
            EventPageSection.objects.create(page=page, kind="faq", slug="faq", title="Questions", visibility="published")
            make_session(page=page, slug="talk", title="Talk", starts_at=event.starts_at, ends_at=event.ends_at, visibility="published")
            snapshot(page, released=True)
        asset = page.assets.first()
    NOTICE_IMAGES[asset.object_key] = WEBSITE_IMAGE
    from apps.events.website_visibility import visible_page
    try:  # the builder proves its own state with the gate the public routes use (a refusal here names the missing piece)
        visible_page(Event.objects.select_related("makerspace").get(pk=event.pk))
    except Exception as exc:  # noqa: BLE001
        raise AssertionError(("D07 lane B: the released website is not visible", repr(exc), page.released, page.published_revision_id,
                              space.enabled_features, space.public_site_enabled)) from exc
    name = _name(operation)
    return {"slug": "talk" if name.endswith("session") else "ada" if name.endswith("speaker") else "faq",
            **({"asset_id": asset.pk} if name.endswith("image") else {})}


FEED_ROUTES = {"public-shift-calendar-feed": ("shifts", "events.shifts_feed"),
               "public-combined-calendar-feed": ("combined", "calendar.combined_feed"), "public-event-calendar-feed": (None, None)}


def feed_token(operation, world):
    """The bearer link of a calendar feed: the RAW token is returned only by the issuing writer, so the path binding is made by it
    (`calendar_feed_tokens.issue_or_rotate` for the shift and combined feeds, `services_calendar_feeds.issue_or_rotate_feed` for the
    member event feed), for the world's own actor in the world's own space."""
    name = _name(operation)
    if name not in FEED_ROUTES:
        return {}
    from apps.makerspaces.models import Makerspace
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    kind, feature = FEED_ROUTES[name]
    space, actor = world.space, world.actor
    if feature:
        features = sorted({*space.enabled_features, feature})
        Makerspace.objects.filter(pk=space.pk).update(enabled_features=features)
        space.enabled_features = features
    with boundary_tenant_write(space.pk):
        if kind:
            from apps.events import calendar_feed_tokens as tokens
            return {"raw_token": tokens.issue_or_rotate(space, actor, kind)[1]}
        from apps.events.services_calendar_feeds import issue_or_rotate_feed
        from apps.makerspaces.models import MakerspaceMembership
        membership = MakerspaceMembership.objects.get(makerspace=space, user=actor, status="active")
        return {"raw_token": issue_or_rotate_feed(membership, actor=actor)[1]}


ACCESS_CODES = {}  # space id -> the plaintext access code of the case's hidden ticket (only the real writer returns it)


def access_code(operation, home, fixture):
    """A hidden ticket type and its ACCESS code, made by the production writers (`create_ticket`, `create_promo`), so the shop POST
    that unlocks it is a real 200 (`orders_codes.unlocked_types`)."""
    if _name(operation) != "public-event-ticket-shop" or operation.method != "POST":
        return
    from decimal import Decimal
    from apps.events.models import Event
    from apps.events.promos import create_promo
    from apps.events.ticketing import create_ticket
    from apps.makerspaces.models import Makerspace
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_models import local_row
    space = home.space
    features = sorted({*space.enabled_features, "events.promo_codes", "events.orders", "events.ticket_types"})
    Makerspace.objects.filter(pk=space.pk).update(enabled_features=features)
    space.enabled_features = features
    event = local_row(Event, home)
    with boundary_tenant_write(space.pk):
        ticket = create_ticket(event, actor=fixture.staff_actor, name="D07 hidden", amount=Decimal(0), is_hidden=True)
        _promo, code = create_promo(event, actor=fixture.staff_actor, kind="access", ticket_type_id=ticket.pk, max_uses=5)
    ACCESS_CODES[space.pk] = code


def paid_order(operation, home, fixture):
    """The member's own PAID order, placed through the real order route (a free ticket settles at once), with its seat in the world:
    the chase and the seat claim are refused `order_not_payable` / 404 against the generic pending order row."""
    if _name(operation) not in {"member-order-chase", "member-order-seat-claim"}:
        return
    from decimal import Decimal
    from django.urls import reverse
    from apps.events.models import Event, EventOrder, EventTicketType
    from apps.makerspaces.models import Makerspace
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_models import local_row
    space = home.space
    features = sorted({*space.enabled_features, "events.orders"})
    Makerspace.objects.filter(pk=space.pk).update(enabled_features=features)
    space.enabled_features = features
    event = local_row(Event, home)
    with boundary_tenant_write(space.pk):
        ticket = EventTicketType.objects.filter(event=event, name="D07 lane B ticket").first() or EventTicketType.objects.create(
            makerspace=space, event=event, name="D07 lane B ticket", amount=Decimal("0"), pricing_mode="fixed")
        response = fixture.clients["browser"].post(
            reverse("member-event-orders", kwargs={"makerspace_id": space.pk, "event_id": event.pk}),
            {"tickets": [{"ticket_type_id": ticket.pk, "quantity": 1}]}, format="json")
    assert response.status_code in (200, 201), (response.status_code, getattr(response, "data", None))
    order = EventOrder.objects.filter(buyer=home.actor, event=event).order_by("-pk").first()
    home.objects["events.EventOrder"] = order
    seat = order.seats.order_by("pk").first()
    if seat is not None:
        home.objects["events.EventOrderSeat"] = seat


def account_less_space(operation, home, fixture):
    """The public issue report/photo routes exist only for a space WITHOUT member accounts (`request_access.contact_requests_allowed`;
    elsewhere the report is made from the member area and the public route answers 404): switch that module off in the home space."""
    if _name(operation) not in {"public-issue-report", "public-issue-photo-upload"}:
        return
    from apps.makerspaces.models import Makerspace
    space = home.space
    modules = [key for key in space.enabled_modules if key not in {"member_accounts", "membership"}]
    Makerspace.objects.filter(pk=space.pk).update(enabled_modules=modules)
    space.enabled_modules = modules


def ended_event_with_survey(operation, home, fixture):
    """Feedback exists only AFTER the event: the member route needs `now >= event.ends_at` and an open survey
    (views_feedback_member.py `_survey_for_registration`), the public one an ended, live, public event with an open survey
    (views_feedback_public.py `_public_feedback_event`). The home event starts tomorrow, so it is moved into the past (the way lane F
    moves it for a duty window; no production writer ends an event by the clock), after the registration and survey are written."""
    if _name(operation) not in {"member-event-feedback", "public-event-feedback"}:
        return
    from datetime import timedelta
    from django.utils import timezone
    from apps.events.models import Event, EventFeedbackSurvey
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_models import local_row
    event = local_row(Event, home)
    now = timezone.now()
    with boundary_tenant_write(home.space.pk):
        EventFeedbackSurvey.objects.get_or_create(event=event, defaults={
            "title": "D07 lane B survey", "is_open": True,
            "questions": [{"id": "q1", "label": "Rating", "type": "number", "options": [], "required": True}]})
        EventFeedbackSurvey.objects.filter(event=event).update(is_open=True)  # the member hook's survey is created closed
        Event.objects.filter(pk=event.pk).update(starts_at=now - timedelta(hours=3), ends_at=now - timedelta(hours=1))
    event.refresh_from_db()


PASS_TYPES = {}  # space id -> the free pass type of the case


def series_pass(operation, home, fixture):
    """A PUBLIC series whose upcoming public occurrence is the home event, with the passes feature on and one FREE pass type saved by
    the production writer (`passes.save_pass_type`), so the member's GET lists it and the POST places (and settles) a real order."""
    if _name(operation) != "member-series-passes":
        return
    from decimal import Decimal
    from apps.events.models import Event, EventSeries
    from apps.events.passes import save_pass_type
    from apps.makerspaces.models import Makerspace
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_models import local_row
    space = home.space
    features = sorted({*space.enabled_features, "events.series_passes"})
    Makerspace.objects.filter(pk=space.pk).update(enabled_features=features)
    space.enabled_features = features
    series, event = local_row(EventSeries, home), local_row(Event, home)
    with boundary_tenant_write(space.pk):
        EventSeries.objects.filter(pk=series.pk).update(is_public=True)
        Event.objects.filter(pk=event.pk).update(series=series, series_occurrence_key="d07-lane-b", series_revision=series.revision)
        row = save_pass_type(series, actor=fixture.staff_actor, name="D07 pass", amount=Decimal(0), is_active=True)
    series.refresh_from_db()
    home.objects["events.EventSeries"] = series
    PASS_TYPES[space.pk] = row.pk


def pass_facts(operation, world):
    if _name(operation) == "member-series-passes" and operation.method == "POST" and world.space.pk in PASS_TYPES:
        return {"pass_type_id": PASS_TYPES[world.space.pk]}
    return {}


def feedback_facts(operation, world):
    if _name(operation) in {"member-event-feedback", "public-event-feedback"} and operation.method == "POST":
        return {"answers": {"q1": 5}}  # the survey's one required number question (written by the same hook family)
    return {}


def shop_facts(operation, world):
    if _name(operation) == "public-event-ticket-shop" and operation.method == "POST" and world.space.pk in ACCESS_CODES:
        return {"access_codes": [ACCESS_CODES[world.space.pk]]}
    return {}


BUILDERS = [published_website, feed_token]
FACTS = [shop_facts, pass_facts, feedback_facts]
PRESEED = [access_code, series_pass, paid_order, account_less_space, ended_event_with_survey]
