"""CERT-STUDIO (decision 998): certificates reuse the card engine, front only. The Canva-class keys validate on a
certificate document, back keys are refused at the write boundaries, existing certificates render byte-identically,
and the studio's "preview with a real recipient" values come from the same authority as the sample render."""
import copy

import pytest
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.card_designs.layout import normalize_document
from apps.card_designs.layout_certificate import require_front_only
from apps.card_designs.print_export import render_print_pdf
from apps.card_designs.rendering import RenderContext
from apps.events.certificates.signatory_commands import save_signatory
from apps.events.services_certificate_templates import save_template
from tests.events.checkin_helpers import make_member, make_staff, register
from tests.idcards_best.certs.helpers import ended_event

from .helpers import certificate, layer, signature

pytestmark = pytest.mark.django_db(transaction=True)


def _design_world(slug):
    space, event = ended_event(slug)
    space.enabled_features = [*space.enabled_features, "events.certificate_designer"]
    space.save(update_fields=("enabled_features",))
    return space, event, make_staff(space)


def _pdf(document, context):
    """The deterministic (invariant) page the issued certificate prints: the card engine's exporter at no bleed."""
    return render_print_pdf(document, context, sides=("front",), bleed_mm=0, crop_marks=False, title="Certificate")


def canva_certificate():
    """One certificate using the card engine's newer keys on the kinds a certificate shares with a card."""
    return certificate([
        layer("shape", 0, 0, 297, 210, shape="rect", fill="#FFF4E8", pattern={"kind": "dots", "scale_mm": 6, "colour": "#E6D5C0"}),
        layer("text", 20, 40, 257, 24, text="{{recipient}}", font_size_pt=30, text_case="title"),
        layer("text", 20, 70, 257, 20, text="{{event}}", font_size_pt=18, hollow=True, curve_deg=20),
        layer("shape", 20, 100, 257, 1, shape="line", stroke="#142C2A", stroke_mm=0.4, dash="dashed", arrow="end"),
        layer("shape", 130, 120, 20, 20, shape="circle", fill="#006E63"),
    ])


def test_a_certificate_accepts_the_card_engines_canva_keys():
    clean = normalize_document(canva_certificate(), check_contrast=False)
    rows = clean["front"]["layers"]
    assert clean["kind"] == "certificate"
    assert rows[0]["pattern"]["kind"] == "dots"
    assert rows[1]["text_case"] == "title"
    assert rows[2]["hollow"] is True and rows[2]["curve_deg"] == 20
    assert rows[3]["dash"] == "dashed" and rows[3]["arrow"] == "end"


def test_a_certificate_keeps_its_side_pattern():
    doc = canva_certificate()
    doc["front"]["pattern"] = {"kind": "lines", "scale_mm": 8, "colour": "#EEEEEE"}
    assert normalize_document(doc, check_contrast=False)["front"]["pattern"]["kind"] == "lines"


@pytest.mark.parametrize("back", [
    {"layers": [layer("text", 5, 5, 40, 10, text="Back")]},
    {"overlay": {"kind": "colour", "colour": "#000000", "opacity_pct": 20}},
    {"pattern": {"kind": "dots", "scale_mm": 6, "colour": "#EEEEEE"}},
    {"groups": [{"id": "g", "name": "G"}]},
])
def test_back_keys_are_refused_on_a_certificate(back):
    with pytest.raises(ValidationError):
        require_front_only({**canva_certificate(), "back": back})


def test_back_enabled_is_refused_and_an_empty_back_is_fine():
    with pytest.raises(ValidationError):
        require_front_only({**canva_certificate(), "back_enabled": True})
    require_front_only(canva_certificate())
    require_front_only({**canva_certificate(), "back": {"background": {"kind": "colour", "colour": "#000000"}, "layers": []}})


def test_saving_a_certificate_design_refuses_a_back():
    _space, event, staff = _design_world("cert-studio-front-only")
    save_signatory(event, actor=staff, slot=1, name="Dr Director", title="Director")
    base = certificate([layer("text", 20, 60, 200, 20, text="{{recipient}}", font_size_pt=24), signature(1, x=200, y=150, w=70, h=40)])
    with pytest.raises(ValidationError):
        save_template(event, actor=staff, parameters={**base, "back": {"layers": [layer("text", 5, 5, 40, 10, text="Back")]}})
    with pytest.raises(ValidationError):
        save_template(event, actor=staff, parameters={**base, "back_enabled": True})
    assert save_template(event, actor=staff, parameters=base).parameters["kind"] == "certificate"


def test_the_canva_certificate_renders_the_same_bytes_twice():
    doc = normalize_document(canva_certificate(), check_contrast=False)
    context = RenderContext(values={"recipient": "Grace Hopper", "event": "Spring Open"}, preview=True)
    first = _pdf(doc, context)
    assert first.startswith(b"%PDF") and _pdf(copy.deepcopy(doc), context) == first


def test_renormalising_a_certificate_changes_nothing_it_prints():
    """The existing-certificate regression: an already-normal certificate is a fixed point of the validator."""
    doc = normalize_document(certificate([layer("text", 20, 40, 200, 20, text="{{recipient}}")]), check_contrast=False)
    again = normalize_document(doc, check_contrast=False)
    context = RenderContext(values={"recipient": "Ada"}, preview=True)
    assert again == doc and _pdf(again, context) == _pdf(doc, context)


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def _planned(client, event, name):
    plan = client.post(f"/api/v1/admin/events/{event.pk}/certificates/issue-plan/", {"groups": ["attendance"]}, format="json")
    row = next(item for item in plan.data["recipients"] if item["name"] == name)
    return {key: row[key] for key in ("subject_kind", "subject_id", "kind", "award_id", "result_revision_id")}


def test_recipient_values_are_the_planned_recipients_printed_tags_only():
    space, event = ended_event("cert-studio-values")
    staff = make_staff(space)
    register(event, make_member(space, "cs-a", display_name="Grace Hopper"), status="attended")
    client = _client(staff)
    subject = _planned(client, event, "Grace Hopper")
    response = client.post(f"/api/v1/admin/events/{event.pk}/certificates/issue-plan/values/", subject, format="json")
    assert response.status_code == 200, response.content
    values = response.data["values"]
    assert values["recipient"] == "Grace Hopper" and values["first_name"] == "Grace" and values["last_name"] == "Hopper"
    assert values["event"] == event.title and values["kind"]
    assert set(values) == {"recipient", "first_name", "last_name", "event", "event_date", "issue_date", "organisation", "role",
                           "kind", "award", "place", "hours", "achievement"}  # no serial, contact or id leaves this route


def test_recipient_values_refuse_outsiders_and_unknown_subjects():
    space, event = ended_event("cert-studio-values-scope")
    staff = make_staff(space)
    register(event, make_member(space, "cs-b", display_name="Ada Lovelace"), status="attended")
    subject = _planned(_client(staff), event, "Ada Lovelace")
    url = f"/api/v1/admin/events/{event.pk}/certificates/issue-plan/values/"
    assert _client(make_member(space, "cs-plain")).post(url, subject, format="json").status_code in (403, 404)
    other_space, _other_event = ended_event("cert-studio-values-other")
    assert _client(make_staff(other_space)).post(url, subject, format="json").status_code in (403, 404)
    assert _client(staff).post(url, {**subject, "subject_id": 999999}, format="json").status_code == 404
    assert _client(staff).post(url, {**subject, "extra": 1}, format="json").status_code == 400


def test_the_issue_date_value_uses_the_spaces_own_clock():
    from django.utils import timezone

    from apps.events.certificates.merge import issue_date_label
    space, event = ended_event("cert-studio-tz")
    staff = make_staff(space)
    register(event, make_member(space, "cs-c", display_name="Tz Person"), status="attended")
    client = _client(staff)
    values = client.post(f"/api/v1/admin/events/{event.pk}/certificates/issue-plan/values/", _planned(client, event, "Tz Person"),
                         format="json").data["values"]
    assert values["issue_date"] == issue_date_label(space, timezone.now())


def _draft():
    return certificate([layer("text", 20, 60, 200, 20, text="{{recipient}} - {{event}}", font_size_pt=24),
                        signature(1, x=200, y=150, w=70, h=40)])


def _preview(client, event, **extra):
    return client.post(f"/api/v1/admin/events/{event.pk}/certificate-template/preview.pdf",
                       {"parameters": _draft(), **extra}, format="json")


def test_the_draft_preview_exports_print_ready_pdf_and_png_from_the_same_page():
    from io import BytesIO

    from PIL import Image
    _space, event, staff = _design_world("cert-studio-export")
    client = _client(staff)
    plain = _preview(client, event)
    assert plain.status_code == 200 and plain["Content-Type"] == "application/pdf"
    marked = _preview(client, event, bleed_mm=3, crop_marks=True)
    assert marked.status_code == 200 and marked["Content-Type"] == "application/pdf"
    assert b"/TrimBox" in marked.content and b"/BleedBox" in marked.content and marked.content != plain.content
    png = _preview(client, event, format="png", bleed_mm=3)
    assert png.status_code == 200 and png["Content-Type"] == "image/png"
    width, height = Image.open(BytesIO(png.content)).size
    assert width > height > 2000  # A4 landscape plus bleed at 300 dpi
    assert _preview(client, event, bleed_mm=9).status_code == 400
    assert _preview(client, event, format="tiff").status_code == 400


def test_the_draft_preview_draws_a_planned_recipient_inside_the_event_only():
    space, event, staff = _design_world("cert-studio-recipient")
    register(event, make_member(space, "cs-d", display_name="Grace Hopper"), status="attended")
    client = _client(staff)
    subject = _planned(client, event, "Grace Hopper")
    real = _preview(client, event, recipient=subject)
    assert real.status_code == 200 and real.content.startswith(b"%PDF")
    assert _preview(client, event, recipient={**subject, "subject_id": 999999}).status_code == 404
    other_space, other_event, other_staff = _design_world("cert-studio-recipient-other")
    assert _preview(_client(other_staff), other_event, recipient=subject).status_code in (403, 404)


def test_the_design_read_lists_revisions_and_reads_one_earlier_revision():
    _space, event, staff = _design_world("cert-studio-history")
    save_signatory(event, actor=staff, slot=1, name="Dr Director", title="Director")
    first = save_template(event, actor=staff, parameters=_draft())
    second_doc = _draft()
    second_doc["front"]["layers"][0]["text"] = "Second {{recipient}}"
    second = save_template(event, actor=staff, parameters=second_doc)
    client = _client(staff)
    url = f"/api/v1/admin/events/{event.pk}/certificate-template/"
    current = client.get(url)
    assert current.status_code == 200 and [row["id"] for row in current.data["revisions"]] == [second.pk, first.pk]
    older = client.get(url, {"revision": first.pk})
    assert older.status_code == 200 and older.data["id"] == first.pk
    assert older.data["parameters"]["front"]["layers"][0]["text"] == "{{recipient}} - {{event}}"
    assert client.get(url, {"revision": 999999}).status_code == 404
    assert client.get(url, {"revision": "x"}).status_code == 400
    assert client.get(url, {"kind": "winner", "revision": first.pk}).data["id"] == first.pk  # no own winner design: the default's
