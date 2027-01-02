"""persona-fx-setup-r3 F2: a list of areas that is out of date switches nothing off."""
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from django.urls import reverse

from apps.makerspaces import setup_areas_web as web
from apps.makerspaces.setup_areas import active_areas, modules_for
from tests.return_helpers import authenticated_client, make_member, make_space


@pytest.fixture
def locked(monkeypatch):
    """The space as it is under the lock: a colleague has just switched Events on."""
    row = SimpleNamespace(pk=3, enabled_modules=sorted(modules_for({"machines", "events"})), enabled_features=[])
    applied = []
    monkeypatch.setattr(web.transaction, "atomic", lambda: nullcontext())
    monkeypatch.setattr(web, "enter_pii_fence", lambda pks: None)
    monkeypatch.setattr(web, "lock_makerspace", lambda pk, **kwargs: row)
    monkeypatch.setattr(web, "is_new", lambda space: False)
    monkeypatch.setattr(web, "may_install", lambda *args: True)
    monkeypatch.setattr(web, "apply_areas", lambda actor, space, answers: applied.append(answers) or space)
    monkeypatch.setattr(web.audit, "record", lambda *args, **kwargs: None)
    return applied


def test_a_list_from_before_is_refused_and_nothing_is_applied(locked):
    before = SimpleNamespace(pk=3, enabled_modules=sorted(modules_for({"machines"})), enabled_features=[])
    with pytest.raises(web.AreasChanged) as refused:
        web.save_areas(None, before, ["machines", "reports"], shown=["machines"])
    assert refused.value.status_code == 409 and refused.value.detail["code"] == "stale_version"
    assert locked == []


@pytest.mark.parametrize("shown", [["events", "machines"], ["machines", "events"], None])
def test_the_list_as_it_is_is_saved(locked, shown):
    web.save_areas(None, SimpleNamespace(pk=3), ["machines"], shown=shown)
    assert [answers["areas"] for answers in locked] == [["machines"]]


@pytest.mark.django_db
def test_two_managers_with_the_same_list_open():
    row = make_space("areas-shown")
    first, second = (authenticated_client(make_member(f"areas-shown-{name}", row)) for name in ("a", "b"))
    url = reverse("admin-makerspace-setup-areas", args=[row.pk])
    assert first.post(url, {"areas": ["bookings"]}, format="json").status_code == 200
    shown = [area["key"] for area in first.get(url).data["areas"] if area["on"]]
    assert first.post(url, {"areas": [*shown, "events"], "shown": shown}, format="json").status_code == 200
    late = second.post(url, {"areas": [*shown, "reports"], "shown": shown}, format="json")
    assert late.status_code == 409 and late.data["code"] == "stale_version", late.data
    row.refresh_from_db()
    assert active_areas(row)["events"] and not active_areas(row)["reports"]
    fresh = [area["key"] for area in second.get(url).data["areas"] if area["on"]]
    assert second.post(url, {"areas": [*fresh, "reports"], "shown": fresh}, format="json").status_code == 200
    row.refresh_from_db()
    assert active_areas(row)["events"] and active_areas(row)["reports"]
