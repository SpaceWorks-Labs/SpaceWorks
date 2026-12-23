"""Decision 2233: certificate verification and share image withhold a minor's name (no database)."""
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from apps.events import services_write_boundary
from apps.events.certificates import verification as certificates


def fake(**methods):
    return SimpleNamespace(**methods)


@pytest.mark.parametrize(("withheld", "shown"), [(False, "Asha"), (True, "Name withheld")])
def test_certificate_name(monkeypatch, withheld, shown):
    monkeypatch.setattr(services_write_boundary, "read_boundary", lambda *a, **kw: nullcontext())
    monkeypatch.setattr(certificates, "public_display_name_for_snapshot", lambda name, user: name)
    monkeypatch.setattr(certificates, "minor_without_consent", lambda user: withheld)
    row = fake(pk=1, event=object(), recipient_name="Asha", recipient_member=object())
    assert certificates.public_holder_name(row) == shown
    assert certificates.public_holder_name(row, public=False) == "Asha"  # the holder's own download
