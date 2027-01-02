"""FIX-955 (REVIEW-DEEPUX 9): the pending-marker TTL boundary of managed_hosting/online.py is exact."""
from types import SimpleNamespace

import pytest

from apps.managed_hosting import online

pytestmark = [pytest.mark.django_db, pytest.mark.area_platform]


def _clock(monkeypatch, now):
    """Swap the module's ``time`` for a stub, never the global ``time.time`` (the DB layer reads that)."""
    monkeypatch.setattr(online, "time", SimpleNamespace(time=lambda: now))


def _marker(at):
    return f"{online.PENDING}{at:.3f}"


@pytest.mark.parametrize("age,live", [(0, True), (119.9, True), (120, False), (120.1, False), (3600, False)])
def test_marker_is_live_strictly_before_the_ttl(monkeypatch, age, live):
    _clock(monkeypatch, 10_000.0)
    assert online._marker_live(_marker(10_000.0 - age)) is live


@pytest.mark.parametrize("handle", ["", "cs_real_session", "pending:", "pending:not-a-number"])
def test_only_a_well_formed_pending_marker_can_be_live(handle):
    assert online._marker_live(handle) is False


def test_an_expired_marker_is_taken_over_and_a_live_one_refuses(monkeypatch):
    from apps.managed_hosting.models import HostingInvoice
    from apps.space_controls.errors import SpaceControlConflict
    from django.utils import timezone
    from tests.return_helpers import make_space
    space = make_space("ttl-955")
    invoice = HostingInvoice.objects.create(
        number="F955-ttl", makerspace=space, makerspace_id_snapshot=space.pk, makerspace_name=space.name,
        description="Hosting", amount_minor=100, currency="INR", due_on=timezone.localdate(),
        provider="stripe", provider_session_id=_marker(10_000.0))
    _clock(monkeypatch, 10_119.0)
    with pytest.raises(SpaceControlConflict):
        online._claim(space.pk, invoice.pk, "stripe")
    _clock(monkeypatch, 10_120.0)
    _inv, handle, marker, stale = online._claim(space.pk, invoice.pk, "stripe")
    assert handle is None and marker == _marker(10_120.0) and stale is None
