"""Website files the page does not own never hold back the unused files behind them (R31 S9). No database."""
from types import SimpleNamespace as Row

from django.db import transaction

from apps.events import models, services_core, services_website, website_asset_cleanup as cleanup, website_revisions


def test_files_of_another_owner_do_not_use_up_the_limit(monkeypatch):
    deleted = []
    files = [Row(pk=pk, size_bytes=1, object_key=str(pk), delete=lambda pk=pk: deleted.append(pk))
             for pk in range(1, 121)]
    found = Row(exclude=lambda **_k: Row(order_by=lambda _field: files))
    page = Row(pk=9, makerspace_id=1, makerspace=None, event_id=4, series_id=None, revision=2,
               assets=Row(filter=lambda **_k: found))
    one = Row(first=lambda: page)
    monkeypatch.setattr(cleanup, "EventPage", Row(objects=Row(
        filter=lambda **_k: one, select_for_update=lambda: Row(filter=lambda **_k: one))))
    monkeypatch.setattr(models, "Event", Row(objects=Row(only=lambda *_n: Row(filter=lambda **_k: one))))
    monkeypatch.setattr(services_core, "lock_event_parent", lambda *_a, **_k: one)
    monkeypatch.setattr("apps.tenant_migration.gate_runtime.assert_write_allowed", lambda _space: None)
    monkeypatch.setattr(website_revisions, "prune_history_locked", lambda _page, **_more: None)
    monkeypatch.setattr(website_revisions, "draft_asset_ids", lambda _page: ())
    monkeypatch.setattr(cleanup.website_assets, "owns", lambda key, *_a, **_k: int(key) > 60)
    monkeypatch.setattr(cleanup, "schedule", lambda asset: asset.pk)
    monkeypatch.setattr(transaction, "on_commit", lambda *_a, **_k: None)
    monkeypatch.setattr(services_website, "bump", lambda _page, *_rest: None)
    monkeypatch.setattr(cleanup, "record", lambda *_a, **_k: None)

    assert cleanup.collect_unattached.__wrapped__(9) == 50
    assert deleted == list(range(61, 111))
