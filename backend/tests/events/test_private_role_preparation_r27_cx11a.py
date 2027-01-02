"""The form engine rechecks its role owner before private source or account-key work."""
import json
from types import SimpleNamespace

from cryptography.fernet import Fernet
import pytest
from django.db import connection

from apps.accounts.saved_details.models import SavedDetailUpdateIntent
from apps.encryption.cache import dek_cache
from apps.encryption.models import AccountPiiKey
from apps.events.answer_derivations import crypto
from apps.events.answer_derivations.dates import event_date
from apps.events.answer_derivations.models import EventAnswerDerivation
from apps.events.answer_derivations.preparation import prepare_derivations
from apps.events.answer_derivations.subjects import binding_for
from apps.events.answer_derivations.workflow import insert_prepared_locked
from apps.events.contracts.subjects import SubjectKind
from apps.events.models import EventCommandReceipt
from apps.events.programme import prepared_forms
from apps.events.programme_locks import current_locks
from apps.events.services_write_boundary import write_boundary
from tests.events.admitted_setup_r41_cx11a import admitted
from tests.events.route_helpers_cx11a_a3 import audit, command, form_schema, model, personal, send, staff_world
from tests.events.test_certificate_preparation_boundary_r25_cx11a import encrypted, block_preparation, no_custody
from tests.events.test_preparation_refusals_r16_cx11a import retained
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def snapshot(space):
    return (retained(space), list(AccountPiiKey.objects.order_by("pk").values()),
        list(SavedDetailUpdateIntent.objects.order_by("pk").values()))


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("cold", [False, True], ids=["no-key-explicit-save", "cold-private-dob"])
@pytest.mark.parametrize("kind", ["volunteer", "mentor"])
def test_role_engine_refuses_a_switch_changed_after_outer_admission_then_restores(
        native, cold, kind, settings, monkeypatch):
    settings.PII_ENCRYPTION_ENABLED = False
    settings.ACCOUNT_SAVED_DETAILS_ENABLED = True
    settings.ACCOUNT_PII_KEY_BROKER = "local"
    settings.ACCOUNT_PII_MASTER_KEY = Fernet.generate_key().decode()
    settings.ACCOUNT_PII_MASTER_KEY_PREVIOUS = ""
    space, _, _, rows = staff_world(native)
    event, actor, row, posting = rows["event"], rows["membership"].user, rows["volunteer"], rows["posting"]
    client = personal(rows, native)
    if kind == "mentor":
        posting = model("EventRolePosting").objects.create(event=event, makerspace=space, role=kind,
            title="R27 mentor", opens_at=rows["posting"].opens_at, closes_at=event.ends_at)
        row = model("EventRoleAssignment").objects.create(event=event, makerspace=space,
            member=actor, posting=posting, role=kind, state="applied")
    posting.state = "open"
    schema = form_schema("r27-" + kind)
    # Fix pass 41 (fixture, not product): forms v2 questions require the "required" key
    # (apps/forms_schema/schema_v2.py); without it every save answered invalid_form_schema.
    schema["questions"] = [{"id": "school", "type": "short_text", "label": "Institution", "required": False,
        "profile_field_key": "institution"}]
    if cold:
        schema["questions"].append({"id": "age", "type": "age_at_event", "label": "Age", "required": False})
    posting.form_schema = schema
    posting.save(update_fields=["state", "form_schema"])
    row.state = "applied"
    row.answers = '{"version":2,"answers":[]}'
    row.save(update_fields=["state", "answers"])
    # Submission is already applied, so an edit can explicitly save a profile field.
    data = command(row.version, form={key: schema[key] for key in ("schema_version", "form_id", "revision")},
        answers={"school": "R27 Institute"}, derivations={}, save_choices={"institution": True},
        saved_detail_versions={"institution": 0}, event_date_revision=event.event_date_revision,
        coc={"revision": rows["config"].coc_revision, "accepted": True})
    kwargs = {"makerspace_id": space.pk, "pk": event.pk, "assignment_id": row.pk}
    world = SimpleNamespace(space=space)
    feature = "events.volunteering" if kind == "volunteer" else "events.mentoring"
    original, switched, frozen, attempts = prepared_forms.prepare, [], [], []
    with encrypted(world, cold):
        if cold:
            subject = binding_for(row, SubjectKind.ROLE_ASSIGNMENT)
            # Decision 591(g): the owner's DOB source is prepared under the role edit's real
            # owner admission (switch + standing), never by calling the engine unadmitted.
            owner = admitted(event, actor, command="contributions.role_workflow.edit",
                context={"feature": feature, "subject": subject},
                revalidate=lambda fresh: model("EventRoleAssignment").objects.get(pk=row.pk, event=fresh, member=actor))
            with owner:
                source = prepare_derivations(actor_id=actor.pk, subject=subject, derivations={"age": {
                "source": {"kind": "inline_dob", "date_of_birth": "2000-01-01"},
                "reviewed_event_date_revision": event.event_date_revision,
                "reviewed_as_of_date": event_date(event).isoformat()}}, visible_question_ids=("age",),
                form_sha256="a" * 64, canonical_answer_sha256="b" * 64)
            with write_boundary(event, lock_only_tenants=(),
                pii_tenants=(event.makerspace_id,), write_tenants=(event.makerspace_id,),
                actor=actor, account_ids=(actor.pk,)):
                insert_prepared_locked(source, actor_id=actor.pk, subject=subject, locks=current_locks(event.pk),
                    form_sha256="a" * 64, canonical_answer_sha256="b" * 64)
                row.answers = json.dumps({"version": 2, "answers": [
                    {"id": "age", "type": "age_at_event", "derivation_id": source.sources[0].pk}]})
                row.save(update_fields=["answers"])
        dek_cache.clear()
        def changed(**values):
            assert connection.get_autocommit() and not connection.in_atomic_block
            switched.append(disable(space, feature))
            frozen.append(snapshot(space))
            with monkeypatch.context() as blocked:
                calls = block_preparation(blocked, world)
                def forbidden(*args, **kwargs):
                    calls.append("private preparation")
                    pytest.fail("Disabled role reached private source or saved-detail preparation")
                blocked.setattr(prepared_forms, "prepare_derivations", forbidden)
                blocked.setattr(prepared_forms, "prepare_saved_detail_intent", forbidden)
                blocked.setattr(crypto, "decrypt_source", forbidden)
                attempts.append(calls)
                with no_writes(http=True):
                    return original(**values)
        with monkeypatch.context() as timing:
            timing.setattr(prepared_forms, "prepare", changed)
            assert response_pair(send(client, "member-role-application-detail", kwargs, data, "patch")) == (404, "feature_disabled")
        assert len(switched) == 1 and attempts == [[]]
        assert snapshot(space) == frozen[0]
        no_custody(world)
        restore(space, *switched[0])
        response = send(client, "member-role-application-detail", kwargs, data, "patch")
        assert response_pair(response) == (200, None), response.data
        row.refresh_from_db()
        assert (row.version, row.state) == (data["expected_version"] + 1, "applied")
        assert audit(rows, "event.programme.role.edit", row, actor).count() == 1
        assert EventCommandReceipt.objects.filter(event=event, actor=actor, operation_uuid=data["operation_id"]).count() == 1
        assert SavedDetailUpdateIntent.objects.filter(user_id=actor.pk, operation_uuid=data["operation_id"]).count() == 1
        assert AccountPiiKey.objects.filter(user_id=actor.pk, status="active").count() == 1
        assert EventAnswerDerivation.objects.filter(role_assignment=row).count() == int(cold)
        no_custody(world)
