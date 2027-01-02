"""Audit B19 S3: the Station work package names a person as `person_display`, so the #115 masking must know it."""
from apps.accounts.platform_tenant_pii import MASK, _Masker


def test_a_station_work_package_is_masked_without_a_pii_window(monkeypatch):
    masker = _Masker(viewer=None, targets=frozenset({7}))
    monkeypatch.setattr(masker, "visible", lambda space: False)
    data = {"status": "issued", "display_label": "Loan #3", "person_display": "Grace Hopper", "lines": []}

    masker.walk(data, masker.default)

    assert data["person_display"] == MASK
    assert (data["display_label"], data["status"], masker.masked) == ("Loan #3", "issued", True)
