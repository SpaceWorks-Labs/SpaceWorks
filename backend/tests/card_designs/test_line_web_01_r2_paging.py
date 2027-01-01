"""line-web-01-r2 F1-F3: the Card Studio lists answer the standard page when asked (`?page=N`), keep the legacy bare list
for older clients, and "Preview as" searches every holder in SQL inside the design's own authority."""
import uuid

import pytest
from django.db.models import Q
from django.urls import reverse

from apps.card_designs import holder_samples, resolution
from apps.card_designs.models import CardDesignAsset, CardTemplate
from apps.card_designs.views_templates import _GalleryRows
from apps.makerspaces.models import MemberCard
from tests.l3_local.helpers import card_space, client, issue, manager, member


def _asset(space):
    asset_id = uuid.uuid4()
    return CardDesignAsset.objects.create(asset_id=asset_id, makerspace=space, kind="image", ready=True, size_bytes=10,
                                          object_key=f"card-assets/{space.pk}/{asset_id.hex}", content_type="image/png",
                                          width_px=10, height_px=10, mean_colour="#336699")


def _design(space, actor):
    design, _created = resolution.get_or_create(space, "member_cards", actor=actor)
    return design


@pytest.mark.django_db
def test_the_asset_library_pages_all_thirty_assets_and_keeps_the_legacy_list():
    space = card_space("lw01-lib")
    sm = manager(space)
    design = _design(space, sm)
    for _ in range(30):
        _asset(space)
    url = reverse("admin-card-design-asset-library", args=[design.pk])
    first = client(sm).get(url, {"page": 1}).json()
    assert first["count"] == 30 and first["next"] and first["previous"] is None and len(first["results"]) == 24
    second = client(sm).get(url, {"page": 2}).json()
    assert len(second["results"]) == 6 and second["next"] is None
    assert {row["asset_id"] for row in first["results"] + second["results"]} == {
        str(value) for value in CardDesignAsset.objects.filter(makerspace=space).values_list("asset_id", flat=True)}
    assert isinstance(client(sm).get(url).json(), list)  # no page: today's bare array


@pytest.mark.django_db
def test_preview_as_finds_the_oldest_of_forty_holders_by_search_and_never_another_spaces():
    space, other = card_space("lw01-hold"), card_space("lw01-hold-b")
    sm = manager(space)
    for index in range(40):
        issue(space, member(space, f"holder{index:02d}")[1], sm)
    issue(other, member(other, "holder00")[1], manager(other))
    design = _design(space, sm)
    url = reverse("admin-card-design-holders", args=[design.pk])
    api = client(sm)
    oldest = MemberCard.objects.filter(makerspace=space).order_by("pk").first()
    assert oldest.pk not in {row["id"] for row in api.get(url).json()}  # legacy: the 30 newest only
    body = api.get(url, {"page": 1, "q": "holder00"}).json()
    assert body["count"] == 1 and body["truncated"] is False
    assert [row["id"] for row in body["results"]] == [oldest.pk]  # never the other space's holder00
    everyone = api.get(url, {"page": 2}).json()
    assert everyone["count"] == 40 and len(everyone["results"]) == 16
    assert api.get(url, {"q": "x" * 101}).status_code == 400


@pytest.mark.django_db
def test_the_template_gallery_pages_saved_templates_after_the_builtins():
    space = card_space("lw01-tpl")
    sm = manager(space)
    design = _design(space, sm)
    for index in range(30):
        CardTemplate.objects.create(makerspace=space, name=f"T{index:02d}", kind="card", stock=design.document["stock"],
                                    document=design.document)
    url = reverse("admin-card-templates", kwargs={"makerspace_id": space.pk})
    first = client(sm).get(url, {"source": "space", "page": 1}).json()
    assert first["count"] == 30 and first["next"] and len(first["results"]) == 24
    assert all(row["source"] == "space" and "document" not in row for row in first["results"])
    assert [row["name"] for row in first["results"]][:2] == ["T00", "T01"]
    assert len(client(sm).get(url, {"source": "space", "page": 2}).json()["results"]) == 6
    assert isinstance(client(sm).get(url, {"source": "space"}).json(), list)


class _Saved:
    """A stand-in queryset: the gallery reads `count()` and one slice per page."""

    def __init__(self, rows):
        self.rows, self.slices = rows, []

    def count(self):
        return len(self.rows)

    def __getitem__(self, window):
        self.slices.append((window.start, window.stop))
        return self.rows[window]


def test_gallery_rows_slice_builtins_then_saved_templates_lazily(monkeypatch):
    monkeypatch.setattr("apps.card_designs.templates.row_dict", lambda row, **_more: {"id": row})
    saved = _Saved([1, 2, 3])
    rows = _GalleryRows([{"id": "builtin:a"}, {"id": "builtin:b"}], saved)
    assert len(rows) == 5
    assert rows[0:3] == [{"id": "builtin:a"}, {"id": "builtin:b"}, {"id": 1}]
    assert rows[3:5] == [{"id": 2}, {"id": 3}]
    assert saved.slices == [(0, 1), (1, 3)]
    assert _GalleryRows([{"id": "x"}], None)[0:24] == [{"id": "x"}]


class _Rows:
    def __init__(self):
        self.filters = []

    def filter(self, query):
        self.filters.append(query)
        return self

    def none(self):
        return "none"


def _names(query):
    return {child[0] for child in query.children if isinstance(child, tuple)}


def test_search_matches_names_only_for_a_viewer_who_may_read_them():
    rows = holder_samples._search("member_card", _Rows(), "Ann", names=True)
    assert "membership__user__display_name__icontains" in _names(rows.filters[0])
    masked = holder_samples._search("member_card", _Rows(), "Ann", names=False)
    assert not any("membership__user" in name for name in _names(masked.filters[0]))
    assert _names(masked.filters[0]) == {"number_text__icontains"}
    # A ticket searched by a name the masked viewer may not read matches nothing rather than everything.
    assert holder_samples._search(holder_samples.TICKET_KIND, _Rows(), "Ann", names=False) == "none"
    number = holder_samples._search("event_card", _Rows(), "EV-4-17", names=False)
    assert number.filters[0] == Q(registration_id=17)
    untouched = _Rows()
    assert holder_samples._search("member_card", untouched, "  ", names=True) is untouched and not untouched.filters


def test_the_three_lists_document_the_page_and_its_envelope():
    from drf_spectacular.generators import SchemaGenerator
    schema = SchemaGenerator().get_schema(request=None, public=True)
    for path, component in (("/api/v1/admin/card-designs/{id}/asset-library", "CardLibraryAssetPage"),
                            ("/api/v1/admin/card-designs/{id}/holders", "CardHolderSamplePage"),
                            ("/api/v1/admin/makerspaces/{makerspace_id}/card-templates", "TemplateRowPage")):
        entry = schema["paths"][path]["get"]
        assert "page" in {parameter["name"] for parameter in entry["parameters"]}
        assert entry["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith(component)
        assert {"count", "next", "previous", "results"} <= set(schema["components"]["schemas"][component]["properties"])
    assert "truncated" in schema["components"]["schemas"]["CardHolderSamplePage"]["properties"]
