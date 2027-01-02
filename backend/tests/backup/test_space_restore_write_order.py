"""A space restore decides the whole walk before it writes (CI part 5).

Who owns a row is read through its parents (an order line through its order). The walk used to delete
a cascaded parent at once, so its parts then read as another space's and the restore was refused,
although the preview had shown no blocker.
"""
from types import SimpleNamespace

import pytest
from django.apps import apps

from apps.backup import space_restore_graph as graph
from apps.backup import space_restore_plan as plan

LINKS = {("events.EventOrder", "event"): {3: [5]}, ("events.EventOrderLine", "order"): {5: [71]},
         ("events.EventOrderSeat", "registration"): {9: [81]}}


@pytest.fixture
def walk(monkeypatch):
    """One order with a line under an event, and a seat; records what was written."""
    written, foreign = [], set()

    class Rows:
        def __init__(self, label, pks=()):
            self.label, self.pks = label, pks

        def filter(self, **where):
            (name, values), = where.items()
            found = LINKS.get((self.label, name.removesuffix("_id__in")), {})
            return Rows(self.label, [pk for value in values for pk in found.get(value, ())])

        def values_list(self, name, flat):
            return self.pks

    def foreign_pks(_space, model, pks):
        # The line's owner is its order's: with the order gone, nobody owns the line.
        if model._meta.label == "events.EventOrderLine" and ("events.EventOrder", 5) in written:
            return set(pks)
        return foreign & set(pks)

    monkeypatch.setattr(graph, "foreign_pks", foreign_pks)
    monkeypatch.setattr(graph, "raw_delete", lambda model, pks: written.extend((model._meta.label, pk) for pk in pks))
    monkeypatch.setattr(graph, "_raw_update_null", lambda model, fk, pk: written.append((model._meta.label, pk)))
    monkeypatch.setattr(graph, "inbound_edges", lambda target: [
        (SimpleNamespace(_meta=apps.get_model(label)._meta, _base_manager=Rows(label)),
         apps.get_model(label)._meta.get_field(name))
        for label, name in LINKS if apps.get_model(label)._meta.get_field(name).related_model._meta.label == target])

    def run(apply):
        gone = {label: set() for label in plan.restorable_labels()}
        return graph.resolve(1, {**gone, "events.Event": {3}, "events.EventRegistration": {9}}, apply=apply)

    return run, written, foreign


def test_the_preview_and_the_apply_decide_the_same(walk):
    run, written, _foreign = walk
    preview = run(apply=False)
    assert not written
    applied = run(apply=True)
    assert not preview.blocked and not applied.blocked
    assert (preview.deleted, preview.nulled) == (applied.deleted, applied.nulled)
    assert set(written) == {("events.EventOrder", 5), ("events.EventOrderLine", 71), ("events.EventOrderSeat", 81)}


def test_a_row_of_another_space_still_stops_the_restore_and_nothing_is_written(walk):
    run, written, foreign = walk
    foreign.add(71)
    outcome = run(apply=True)
    assert [(row["model"], row["reason"]) for row in outcome.blocked] == [("events.EventOrderLine", "other_space")]
    assert not written
