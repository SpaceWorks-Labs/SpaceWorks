"""B01 r2 F5/F6: failure names follow the superadmin data window, and pages reach every failure (no database)."""
from types import SimpleNamespace

import pytest

from apps.accounts import pii_presentation, platform_authority
from apps.events import unit_scope
from apps.events.certificates import item_failures
from apps.events.contributions import models_roles
from apps.events import models_registration


def _items(count):
    return [SimpleNamespace(pk=n, subject_kind="registration", subject_id=n, error_code="certificate_ineligible")
            for n in range(1, count + 1)]


class Rows(list):
    def filter(self, **kw):
        return self

    def order_by(self, *a):
        return self


@pytest.fixture
def batch(monkeypatch):
    rows = Rows(_items(101))
    people = lambda **kw: [SimpleNamespace(pk=n, member_id=n, name=f"Person {n}") for n in kw["pk__in"]]
    monkeypatch.setattr(models_registration, "EventRegistration", SimpleNamespace(objects=SimpleNamespace(filter=people)))
    monkeypatch.setattr(models_roles, "EventRoleAssignment", SimpleNamespace(
        objects=SimpleNamespace(filter=lambda **kw: SimpleNamespace(select_related=lambda *a: []))))
    monkeypatch.setattr(unit_scope, "allowed_ids", lambda *a: None)
    return SimpleNamespace(items=rows, event_id=1, event=SimpleNamespace(makerspace_id=2))


@pytest.mark.parametrize(("window", "name"), [(False, pii_presentation.MASK), (True, "Person 1")])
def test_superadmin_names_need_a_window(monkeypatch, batch, window, name):
    monkeypatch.setattr(platform_authority, "is_platform_superadmin", lambda viewer: True)
    monkeypatch.setattr(pii_presentation, "pii_visible", lambda *a, **kw: window)
    first = item_failures.describe(batch, viewer=object())[0]
    assert (first["name"], first.get("pii_masked", False)) == (name, not window)


def test_the_second_page_holds_the_rest(batch):
    assert [row["id"] for row in item_failures.describe(batch, page=2)] == [101]
    assert len(item_failures.describe(batch)) == 100
