"""Public numbers and places of a page stay off after a move until staff of the new server turn them on."""
import pytest
from django.apps import apps

from apps.tenant_migration.tenant_dump_raw import sanitize_record
from tests.tenant_migration.dump_row_helpers import raw_row


@pytest.mark.parametrize("label,name", [("makerspaces.MakerspacePublicPageRevision", "document"),
                                        ("events.EventPage", "editorial_document"), ("events.EventPageRevision", "document")])
def test_page_disclosures(label, name):
    page = {"sections": [{"type": "stats", "payload": {"publish_public_member_count": True}},
                         {"type": "location", "payload": {"enabled_publicly": True}},
                         {"type": "about", "payload": {"markdown": "Kept"}}]}
    document = {"editorial_document": page} if label == "events.EventPageRevision" else page
    values = sanitize_record(apps.get_model(label), raw_row(label, **{name: document})).values[name]
    sections = (values["editorial_document"] if label == "events.EventPageRevision" else values)["sections"]
    assert [section["payload"] for section in sections] == [
        {"publish_public_member_count": False}, {"enabled_publicly": False}, {"markdown": "Kept"}]
    assert page["sections"][0]["payload"]["publish_public_member_count"] is True  # the captured row is not touched
