"""backend-B22 F3: birth-date history written under an old key version keeps that version usable (PostgreSQL)."""

from types import SimpleNamespace

import pytest

from apps.encryption.crypto import PiiKeyReferenced
from apps.encryption.key_references import reference_to
from apps.encryption.rekey_rows import reencrypt_rows
from apps.encryption.models import MakerspaceEncryptionKey
from apps.encryption.services import disable_dek, rotate_dek
from apps.events.answer_derivations.lifecycle import lock_subject_locked, prepare_reopen, reopen_subject_locked
from apps.events.answer_derivations.models import EventAnswerDerivation
from apps.events.answer_derivations.serialization import owner_export
from apps.events.contracts.subjects import SubjectKind
from apps.events.contributions.models_roles import EventRoleAssignment

from .conftest import create_subject, insert, locked, prepare

pytestmark = pytest.mark.django_db(transaction=True)


def test_reopened_birth_date_history_blocks_disabling_its_key(age_world, monkeypatch):
    owner, _, space, _ = age_world
    _, subject = create_subject(age_world, SubjectKind.ROLE_ASSIGNMENT)
    insert(age_world, subject, prepare(age_world, subject))
    with locked(age_world, subject) as locks:
        lock_subject_locked(actor_id=owner.pk, subject=subject, locks=locks)
    monkeypatch.setattr("apps.events.event_authority.require", lambda *args: None)
    reopened = prepare_reopen(actor_id=owner.pk, subject=subject, reason="Correct an answer")
    with locked(age_world, subject) as locks:
        reopen_subject_locked(reopened, actor_id=owner.pk, subject=subject, locks=locks)
    rotate_dek(space.pk)
    insert(age_world, subject, prepare(age_world, subject, dob="2003-05-12"))
    row = EventAnswerDerivation.objects.get(role_assignment_id=subject.subject_id)
    # Rotation rewraps the answers row in its own job; only the history has no such job.
    reencrypt_rows(SimpleNamespace(makerspace_id=space.pk, to_version=2), EventRoleAssignment, [subject.subject_id])
    assert row.source_dob_envelope.startswith("pii:gcm:v1:2:")  # only the history still names version 1
    assert reference_to(space.pk, 1) == "events.EventAnswerDerivation.source_history"
    with pytest.raises(PiiKeyReferenced):
        disable_dek(space.pk, 1)
    assert MakerspaceEncryptionKey.objects.get(makerspace=space, version=1).status == "rotated"
    assert owner_export(actor_id=owner.pk, subject=subject)[0]["source_history"][0]["source_date_of_birth"] == "2004-05-12"
