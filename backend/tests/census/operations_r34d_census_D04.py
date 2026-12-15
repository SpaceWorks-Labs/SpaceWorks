"""Reviewed operation fingerprints moved by decision 1027 (round 34 lane D).

``handover_workflow.issue_request`` now derives the default due time of a reviewed-request loan with ``add_local_days`` (calendar days
in the space zone) instead of ``issued_at + timedelta(days=N)``; the proof is ``round11_r34d_01`` and
``tests/hardware_requests/test_issue_request_due_dst.py``.
"""
OPERATIONS = {
    # 1290 sweep: function body identical, fingerprint moved with its source context; time rule unchanged, proof CENSUS-D04-PROOF-1273 ordinary due date preserves local wall time across DST at tests/census/round11_r34d_01_census_D04.py:16
    'apps/hardware_requests/handover_workflow.py::issue_request': 'feaa5fd0b094caab20a8e53530a9975e29ae32bc7a3b14d01fc17f24f752ea99',
}
