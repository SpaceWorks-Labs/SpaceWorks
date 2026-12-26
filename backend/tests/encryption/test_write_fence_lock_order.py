"""Reopening every fence takes the tenant fences before the space rows (lock hierarchy level 0 before level 2)."""
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock
from uuid import uuid4

from apps.encryption import write_fence


def test_reopen_takes_every_tenant_fence_before_the_space_rows(monkeypatch):
    taken = []
    monkeypatch.setattr(write_fence, "transaction", SimpleNamespace(atomic=nullcontext))
    monkeypatch.setattr(write_fence, "connection", MagicMock())
    monkeypatch.setattr(write_fence, "_execute_lock", lambda cursor, function, namespace, key: taken.append((namespace, key)))
    monkeypatch.setattr(write_fence, "lock_makerspaces", lambda ids, **kwargs: taken.append(("rows", list(ids))))
    monkeypatch.setattr(write_fence, "record", Mock())
    monkeypatch.setattr(write_fence, "User", Mock())
    operation = uuid4()
    fence = lambda pk: Mock(state="closed", operation_id=operation, makerspace_id=pk, State=SimpleNamespace(CLOSED="closed", OPEN="open"))
    everywhere = Mock()
    everywhere.select_for_update.return_value.get.return_value = fence(None)
    monkeypatch.setattr(write_fence, "PiiGlobalWriteFence", SimpleNamespace(objects=everywhere))
    per_space = Mock()
    rows = per_space.filter.return_value
    rows.order_by.return_value.values_list.return_value = [1, 2]
    rows.select_for_update.return_value.order_by.return_value = [fence(1), fence(2)]
    monkeypatch.setattr(write_fence, "PiiMakerspaceWriteFence", SimpleNamespace(objects=per_space))

    write_fence.reopen(operation, actor_id=5)

    assert taken == [(write_fence.GLOBAL_LOCK_NAMESPACE, 0), (write_fence.TENANT_LOCK_NAMESPACE, 1),
                     (write_fence.TENANT_LOCK_NAMESPACE, 2), ("rows", [1, 2])]
