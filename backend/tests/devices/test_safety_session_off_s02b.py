"""The power off at the end of a session is tried again until it is done, and never piles up (screens-02b-r6 F3)."""
from types import SimpleNamespace

import pytest

from apps.devices import services_adapter_safety as safety
from apps.devices.services_adapter_session_off import power_off_after_limit
from tests.devices.test_safety_power_off_s02b import MACHINE, OFF, ON, Lab


@pytest.fixture
def lab(monkeypatch):
    """A session of 30 minutes has just reached its limit; its power off is in the queue."""
    lab = Lab(monkeypatch, max_session_minutes=30)
    lab.session()
    lab.later(31)
    lab.report("running", power="on")
    assert lab.limits() == (1, 1)
    return lab


def heard(lab):
    lab.bridge.device.last_seen_at = lab.bridge.now


def retry(lab):
    before = len(lab.bridge.commands)
    done = power_off_after_limit(lab.binding, lab.bridge.now)
    lab._stamp(len(lab.bridge.commands) > before)
    assert done is (len(lab.bridge.commands) > before)
    return done


def answer(lab, outcome):
    lab.bridge.ack(lab.bridge.lease(), outcome)


def test_a_power_off_that_failed_is_queued_again_until_one_succeeds(lab):
    assert retry(lab) is False  # on its way
    answer(lab, "failed")
    lab.later(5)
    assert retry(lab) is False
    lab.later(6)
    assert retry(lab) is True
    assert lab.bridge.commands[-1].params == OFF
    assert retry(lab) is False
    answer(lab, "succeeded")
    lab.later(60)
    assert retry(lab) is False


def test_nothing_piles_up_while_the_bridge_is_offline_and_one_goes_out_when_it_is_back(lab):
    for _ in range(300):
        lab.later(5)
        assert retry(lab) is False
    lab.report("idle", power="on")
    heard(lab)
    assert retry(lab) is True
    assert lab.bridge.lease()["params"] == OFF
    assert len(lab.bridge.commands) == 2


def test_a_bridge_that_keeps_failing_is_asked_every_ten_minutes_and_then_every_hour(lab):
    answer(lab, "failed")
    tried = 0
    for _ in range(24 * 60 - 1):
        lab.later(1)
        if retry(lab):
            tried += 1
            answer(lab, "failed")
    assert 25 <= tried <= 30


def test_a_power_off_that_could_not_be_queued_is_queued_by_the_next_sweep(monkeypatch):
    lab = Lab(monkeypatch, max_session_minutes=30)
    lab.session()
    lab.later(31)
    with monkeypatch.context() as broken:
        broken.setattr(safety, "queue_power_off", lambda *args, **kwargs: 1 / 0)
        assert lab.limits() == (1, 0)
    assert retry(lab) is False  # the same sweep has just tried
    lab.later(1)
    assert retry(lab) is True


def test_a_session_that_another_rule_ended_owes_nothing(monkeypatch):
    lab = Lab(monkeypatch, max_session_minutes=30)
    session = lab.session()
    lab.later(20)
    session.ended_at, session.stop_reason = lab.bridge.now, "max_length"
    lab.later(20)
    assert retry(lab) is False


@pytest.mark.parametrize("use", ["power on", "resume", "job", "session", "a session that ended", "supervised", "own button", "seen off"])
def test_a_machine_that_somebody_uses_again_is_left_alone(lab, use):
    answer(lab, "failed")
    lab.later(3)
    if use == "power on":
        lab.power(ON)
    elif use == "resume":
        lab.bridge.send("control", "resume")
    elif use == "job":
        lab.jobs.append(SimpleNamespace(machine_id=MACHINE, created_at=lab.bridge.now, state="awaiting"))
    elif use == "supervised":
        lab.supervised.append(SimpleNamespace(machine_id=MACHINE, closed_at=None))
    elif use in ("own button", "seen off"):
        lab.report("idle", power="off")
        if use == "own button":
            lab.later(1)
            lab.report("running", power="on")
            lab.later(1)
            lab.report("running", power="on")
    else:
        session = lab.session()
        if use == "a session that ended":
            lab.later(1)
            session.ended_at, session.stop_reason = lab.bridge.now, "member"
    lab.later(20)
    assert retry(lab) is False


def test_a_power_on_that_failed_switched_nothing_on(lab):
    answer(lab, "failed")
    lab.later(3)
    lab.power(ON, "failed")
    lab.later(20)
    assert retry(lab) is True


@pytest.mark.parametrize(("state", "queued"), [("running", False), ("idle", True)])
def test_after_a_day_only_an_idle_machine_is_switched_off(lab, state, queued):
    answer(lab, "failed")
    lab.later(25 * 60)
    lab.report(state, power="on")
    assert retry(lab) is queued


def test_a_machine_without_a_limit_of_its_own_is_left_alone(lab):
    answer(lab, "failed")
    lab.later(20)
    lab.binding.config = {"auto_off_idle_minutes": 5}
    assert retry(lab) is False
