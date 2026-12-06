"""Round 31 shard 08 (decisions 627, 760, 1012): two certificate/badge views, dispatched over HTTP (no source-gate lock held at dispatch), persisted world.

* ``certificates/output_views.PublicShareCardView.get``  the link-preview card carries the certificate's event START as a date in the EVENT's own zone (New York): one microsecond before the next local midnight
  it is still the scenario day, from the midnight on it is the next day (UTC differs). The card handed to ``share_response`` is captured; everything else is the real view and a real certificate row.
* ``certificates/print_preview.BadgePreviewView.post``    the sample badge snapshot is stamped ``created_at = now`` and expires ``now + 5 elapsed minutes`` (captured at the renderer edge).
"""
import json
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

from django.http import HttpResponse
from django.urls import reverse
from rest_framework.test import APIClient

from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

SEED = Path(__file__).parents[1] / "events" / "programme" / "contracts" / "fixtures" / "template-seed-v2.json"


def _certificate(space, starts):
    from apps.events.certificates.models import EventCertificatePublicationPolicy
    from apps.events.models import Event, EventAttendanceCertificate, EventFeedbackResponse, EventFeedbackSurvey, EventRegistration
    event = Event.objects.create(makerspace=space, title="Share event", status="published", is_public=True, starts_at=starts, ends_at=starts + timedelta(hours=2),
                                 timezone_name="America/New_York")
    EventCertificatePublicationPolicy.objects.create(event=event, enabled=True)
    registration = EventRegistration.objects.create(event=event, name="Ada", email="ada@example.test", phone="1")
    survey = EventFeedbackSurvey.objects.create(event=event, title="S", questions=[{"id": "q1", "label": "R", "type": "number", "options": [], "required": True}])
    response = EventFeedbackResponse.objects.create(survey=survey, registration=registration, answers_snapshot="{}", certificate_requested=True)
    return EventAttendanceCertificate.objects.create(
        response=response, registration=registration, revision=1, recipient_name="Ada", event_title=event.title, event_starts_at=starts,
        event_ends_at=starts + timedelta(hours=2), issuer_name="Lab", object_key=f"certificates/{uuid4().hex}.pdf", public_verification_enabled=True, status="active", issued_at=starts)


def share_card(case, patch):
    from apps.makerspaces import website_serving
    from tests.events.ticketing_helpers import event_space
    end, cards = case.bounds[1], []
    space = event_space("r31-share-" + uuid4().hex[:8])
    patch.setattr(website_serving, "share_response", lambda card: cards.append(card) or HttpResponse("card"))
    for at in (end - EDGE, end, end + EDGE):
        certificate = _certificate(space, at)
        del cards[:]
        response = APIClient().get(reverse("events-programme-public-certificate-share-card", kwargs={"verification_id": certificate.serial}), HTTP_HOST="localhost")
        assert response.status_code == 200 and len(cards) == 1, (case.name, at, response.status_code)
        assert cards[0].date == (case.date + (timedelta(days=1) if at >= end else timedelta())).isoformat(), (case.name, at, cards[0].date)


def badge_preview(case, patch):
    from apps.events import badge_rendering
    from tests.events.collab_helpers import client_for, make_staff
    from tests.events.ticketing_helpers import event_space, open_event
    end, seen = case.bounds[1], []
    space = event_space("r31-badge-" + uuid4().hex[:8])
    event = open_event(space)
    client = client_for(make_staff(space, username="r31-badge-" + uuid4().hex[:6]))
    badge = json.loads(SEED.read_text())["badge_seed"]
    patch.setattr(badge_rendering, "render_credential_badges_pdf", lambda document, snapshots, resolver: seen.append(snapshots[0]) or b"%PDF-1.4")
    for at in (end - EDGE, end, end + EDGE):
        del seen[:]
        freeze(patch, at)
        response = client.post(reverse("events-programme-admin-badge-design-preview", kwargs={"pk": event.pk}),
                               {"document": badge["document"], "stock": badge["stock"]}, format="json")
        assert response.status_code == 200 and len(seen) == 1, (case.name, at, response.status_code, getattr(response, "data", None))
        assert (seen[0].created_at, seen[0].expires_at) == (at, at + timedelta(minutes=5)), (case.name, at)


CASES = {key("events.certificates.output_views", "PublicShareCardView.get"): share_card,
         key("events.certificates.print_preview", "BadgePreviewView.post"): badge_preview}
DATABASE_CASES = set(CASES)
