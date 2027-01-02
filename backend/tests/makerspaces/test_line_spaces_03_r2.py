"""Round 2 of line-spaces-03: receipt re-check cadence and back-off (O1/O2), volunteer credit bounds (O3)."""

from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.makerspaces import community_policy, storage_reservation_cleanup, volunteer_credit
from apps.makerspaces.models import VolunteerCredit
from apps.makerspaces.models_storage_reservations import StorageQuotaReservation
from tests.makerspaces.test_kiosk_stations import kiosk_space


def _receipt(space, name, due, **fields):
    key = f"member/{space.pk}/{name}.png"
    return StorageQuotaReservation.objects.create(
        makerspace=space, object_key=key, final_key=key, staging_key=f"staging/{key}",
        bucket="private", final_bucket="public", size_bytes=1, kind="public_image", expires_at=due, **fields)


@pytest.mark.django_db
def test_confirmed_re_delete_rechecks_after_360_minutes(monkeypatch, settings):
    settings.AWS_S3_ENDPOINT_URL = ""
    now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    monkeypatch.setattr("apps.evidence.storage._client", lambda: object())
    monkeypatch.setattr("apps.object_storage.delete_all_versions",
                        lambda client, *, bucket, key, **_more: SimpleNamespace(absence_confirmed=True))
    space = kiosk_space("receipt-recheck")
    receipt = _receipt(space, "released", now - timedelta(minutes=1), released=True,
                       next_attempt_at=now - timedelta(minutes=1))

    storage_reservation_cleanup.sweep()

    receipt.refresh_from_db()
    assert receipt.expires_at == now + timedelta(minutes=360)
    assert receipt.next_attempt_at is None
    assert StorageQuotaReservation.objects.filter(pk=receipt.pk).exists()  # O1: receipts are never deleted


@pytest.mark.django_db
@pytest.mark.parametrize("outcome", ["skipped", "raised"])
def test_failed_re_delete_backs_off_720_minutes_and_frees_the_queue(monkeypatch, settings, outcome):
    settings.AWS_S3_ENDPOINT_URL = ""
    now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    space = kiosk_space(f"receipt-backoff-{outcome}")
    stuck = _receipt(space, "stuck", now - timedelta(hours=2))
    healthy = _receipt(space, "healthy", now - timedelta(hours=1))
    processed = []

    def cleanup(pk, *, held=None, **_more):
        processed.append(pk)
        if pk == stuck.pk:
            if outcome == "raised":
                raise RuntimeError("delete not confirmed")
            return False
        return True

    monkeypatch.setattr(storage_reservation_cleanup, "cleanup", cleanup)
    assert storage_reservation_cleanup.sweep(limit=1) == 0
    stuck.refresh_from_db()
    assert stuck.next_attempt_at == now + timedelta(minutes=720)
    assert stuck.expires_at == now - timedelta(hours=2)  # expires_at is never reused for back-off

    assert storage_reservation_cleanup.sweep(limit=1) == 1
    assert processed == [stuck.pk, healthy.pk]


@pytest.mark.django_db
def test_one_sweep_releases_every_expired_upload_and_only_some_rechecks(monkeypatch, settings):
    """PM-F1: an abandoned upload holds its space's storage, so no batch size may leave some for later."""
    settings.AWS_S3_ENDPOINT_URL = ""
    monkeypatch.setattr(storage_reservation_cleanup, "RECHECKS_PER_SWEEP", 2)
    due = timezone.now() - timedelta(hours=1)
    space = kiosk_space("receipt-drain")
    abandoned = [_receipt(space, f"abandoned-{n}", due).pk for n in range(5)]
    for n in range(4):
        _receipt(space, f"released-{n}", due - timedelta(hours=1), released=True)
    processed = []
    monkeypatch.setattr(storage_reservation_cleanup, "cleanup", lambda pk, held=None, **_more: processed.append(pk) or True)

    assert storage_reservation_cleanup.sweep() == 7
    assert processed[:5] == abandoned


def test_volunteer_block_under_fifteen_minutes_is_refused_at_the_boundary():
    with pytest.raises(ValidationError) as refused:
        community_policy.update_policy(None, None, {"volunteer_minutes_per_credit": 14})

    assert list(refused.value.detail) == ["volunteer_minutes_per_credit"]
    assert refused.value.detail["volunteer_minutes_per_credit"][0].code == "invalid"


@pytest.mark.django_db
def test_volunteer_policy_http_write_refuses_a_one_minute_block():
    from django.urls import reverse

    from tests.makerspaces.l4_helpers import features_on, space_with_manager
    from tests.return_helpers import authenticated_client

    from apps.makerspaces.module_install import install_module

    space, manager = space_with_manager("volunteer-block-floor")
    install_module(space, "membership")
    features_on(space, "volunteer_credit")
    response = authenticated_client(manager).patch(
        reverse("admin-community-policy", args=[space.pk]), {"volunteer_minutes_per_credit": 1}, format="json")

    assert response.status_code == 400
    assert "volunteer_minutes_per_credit" in response.data


@pytest.mark.django_db(transaction=True)
def test_one_conversion_mints_at_most_one_hundred_credits():
    from tests.money_modes.test_volunteer_credit import _today, _world
    from apps.makerspaces import volunteer_hours

    makerspace, actor, member, _plan, _m = _world(per=1)  # a legacy block saved before the floor existed
    volunteer_hours.log_hours(actor, makerspace, member, minutes=150, worked_on=_today(), by_staff=True)
    assert VolunteerCredit.objects.filter(member=member).count() == volunteer_credit.MAX_CREDITS_PER_CALL == 100

    volunteer_credit.convert_available_minutes(actor, makerspace, member)
    assert VolunteerCredit.objects.filter(member=member).count() == 150
