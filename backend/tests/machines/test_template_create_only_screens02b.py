"""screens-02b F2, without a database: a copy (`create_only`) is refused before anything is written."""
from types import SimpleNamespace

import pytest

from apps.machines import views_consumable_profiles as views
from apps.machines.service_errors import TemplateKeyTaken
from apps.machines.template_spec import builtin_templates


class _Rows:
    def __init__(self, taken):
        self.taken, self.saved = taken, []

    def filter(self, *, makerspace, key):
        return SimpleNamespace(exists=lambda: key in self.taken)

    def update_or_create(self, *, makerspace, key, defaults):
        self.saved.append(key)
        return SimpleNamespace(key=key, pk=1), key not in self.taken


def _post(monkeypatch, body, taken=()):
    rows, space = _Rows(set(taken)), SimpleNamespace(pk=5)
    monkeypatch.setattr(views, "_manager_space", lambda *args, **kwargs: space)
    monkeypatch.setattr(views, "require_module_locked", lambda *args: space)
    monkeypatch.setattr(views, "record", lambda *args, **kwargs: None)
    monkeypatch.setattr(views, "MachineTypeTemplate", SimpleNamespace(objects=rows))
    monkeypatch.setattr(views, "catalogue", lambda *args, **kwargs: [
        {"id": 1, "key": body["key"], "name": body["name"], "description": "", "category": "", "icon": "",
         "spec": body["spec"], "is_builtin": False, "customised": False, "based_on": "", "is_active": True}])
    request = SimpleNamespace(user=object(), data=body)
    return rows, lambda: views.TemplateListView.post.__wrapped__(views.TemplateListView(), request, 5)


@pytest.mark.parametrize("key", ["laser_copy", next(iter(builtin_templates()))])
def test_a_copy_with_a_taken_key_is_refused_and_nothing_is_written(monkeypatch, key):
    rows, post = _post(monkeypatch, {"key": key, "name": "Copy", "spec": {"version": 1}, "create_only": True},
                       taken=["laser_copy"])
    with pytest.raises(TemplateKeyTaken) as refused:
        post()
    assert (refused.value.status_code, refused.value.get_codes()) == (409, "template_exists")
    assert rows.saved == []


def test_a_free_key_is_created_and_an_edit_without_the_flag_still_updates(monkeypatch):
    body = {"key": "laser_copy", "name": "Copy", "spec": {"version": 1}, "create_only": True}
    rows, post = _post(monkeypatch, body)
    assert post().status_code == 201 and rows.saved == ["laser_copy"]
    rows, post = _post(monkeypatch, {**body, "create_only": False}, taken=["laser_copy"])
    assert post().status_code == 200 and rows.saved == ["laser_copy"]
