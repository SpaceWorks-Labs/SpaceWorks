"""backend-B18 F6 (decision 2193): losing the right to instruct closes the supervised session."""
import pytest
from django.utils import timezone

from apps.machines import supervised, supervised_close
from apps.machines.models import CertificationGrant
from apps.machines.sessions_rules import SessionRefused
from tests.machines.test_induction_supervised_l3a import _member, _world

pytestmark = pytest.mark.django_db


def _led_session(slug):
    w = _world(slug)
    instructor, membership = _member(w.space, f"{slug}-instructor")
    grant = CertificationGrant.objects.create(certification_type=w.cert, membership=membership, granted_by=w.manager)
    session = supervised.open_session(w.machine, instructor)
    student, _ = _member(w.space, f"{slug}-student")
    supervised.add_supervisee(session, student, actor=instructor)
    return w, instructor, grant, session, student


def test_an_instructor_without_the_right_cannot_add_or_start_and_the_session_closes():
    w, instructor, grant, session, student = _led_session("b18-sup")
    assert supervised_close.may_still_lead(session)
    CertificationGrant.objects.filter(pk=grant.pk).update(revoked_at=timezone.now())
    other, _ = _member(w.space, "b18-sup-other")
    for call in (lambda: supervised.add_supervisee(session, other, actor=instructor),
                 lambda: supervised.start_use(session, student, actor=instructor)):
        with pytest.raises(SessionRefused) as refused:
            call()
        assert refused.value.code == "instructor_right_lost"
    assert supervised_close.settle(session, now=timezone.now())
    session.refresh_from_db()
    assert session.closed_at is not None


def test_a_running_use_is_not_cut_and_the_session_closes_when_it_ends():
    w, instructor, grant, session, student = _led_session("b18-run")
    use = supervised.start_use(session, student, actor=instructor)
    CertificationGrant.objects.filter(pk=grant.pk).update(revoked_at=timezone.now())
    assert not supervised_close.settle(session, now=timezone.now())
    supervised.end_use(use, actor=instructor)
    session.refresh_from_db()
    assert session.closed_at is not None
