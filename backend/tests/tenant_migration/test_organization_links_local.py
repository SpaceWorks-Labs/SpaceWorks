"""Decision 2374 (backend-B08 r4): a link to an organization never stops an import. No database."""
import json
from types import SimpleNamespace

from apps.events.contributions.models_roles import EventSponsor
from apps.tenant_migration import organization_links
from apps.tenant_migration.import_report_lines import report_lines
from apps.tenant_migration.missing_pictures import MEMBER, left_out_count
from apps.tenant_migration.row_dispositions import row_disposition
from apps.tenant_migration.semantic_remap import remap_semantic_references
from apps.tenant_migration.serializers import PendingClosureSerializer


class Archive:
    def __init__(self, **tables):
        self.tables = {label.replace("__", "."): rows for label, rows in tables.items()}

    def rows(self, label):
        return iter(self.tables.get(label, ()))


def _archive():
    return Archive(
        id_programmes__IdProgramme=[{"id": "1", "organization_id": "4"}],
        id_programmes__IdProgrammeCard=[{"id": "7", "programme_id": "1"}],
        card_designs__CardPhotoRequest=[{"id": "8", "programme_card_id": "7"},
                                        {"id": "9", "programme_card_id": None}],
        makerspaces__PublicHandle=[{"id": "2", "organization_id": "4"}, {"id": "3", "organization_id": None}],
        payments__Sponsor=[{"id": "5", "organization_id": "4", "name": "Acme"}],
        events__EventSponsor=[{"id": "6", "organization_id": None, "label": "Local"}],
    )


def test_rows_that_need_the_organization_are_left_out_with_what_points_at_them():
    gone = organization_links.left_out(_archive())
    assert gone == {"id_programmes.IdProgramme": {"1"}, "id_programmes.IdProgrammeCard": {"7"},
                    "card_designs.CardPhotoRequest": {"8"}, "makerspaces.PublicHandle": {"2"}}
    references = SimpleNamespace(left_out=gone, get=lambda *a: None)
    assert row_disposition("makerspaces.PublicHandle", {"id": "2"}, references) == "drop"
    assert row_disposition("makerspaces.PublicHandle", {"id": "3"}, references) == "insert"


def test_an_optional_link_is_emptied_and_the_row_is_named():
    values = {"organization_id": "4", "label": "Acme"}
    organization_links.clear(EventSponsor, values)
    assert values == {"organization_id": None, "label": "Acme"}
    archive = _archive()
    report = organization_links.report(archive, organization_links.left_out(archive))
    assert report["cleared"] == [{"record": "payments.Sponsor", "id": "5", "name": "Acme"}]
    assert {"record": "makerspaces.PublicHandle", "count": 1} in report["left_out"]
    lines = list(report_lines({"organization_links": report}))
    assert "payments.Sponsor 5 (Acme) pointed to an organization on the old server; choose one here." in lines
    assert "Left out because they belong to an organization: 1 of makerspaces.PublicHandle." in lines


# backend-B08 r5 F4
def test_the_report_tells_how_many_pictures_were_left_out(tmp_path):
    assert left_out_count(tmp_path) == 0
    (tmp_path / "objects").mkdir()
    (tmp_path / MEMBER).write_text(json.dumps([{"key": "a"}, {"key": "b"}]), encoding="utf-8")
    assert left_out_count(tmp_path) == 2
    assert list(report_lines({"pictures_left_out": 2})) == [
        "2 profile pictures changed during the move and were left out."]


def test_the_export_screen_is_told_how_many_records_point_to_an_organization():
    closure = {"digest": "a" * 64, "identities": [], "organization_linked_records": 3}
    assert PendingClosureSerializer(closure).data["organization_linked_records"] == 3


class NoMapping:
    def lookup(self, model, source_pk):
        raise AssertionError(f"looked up {model._meta.label} {source_pk}, which gets no row here")


def test_the_history_of_a_left_out_record_keeps_its_old_number_as_text():
    references = SimpleNamespace(
        left_out={"id_programmes.IdProgramme": {"1"}}, get=lambda *a: None, unresolved_audit_meta_ids=0,
        absent_references=set())
    source = {"id": "30", "actor_id": "2", "action": "id_programme.created", "meta": {},
              "target_type": "id_programmes.idprogramme", "target_id": "1"}
    row = dict(source, meta={})
    remap_semantic_references("audit.AuditLog", source, row, NoMapping(), references)
    assert row["target_id"] == ""
    assert row["meta"]["source_target_provenance"]["model"] == "id_programmes.IdProgramme"
    assert row["meta"]["source_target_provenance"]["id"].endswith("1")
