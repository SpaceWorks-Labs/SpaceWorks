"""Repair dispatch: the staff request validates and enqueues; the worker job does the provider sends."""
from unittest.mock import patch

from apps.maintenance.repairs import dispatch


def test_without_a_worker_the_sends_run_inline():
    with patch.object(dispatch, "_plan_rows", return_value=("locked", [5])), \
            patch.object(dispatch, "maybe_defer", return_value=False), \
            patch.object(dispatch.transaction, "atomic"), \
            patch("apps.maintenance.models.TechnicianDispatch.objects") as rows, \
            patch.object(dispatch, "send_rows") as send:
        dispatch.dispatch("actor", "issue", contact_ids=[1], channel_names=None, note="n")
    send.assert_called_once_with("locked", [5], note="n")
    rows.filter.assert_called_once_with(pk__in=[5])


def test_send_planned_is_registered_for_the_worker():
    from apps.integrations.fanout_jobs import REGISTRY
    assert REGISTRY[f"{dispatch.send_planned.__module__}.send_planned"] is dispatch.send_planned
