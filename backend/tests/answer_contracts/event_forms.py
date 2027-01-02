"""Builds, without a database, the event answers whose fixtures the web tests import."""
from datetime import datetime, timedelta, timezone
from uuid import UUID

from apps.events.models import Event
from apps.events.serializers_collaborators import CollaborativeEventSerializer
from apps.forms_schema.validation import validate_form_schema
from apps.makerspaces.models import Makerspace
from apps.payments.models import MakerspacePaymentSettings

START = datetime(2036, 11, 1, 10, tzinfo=timezone.utc)
FORM = {
    "schema_version": 2, "form_id": "registration-4", "revision": 2,
    "questions": [
        {"id": "team", "type": "short_text", "label": "Team name", "required": True, "printable": True},
        {"id": "track", "type": "single_choice", "label": "Track", "required": True, "printable": True,
         "options": [{"id": "hw", "label": "Hardware"}, {"id": "sw", "label": "Software"}]},
        {"id": "board", "type": "short_text", "label": "Which board?", "required": True,
         "show_if": {"field_id": "track", "op": "eq", "value": "hw"}},
        {"id": "school", "type": "short_text", "label": "School", "required": False, "profile_field_key": "institution"},
        {"id": "allergy", "type": "short_text", "label": "Allergies", "required": False, "sensitive": True},
    ],
}
AGE = {"id": "age", "type": "age_at_event", "label": "Age at the event", "required": True}


def stored_forms():
    """What `Event.custom_form` holds after staff save each form."""
    return {"form": validate_form_schema(FORM),
            "form_with_age": validate_form_schema({**FORM, "questions": [*FORM["questions"], AGE]})}


def event(form):
    space = Makerspace(pk=9, name="Host Lab", slug="host-lab", enabled_modules=["events"], enabled_features=[])
    space._state.fields_cache["payment_settings"] = MakerspacePaymentSettings(makerspace=space, default_currency="inr")
    row = Event(pk=4, makerspace=space, title="Partner workshop", starts_at=START, ends_at=START + timedelta(hours=2),
                timezone_name="UTC", status=Event.Status.PUBLISHED, custom_form=form, capacity=0,
                public_token=UUID(int=4), location="Lab")
    row.confirmed_count, row.public_ticket_rows = 3, []
    row._prefetched_objects_cache = {"organizers": []}
    return row


def collaborative_event(form):
    row = event(form)
    return CollaborativeEventSerializer(row, context={
        "active_host_waivers": {}, "my_registration_statuses": {}, "consent_repair_event_ids": set(),
        "organization_audience_projection": {(row._meta.label, row.pk): {
            "participating_organizations": [], "audience_label": None}},
        "event_feature_flags": {9: {"events.ticket_types": False, "events.promo_codes": False}},
        "ticket_membership_ids": set(),
    }).data
