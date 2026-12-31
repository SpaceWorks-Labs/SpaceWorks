"""unit-scope-3 L2: somebody else's loan or booking number answers like one that does not exist (no database)."""
from types import SimpleNamespace as Row

import pytest
from django.http import Http404
from rest_framework.exceptions import PermissionDenied

from apps.maintenance.incidents import views

ME, OTHER = Row(pk=1), Row(pk=2)


class Table:
    """The filters the view uses, over plain rows."""

    def __init__(self, rows):
        self.rows = rows

    def filter(self, **wanted):
        wanted.pop("makerspace", None), wanted.pop("space__makerspace", None)
        return Table([row for row in self.rows if all(getattr(row, key) == value for key, value in wanted.items())])


@pytest.fixture(autouse=True)
def tables(monkeypatch):
    monkeypatch.setattr(views, "get_object_or_404", _get)
    monkeypatch.setitem(views.LINK_MODELS, "loan", Row(objects=Table([Row(pk=5, requester=ME), Row(pk=6, requester=OTHER)])))
    monkeypatch.setitem(views.LINK_MODELS, "booking", Row(objects=Table([Row(pk=5, member=ME), Row(pk=6, member=OTHER)])))


def _get(rows, **wanted):
    found = rows.filter(**wanted).rows
    if not found:
        raise Http404("No row matches the given query.")
    return found[0]


@pytest.mark.parametrize("link", ["loan", "booking"])
def test_a_foreign_number_and_a_missing_one_answer_alike(link):
    answers = []
    for number in (6, 999):
        with pytest.raises(Http404) as answer:
            views._fields({f"{link}_id": number}, "space", member=ME)
        answers.append(str(answer.value))
    assert answers[0] == answers[1]
    assert views._fields({f"{link}_id": 5}, "space", member=ME)[link].pk == 5


def test_a_non_member_is_refused_before_any_number_is_looked_up(monkeypatch):
    monkeypatch.setattr("apps.machines.access.is_active_member", lambda user, space_id: False)
    monkeypatch.setattr(views, "_fields", lambda *args, **kwargs: pytest.fail("a number was looked up"))
    monkeypatch.setattr(views.MemberIncidentView, "_space", lambda self, user, pk: Row(pk=pk))
    request = Row(user=OTHER, data={"title": "Cut finger", "loan_id": 5})
    with pytest.raises(PermissionDenied):
        views.MemberIncidentView().post(request, 7)
