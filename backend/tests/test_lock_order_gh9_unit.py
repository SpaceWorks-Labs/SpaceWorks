"""Two faults the full run showed: a POST to a product's history page, and a milestone job's lock order."""
from contextlib import nullcontext
from types import SimpleNamespace

from apps.inventory import admin_forms
from apps.machines import service_queue_notices as notices


def test_a_post_to_the_history_page_takes_no_lock(monkeypatch):
    product = SimpleNamespace(pk=1, makerspace_id=2, _state=SimpleNamespace(db="default"))

    class Base:
        def get_object(self, request, object_id, from_field=None):
            return product

    class Admin(admin_forms.InventoryProductAdminGuards, Base):
        pass

    monkeypatch.setattr(admin_forms.transaction, "get_connection", lambda _: SimpleNamespace(in_atomic_block=False))
    monkeypatch.setattr(admin_forms, "lock_makerspace", lambda *a, **k: (_ for _ in ()).throw(AssertionError("lock")))
    assert Admin().get_object(SimpleNamespace(method="POST"), "1") is product


def test_a_milestone_takes_the_space_before_it_writes_the_request(monkeypatch):
    order = []
    monkeypatch.setattr(notices.transaction, "atomic", nullcontext)
    monkeypatch.setattr(notices, "lock_makerspaces", lambda ids, **kw: order.append(("space", ids, kw["for_pii"])))
    rows = SimpleNamespace(filter=lambda **_: SimpleNamespace(update=lambda **__: order.append("write") or 0))
    monkeypatch.setattr(notices, "MachineServiceRequest", SimpleNamespace(objects=rows))
    notices.reserve_milestone.__wrapped__.__wrapped__(SimpleNamespace(pk=1, makerspace_id=5), "completed", initiator="x")
    assert order == [("space", (5,), True), "write"]
