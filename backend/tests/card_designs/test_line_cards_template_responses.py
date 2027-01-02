from types import SimpleNamespace

import pytest

from apps.card_designs import views_templates
from apps.card_designs.models import CardDesign
from apps.constants import PRIVATE_NO_STORE
from apps.events.models import Event
from tests.card_designs.test_canva_brand_kit_read_965 import _organiser, _url
from tests.l3_local.helpers import card_event, card_space, client


def test_private_template_detail_and_export_disallow_caching(monkeypatch):
    row = SimpleNamespace(pk=7)
    request = SimpleNamespace(user=object())
    monkeypatch.setattr(views_templates, "row_for", lambda user, pk: (object(), row))
    monkeypatch.setattr(views_templates.templates, "row_dict", lambda template, document=False: {"document": {}})
    monkeypatch.setattr(views_templates.templates_files, "export_file", lambda space, template: {"images": {}})
    for view in (views_templates.CardTemplateDetailView(), views_templates.CardTemplateExportView()):
        response = view.get(request, row.pk)
        assert response.status_code == 200
        assert response["Cache-Control"] == PRIVATE_NO_STORE


@pytest.mark.django_db
def test_brand_read_finds_an_organisers_design_beyond_the_latest_hundred():
    space = card_space("audit-brand-old-event", features=("events.id_cards",))
    event = card_event(space, "Managed event")
    actor = _organiser(space, event, "audit-brand-old-event")
    CardDesign.objects.create(makerspace=space, event=event, domain="event_card", document={})
    events = Event.objects.bulk_create([
        Event(makerspace=space, title=f"Unmanaged event {number}", starts_at=event.starts_at, ends_at=event.ends_at)
        for number in range(100)
    ])
    CardDesign.objects.bulk_create([
        CardDesign(makerspace=space, event=other, domain="event_card", document={}) for other in events
    ])
    response = client(actor).get(_url(space))
    assert response.status_code == 200
