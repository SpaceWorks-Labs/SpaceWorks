"""backend-B17 F4-F7."""
from unittest.mock import Mock

import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.card_designs import job_runner, staff_card_services
from apps.card_designs.models import CardJob
from apps.card_designs.numbering import CardNumberExhausted
from apps.events.models import Event, EventIdCard
from apps.makerspaces import member_card_services
from apps.makerspaces.models import MakerspaceMembership
from tests.card_designs.flow_cd_world import pair, rich_world, send

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("route, subject", [("admin-member-card-photo-cutout", "mc"),
                                            ("admin-staff-card-photo-cutout", "sc"),
                                            ("admin-event-id-card-photo-cutout", "ec")])
def test_a_superadmin_without_a_pii_window_gets_no_link_to_a_cut_out_photo(route, subject):
    w = rich_world(f"b17-cutout-{subject}")
    admin = User.objects.create_superuser(f"root-{subject}", email=f"{subject}@example.test", password="pw-long-1")
    answer = send(admin, route, {"pk": getattr(w, subject).pk}, method="get")
    assert pair(answer) == (403, "pii_access_required")


def test_a_job_that_keeps_killing_its_worker_ends_as_failed():
    w = rich_world("b17-lost")
    w.job.delete()
    job = CardJob.objects.create(makerspace=w.space, kind="wallet_update", scope="member_cards",
                                 idempotency_key="lost", targets=[w.mc.pk], total=1)
    for _ in range(job_runner.MAX_ATTEMPTS):
        assert job_runner._claim(job.pk) is not None  # the worker dies here: nothing else runs
        CardJob.objects.filter(pk=job.pk).update(lease_until=None)
    assert job_runner._claim(job.pk) is None
    job.refresh_from_db()
    assert (job.state, job.error_code) == ("failed", "worker_lost")


def test_bulk_issue_names_an_exhausted_numbering_pattern(monkeypatch):
    w = rich_world("b17-numbers")
    membership = MakerspaceMembership.staff_tracks.get(makerspace=w.space, user=w.sm)
    monkeypatch.setattr(staff_card_services, "issue", Mock(side_effect=CardNumberExhausted({"detail": "full"})))
    result = staff_card_services.bulk_issue(w.sm, w.space.pk, [membership.pk])
    assert result["skipped"] == [{"membership_id": membership.pk, "reason": "card_number_exhausted"}]


def test_emailing_a_revoked_card_says_it_was_revoked():
    w = rich_world("b17-email")
    member_card_services.revoke_card(w.sm, w.mc)
    answer = send(w.mem, "member-card-email", {"kind": "member_card", "card_id": w.mc.pk})
    assert answer.status_code == 400 and "revoked" in str(answer.json())


def test_a_revoked_cards_photo_is_not_sent_to_the_eraser():
    w = rich_world("b17-eraser")
    Event.objects.filter(pk=w.event.pk).update(status="published")
    EventIdCard.objects.filter(pk=w.ec.pk).update(photo_object_key="card-photos/e", status="revoked",
                                                 revoked_at=timezone.now())
    answer = send(w.mem, "member-card-photo-cutout", {"kind": "event_card", "card_id": w.ec.pk}, {"consent": True})
    assert answer.status_code == 404
