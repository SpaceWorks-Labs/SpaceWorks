"""Reviewed operation fingerprints moved by decision 1027 (round 34 lane D).

``handover_workflow.issue_request`` now derives the default due time of a reviewed-request loan with ``add_local_days`` (calendar days
in the space zone) instead of ``issued_at + timedelta(days=N)``; the proof is ``round11_r34d_01`` and
``tests/hardware_requests/test_issue_request_due_dst.py``.
"""
OPERATIONS = {
    'apps/hardware_requests/handover_workflow.py::issue_request': '5201edeb3c228be00adf52ce8bdfd4803e3a303f6544d88f3dd8ec202b8b7b25',
}
