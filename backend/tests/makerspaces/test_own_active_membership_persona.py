"""persona-fx-membership F8, without a database: the narrow gate needs the module only; the notice names a pending ask."""
from datetime import timedelta
from types import SimpleNamespace

from django.utils import timezone

from apps.makerspaces import membership_renewal_conditions as conditions, self_service_access as access


def test_the_narrow_gate_asks_for_the_module_and_no_feature(monkeypatch):
    asked = []
    membership = SimpleNamespace(makerspace="space")
    monkeypatch.setattr(access, "require_member_account", lambda user: None)
    monkeypatch.setattr(access.rbac, "scope_by_makerspace", lambda user, rows: SimpleNamespace(select_related=lambda *a: rows))
    monkeypatch.setattr(access, "get_object_or_404", lambda rows, **filters: asked.append(filters["status"]) or membership)
    monkeypatch.setattr(access, "require_module", lambda space, key: asked.append(key))
    monkeypatch.setattr(access, "require_feature", lambda space, key: asked.append(key))
    user = SimpleNamespace(is_active=True, access_status="active", is_walk_in=False, is_tenant_dump_stub=False)
    assert access.own_active_membership(user, 1) is membership
    assert asked == ["active", "membership"]
    asked.clear()
    access.own_membership(user, 1)
    assert asked == ["active", "membership", "member_accounts", "membership.self_service"]


def test_a_pending_ask_is_noticed_only_near_the_end(monkeypatch):
    now = timezone.now()
    plan = SimpleNamespace(renewal_reask_answers=True, renewal_reask_photo=False, renewal_open_days=7)
    term = SimpleNamespace(renewal_reasked_at=None, plan=plan, ends_at=now + timedelta(days=10))
    monkeypatch.setattr(conditions, "current_term", lambda membership: term)
    assert conditions.reask_pending(None, now)
    term.ends_at = now + timedelta(days=200)
    assert not conditions.reask_pending(None, now)
    term.ends_at, term.renewal_reasked_at = now, now
    assert not conditions.reask_pending(None, now)
