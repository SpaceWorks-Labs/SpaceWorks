import hashlib
from types import SimpleNamespace

import pytest

from apps.card_designs import designs, font_store
from apps.card_designs.models import CardDesignApproval, CardFont
from tests.card_designs.flow_cd_world import build, override, send


def test_concurrent_font_cache_imports_use_independent_temp_files(monkeypatch, tmp_path):
    data = b"vendored font"
    font = SimpleNamespace(sha256=hashlib.sha256(data).hexdigest(), font_key="card-fonts/example.ttf")
    monkeypatch.setattr(font_store, "bundled_path", lambda *args: None)
    monkeypatch.setattr(font_store, "cache_dir", lambda: tmp_path)
    monkeypatch.setattr(CardFont.objects, "filter", lambda **kwargs: SimpleNamespace(first=lambda: font))
    monkeypatch.setattr("apps.card_designs.storage.read_optional", lambda key, *_rest: data)
    replace = font_store.os.replace

    def overlapping_replace(source, target):
        monkeypatch.setattr(font_store.os, "replace", replace)
        assert font_store.local_path("Example", 400).read_bytes() == data
        replace(source, target)

    monkeypatch.setattr(font_store.os, "replace", overlapping_replace)
    assert font_store.local_path("Example", 400).read_bytes() == data
    assert len(list(tmp_path.iterdir())) == 1


@pytest.mark.django_db
def test_restoring_the_current_revision_still_checks_the_expected_revision():
    world = build("card-restore-stale")
    design = override(world)
    design = designs.save(world.sm, design, design.document, expected_revision=design.revision, name="Renamed")
    response = send(world.sm, "admin-card-design-restore", {"pk": design.pk, "revision": design.revision},
                    {"revision": design.revision - 1})
    assert (response.status_code, response.data["revision"].code) == (409, "card_design_conflict")


@pytest.mark.django_db
def test_restoring_identical_content_from_an_older_revision_records_a_new_revision():
    world = build("card-restore-identical")
    design = override(world)
    first_revision = design.revision
    design = designs.save(world.sm, design, design.document, expected_revision=first_revision, name="Renamed")
    response = send(world.sm, "admin-card-design-restore", {"pk": design.pk, "revision": first_revision},
                    {"revision": design.revision})
    assert response.status_code == 200
    assert response.json()["revision"] == design.revision + 1


@pytest.mark.django_db
def test_history_displays_the_latest_decision_when_a_revision_was_resubmitted():
    world = build("card-history-review")
    design = override(world)
    CardDesignApproval.objects.create(design=design, revision=design.revision, decision="rejected")
    CardDesignApproval.objects.create(design=design, revision=design.revision, decision="approved")
    from apps.card_designs.history import revisions
    _rows, approvals = revisions(design)
    assert approvals == {design.revision: "approved"}
