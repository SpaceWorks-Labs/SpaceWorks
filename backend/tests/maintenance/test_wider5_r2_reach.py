"""wider-5 round 2 F1 without a database: the reach that picks people."""
from types import SimpleNamespace

from apps.maintenance.incidents import scope, views


def test_the_reach_is_the_units_people_and_everyone_for_unlimited_staff(monkeypatch):
    monkeypatch.setattr(views.scope, "opening_action", lambda actor, space_id, area: f"action:{area}")
    asked = []
    monkeypatch.setattr(views, "visible_user_ids", lambda actor, space_id, action: asked.append(action) or {5})
    assert views._in_reach("lead", 1, 5, "machines") and not views._in_reach("lead", 1, 6, "machines")
    assert asked == ["action:machines", "action:machines"]
    monkeypatch.setattr(views, "visible_user_ids", lambda actor, space_id, action: None)
    assert views._in_reach("boss", 1, 6, None)


def test_the_opening_action_is_an_area_action_the_actor_holds(monkeypatch):
    monkeypatch.setattr(scope, "is_space_manager", lambda actor, space_id: False)
    monkeypatch.setattr(scope.rbac, "effective_actions", lambda actor, space_id: {"a", "b"})
    monkeypatch.setattr(scope.areas, "areas_for_actions", lambda actions: {"events"} if "b" in actions else set())
    assert scope.opening_action("events-manager", 1, "events") == "b"
    assert scope.opening_action("events-manager", 1, "other") == scope.rbac.Action.MANAGE_MAKERSPACE
