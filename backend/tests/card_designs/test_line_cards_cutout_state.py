import pytest

from apps.card_designs import cutouts
from apps.card_designs.cutout_staleness import purge_if_stale
from apps.card_designs.eraser_notice import NOTICE_VERSION, OptedOut
from apps.card_designs.models import CardPhotoEraserOptOut
from apps.card_designs.models_cutout import CardPhotoCutout
from tests.card_designs.test_cutout_timeout_recovery_cx11a import job_for
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space

pytestmark = pytest.mark.django_db


def test_request_rechecks_an_opt_out_after_acquiring_the_space_lock(monkeypatch):
    job = job_for(live_space("cutout-opt-out-order", MODULE_KEYS), "member_card")
    holder = job.member_card
    job.delete()
    lock = cutouts.lock_makerspaces

    def lock_after_opt_out(*args, **kwargs):
        lock(*args, **kwargs)
        CardPhotoEraserOptOut.objects.create(
            makerspace=holder.makerspace, member_card=holder, notice_version=NOTICE_VERSION,
        )

    monkeypatch.setattr(cutouts, "lock_makerspaces", lock_after_opt_out)
    monkeypatch.setattr(cutouts.provider, "configured", lambda space: True)
    with pytest.raises(OptedOut) as caught:
        cutouts.request(holder.membership.user, "member_card", holder)
    assert (caught.value.status_code, caught.value.code) == (400, "eraser_opted_out")
    assert not CardPhotoCutout.objects.filter(member_card=holder).exists()


def test_a_late_failure_cannot_requeue_a_newer_cutout_attempt():
    job = job_for(live_space("cutout-late-attempt", MODULE_KEYS), "member_card", state="running", attempts=1)
    CardPhotoCutout.objects.filter(pk=job.pk).update(attempts=2)
    assert cutouts._fail(job, "provider_timeout", retryable=True) is None
    job.refresh_from_db()
    assert (job.state, job.attempts, job.error_code) == ("running", 2, "")


def test_delayed_cleanup_keeps_the_cutout_for_the_latest_photo():
    job = job_for(live_space("cutout-delayed-cleanup", MODULE_KEYS), "member_card")
    older_card = job.member_card
    older_card.photo_object_key += "-previous"
    purge_if_stale("member_card", older_card)
    assert CardPhotoCutout.objects.filter(pk=job.pk, source_key=job.source_key).exists()
