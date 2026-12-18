"""Round 28 shard 15 (decisions 627, 760): private answer derivations on the ``tests/events/programme/answer_derivations`` world (real key ceremony, real engine), New York space, AUTOCOMMIT.

The key ceremony (``prepared_key``) refuses any atomic block, so these rows export ``TRANSACTIONAL_CASES`` (decision 759 hook). The event starts at 23:30 LOCAL on the scenario day, so its review date (the
EVENT-zone calendar day) differs from the UTC date of the same instant in every scenario.

* ``answer_derivations.preparation.prepare_derivations``    the reviewed ``as_of`` date is the EVENT-zone date (the UTC date is refused); the prepared bundle lives 60 ELAPSED seconds (``expires_at = now + 60 s``)
* ``answer_derivations.workflow.insert_prepared_locked``    a bundle is dead AT ``expires_at`` (``save_preparation_expired`` 409); one microsecond earlier it inserts
* ``answer_derivations.lifecycle.prepare_reopen``           the reopening bundle also lives exactly 60 s
* ``answer_derivations.lifecycle.reopen_subject_locked``    a reopening bundle is dead AT its expiry
"""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone as dt_timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

DAY, SEC = timedelta(days=1), timedelta(seconds=1)
_A = "events.answer_derivations."


@contextmanager
def _world(case):
    from django.core.management import call_command
    from apps.accounts.models import User
    from apps.encryption.services import get_or_create_active_dek
    from apps.events.models_event import Event
    from apps.makerspaces.models import Makerspace
    from tests.accounts.account_factories import make_staff
    from tests.encryption.conftest import enabled_encryption
    from tests.events.admitted_setup_r41_cx11a import admitted
    start = case.bounds[1] - timedelta(minutes=30)
    try:
        owner = User.objects.create_user(username=f"dob-owner-{uuid4().hex[:8]}")
        space = Makerspace.objects.create(name="Source DOB Space", slug=f"source-dob-{uuid4().hex[:8]}", timezone="America/New_York")
        space.enabled_modules = sorted(set(space.enabled_modules) | {"events"})
        space.save(update_fields=["enabled_modules"])
        manager = make_staff(space, username="dob-setup-" + uuid4().hex[:6], access_status="active")
        event = Event.objects.create(makerspace=space, title="Derived ages", starts_at=start, ends_at=start + DAY, timezone_name="America/New_York", event_date_revision=7)
        with enabled_encryption(), admitted(event, manager, command="services_capabilities.authority_read", permission="manage_registrations", context={"member": owner}):
            get_or_create_active_dek(space.pk)
            yield owner, space, event
    finally:
        call_command("flush", verbosity=0, interactive=False)


def _subject(owner, event, role="mentor"):
    from apps.events.answer_derivations.subjects import binding_for, subject_model
    from apps.events.contracts.subjects import SubjectKind
    row = subject_model(SubjectKind.ROLE_ASSIGNMENT).objects.create(event=event, member=owner, makerspace_id=event.makerspace_id, role=role, origin="self", state="draft")
    return binding_for(row, SubjectKind.ROLE_ASSIGNMENT)


def _values(owner, subject, as_of):
    return dict(actor_id=owner.pk, subject=subject, derivations={"age": {"source": {"kind": "inline_dob", "date_of_birth": "2004-05-12"},
                "reviewed_event_date_revision": 7, "reviewed_as_of_date": as_of}}, visible_question_ids=("age",), form_sha256="a" * 64, canonical_answer_sha256="b" * 64)


def prepare(invoke, case, patch):
    from apps.events.answer_derivations.errors import DerivationError
    with _world(case) as (owner, space, event):
        subject = _subject(owner, event)
        for at in (case.bounds[1] - EDGE, case.bounds[1], case.bounds[1] + EDGE):
            freeze(patch, at)
            got = invoke(**_values(owner, subject, case.date.isoformat()))
            assert (got.expires_at, got.as_of_date) == (at + 60 * SEC, case.date), (case.name, at)
        utc_date = (event.starts_at.astimezone(dt_timezone.utc)).date()
        assert utc_date != case.date, case.name
        try:
            invoke(**_values(owner, subject, utc_date.isoformat()))
            refused = False
        except DerivationError:
            refused = True
        assert refused, case.name  # the review date is the event-zone day, never the UTC day


def _insert(owner, event, subject, prepared):
    from apps.events.answer_derivations.workflow import insert_prepared_locked
    from tests.events.programme.answer_derivations.conftest import locked
    with locked((owner, None, event.makerspace, event), subject) as locks:
        return insert_prepared_locked(prepared, actor_id=owner.pk, subject=subject, locks=locks, form_sha256="a" * 64, canonical_answer_sha256="b" * 64)


def insert(invoke, case, patch):
    from apps.events.answer_derivations.errors import DerivationError
    from apps.events.answer_derivations.preparation import prepare_derivations
    from tests.events.programme.answer_derivations.conftest import locked
    with _world(case) as (owner, space, event):
        subject = _subject(owner, event)
        start = case.bounds[1] - DAY
        for offset, dead in ((60 * SEC + EDGE, True), (60 * SEC, True), (60 * SEC - EDGE, False)):
            freeze(patch, start)
            prepared = prepare_derivations(**_values(owner, subject, case.date.isoformat()))
            freeze(patch, start + offset)
            try:
                with locked((owner, None, space, event), subject) as locks:
                    invoke(prepared, actor_id=owner.pk, subject=subject, locks=locks, form_sha256="a" * 64, canonical_answer_sha256="b" * 64)
                refused = False
            except DerivationError as error:
                assert error.detail["code"] == "save_preparation_expired", (case.name, offset)
                refused = True
            assert refused is dead, (case.name, offset)


def _locked_subject(owner, space, event, patch):
    from apps.events.answer_derivations.lifecycle import lock_subject_locked
    from apps.events.answer_derivations.preparation import prepare_derivations
    from tests.events.programme.answer_derivations.conftest import locked
    subject = _subject(owner, event)
    prepared = prepare_derivations(**_values(owner, subject, event.starts_at.astimezone(ZoneInfo("America/New_York")).date().isoformat()))
    _insert(owner, event, subject, prepared)
    with locked((owner, None, space, event), subject) as locks:
        lock_subject_locked(actor_id=owner.pk, subject=subject, locks=locks)
    return subject


def prepare_reopen(invoke, case, patch):
    with _world(case) as (owner, space, event):
        patch.setattr("apps.events.event_authority.require", lambda *args: None)
        subject = _locked_subject(owner, space, event, patch)
        for at in (case.bounds[1] - EDGE, case.bounds[1], case.bounds[1] + EDGE):
            freeze(patch, at)
            got = invoke(actor_id=owner.pk, subject=subject, reason="Correct an answer with its owner")
            assert got.expires_at == at + 60 * SEC, (case.name, at)


def reopen(invoke, case, patch):
    from apps.events.answer_derivations.errors import DerivationError
    from apps.events.answer_derivations.lifecycle import prepare_reopen as make
    from tests.events.programme.answer_derivations.conftest import locked
    with _world(case) as (owner, space, event):
        patch.setattr("apps.events.event_authority.require", lambda *args: None)
        subject = _locked_subject(owner, space, event, patch)
        start = case.bounds[1] - DAY
        for offset, dead in ((60 * SEC + EDGE, True), (60 * SEC, True), (60 * SEC - EDGE, False)):
            freeze(patch, start)
            prepared = make(actor_id=owner.pk, subject=subject, reason="Correct an answer with its owner")
            freeze(patch, start + offset)
            try:
                with locked((owner, None, space, event), subject) as locks:
                    invoke(prepared, actor_id=owner.pk, subject=subject, locks=locks)
                refused = False
            except DerivationError as error:
                assert error.detail["code"] == "save_preparation_expired", (case.name, offset)
                refused = True
            assert refused is dead, (case.name, offset)
            if not refused:
                break


def _k(module, name):
    return key(_A + module, name)


_ROWS = (("preparation", "prepare_derivations", prepare), ("workflow", "insert_prepared_locked", insert), ("lifecycle", "prepare_reopen", prepare_reopen),
         ("lifecycle", "reopen_subject_locked", reopen))
CASES = {_k(m, n): callable_case(_k(m, n), fn) for m, n, fn in _ROWS}
TRANSACTIONAL_CASES = set(CASES)
