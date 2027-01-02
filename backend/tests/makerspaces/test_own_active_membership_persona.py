"""persona-fx-membership F8, without a database: the narrow gate needs the module only; the notice names a pending ask."""
from datetime import timedelta
from types import SimpleNamespace

from django.utils import timezone

from apps.makerspaces import membership_renewal_conditions as conditions, self_service_access as access


def test_the_narrow_gate_asks_for_the_module_and_no_feature(monkeypatch):
    asked = []
    membership = SimpleNamespace(makerspace="space")
    monkeypatch.setattr(access, "require_member_account", lambda user: None)
    monkeypatch.setattr(access.rbac, "scope_by_makerspace", lambda user=None, rows=None, *_rest, **_more: SimpleNamespace(select_related=lambda *a: rows))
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
    plan = SimpleNamespace(renewal_reask_answers=True, renewal_reask_photo=False, renewal_open_days=7, renews=True)
    term = SimpleNamespace(renewal_reasked_at=None, plan=plan, ends_at=now + timedelta(days=10))
    member = SimpleNamespace(renewal_cancelled_at=None)
    monkeypatch.setattr(conditions, "current_term", lambda membership: term)
    assert conditions.reask_pending(member, now)
    term.ends_at = now + timedelta(days=200)
    assert not conditions.reask_pending(member, now)
    term.ends_at, term.renewal_reasked_at = now, now
    assert not conditions.reask_pending(member, now)


def renewal(monkeypatch, *, cancelled=None, renews=True, application=True):
    """`renewal_status` and `reask_pending` for a member whose plan asks for their details again."""
    now = timezone.now()
    plan = SimpleNamespace(name="Monthly", renewal_reask_answers=True, renewal_reask_photo=False, renewal_open_days=7,
                           renews=renews, payment_mode="online_or_hand", payment_instructions="")
    term = SimpleNamespace(pk=5, plan=plan, renewal_reasked_at=None, ends_at=now + timedelta(days=3), renewal_payment=None)
    monkeypatch.setattr(conditions, "current_term", lambda membership: term)
    monkeypatch.setattr(conditions, "hold_reason", lambda row: conditions.HELD_REASK)
    monkeypatch.setattr(conditions, "target_plan", lambda row, *_rest: plan)
    monkeypatch.setattr(conditions, "has_application", lambda membership: application)
    monkeypatch.setattr("apps.makerspaces.membership_admission_settings.settings_for", lambda space: None)
    monkeypatch.setattr("apps.makerspaces.membership_admission_settings.application_schema_for", lambda space, policy: [])
    monkeypatch.setattr("apps.makerspaces.membership_plan_policy.plan_policy", lambda *args: None)
    member = SimpleNamespace(makerspace="space", renewal_cancelled_at=cancelled)
    status = conditions.renewal_status(member)
    return conditions.reask_pending(member, now), status["asks_answers"], status["ask_staff"], status["waiting_for"]


def test_only_a_renewal_that_comes_asks_for_anything(monkeypatch):
    """persona-fx-membership-r2 F4."""
    assert renewal(monkeypatch) == (True, True, False, "you")
    assert renewal(monkeypatch, cancelled=timezone.now()) == (False, False, False, None)
    assert renewal(monkeypatch, renews=False) == (False, False, False, None)


def test_a_member_without_an_application_is_sent_to_staff(monkeypatch):
    noticed, form, ask_staff, _waiting = renewal(monkeypatch, application=False)
    assert noticed and ask_staff and not form
