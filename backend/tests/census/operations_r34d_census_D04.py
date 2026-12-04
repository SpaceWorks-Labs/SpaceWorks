"""Reviewed operation fingerprints moved by decision 1027 (round 34 lane D).

``handover_workflow.issue_request`` now derives the default due time of a reviewed-request loan with ``add_local_days`` (calendar days
in the space zone) instead of ``issued_at + timedelta(days=N)``; the proof is ``round11_r34d_01`` and
``tests/hardware_requests/test_issue_request_due_dst.py``.
"""
OPERATIONS = {
    # 1290 sweep: function body identical, fingerprint moved with its source context; time rule unchanged, proof CENSUS-D04-PROOF-1273 ordinary due date preserves local wall time across DST at tests/census/round11_r34d_01_census_D04.py:16
    'apps/hardware_requests/handover_workflow.py::issue_request': 'a4cc8195e59e8e0945db50f4e746a048838e861952432ed141c3291bbcbe9456',
}
