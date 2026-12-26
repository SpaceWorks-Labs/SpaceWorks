"""backend-B17 r7 F1: the restore says that an organisation's shared card design is left as it is today."""
from types import SimpleNamespace
from unittest.mock import MagicMock

from apps.backup import space_restore_apply
from apps.backup import space_restore_org_cards as org_cards
from apps.backup import space_restore_preview as preview


def test_the_preview_names_a_shared_design_the_backup_holds(monkeypatch):
    rows = [{"pk": 1, "fields": {"organization": 8, "name": "Guild card"}},
            {"pk": 2, "fields": {"organization": None, "name": "Own card"}}]
    archive = MagicMock(makerspace_id=5, manifest={})
    archive.file_rows.return_value = rows
    archive.replaced_labels.return_value = ()
    designs, organizations = MagicMock(), MagicMock()
    designs._base_manager.filter.return_value.values_list.return_value = []  # the live design is gone from here
    organizations.filter.return_value.values_list.return_value = [(8, "Guild")]
    monkeypatch.setattr(org_cards, "CardDesign", designs)
    monkeypatch.setattr(org_cards.Organization, "objects", organizations)
    planned = SimpleNamespace(skipped={}, refused=[], cleared={}, counts=dict,
                              stale=SimpleNamespace(explained=set(), report=dict))
    outcome = SimpleNamespace(blocked=[], deleted={}, nulled={}, summary=lambda: {"blocking": []})
    for name, value in {
        "required_versions": None, "planned_skips": planned, "resolve": outcome, "_accounts": {},
        "rows_after_restore_point": [], "money_kept": [], "payments_without_subject": {}, "variants_unlinked": [],
        "shop_sales_reapplied": [], "shop_counts_to_check": [], "preview_change": [], "rows_not_in_backup": [], "_objects": {},
    }.items():
        monkeypatch.setattr(preview, name, lambda *_, _value=value, **__: _value)
    monkeypatch.setattr(space_restore_apply, "restore_order", lambda _archive: [])
    monkeypatch.setattr(space_restore_apply, "staff_without_restored_membership", lambda *_: [])

    result = preview.compute_preview(SimpleNamespace(pk=5), archive)

    assert result["shared_card_designs_kept"] == [{"name": "Guild card", "organization": "Guild"}]
