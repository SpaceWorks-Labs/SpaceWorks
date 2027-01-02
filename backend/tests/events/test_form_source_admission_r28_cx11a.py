"""R16: each independent form engine keeps its real source's complete admission."""
from types import SimpleNamespace
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from django.urls import reverse
from django.utils import timezone

from apps.core.lock_order import makerspace_write_boundary
from apps.accounts.saved_details import intents
from apps.accounts.saved_details.models import SavedDetailUpdateIntent
from apps.encryption import account_services
from apps.encryption.models import AccountPiiKey
from apps.events import inline_forms
from apps.events.models import EventRegistration, HackathonApplication, HackathonCocRevision
from apps.events.programme import prepared_forms
from apps.events.staged_forms import inline_submission, response_workflow
from apps.events.staged_forms.response_models import StageFormAssignment, StageFormResponseRevision
from apps.audit.models import AuditLog
from tests.accounts.account_factories import make_membership
from tests.event_reimbursements.conftest import cmd, make_world  # noqa: F401
from tests.event_reimbursements.helpers import block
from tests.events.route_helpers_cx11a_a3 import send
from tests.events.staged_forms.conftest import definition, payload
from tests.events.test_certificate_preparation_boundary_r25_cx11a import encrypted, block_preparation, no_custody
from tests.events.test_preparation_refusals_r16_cx11a import retained
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def snapshot(world):
    return (retained(world.space), list(AccountPiiKey.objects.order_by("pk").values()),
        list(SavedDetailUpdateIntent.objects.order_by("pk").values()),
        list(StageFormAssignment.objects.order_by("pk").values()),
        list(StageFormResponseRevision.objects.order_by("pk").values()))


def signup(make_world, settings, native, *, application, base_save=False, child=False, programme="events.hackathons"):
    settings.ACCOUNT_SAVED_DETAILS_ENABLED = True
    settings.ACCOUNT_PII_KEY_BROKER = "local"
    settings.ACCOUNT_PII_MASTER_KEY = Fernet.generate_key().decode()
    settings.ACCOUNT_PII_MASTER_KEY_PREVIOUS = ""
    world = make_world(hackathon=application)
    world.space.enabled_modules += ["membership", "member_accounts"]
    world.space.enabled_features = sorted((set(world.space.enabled_features) - {
        "events.hackathons", "events.applications"}) | ({programme} if application else set()))
    world.space.save(update_fields=["enabled_modules", "enabled_features"])
    make_membership(world.owner, world.space)
    world.event.registration_audience = "members"
    question = {"id": "name", "type": "short_text", "label": "Name", "required": True, "profile_field_key": "name"}
    schema = {"schema_version": 2, "form_id": str(uuid4()), "revision": 1,
              "questions": [question] if base_save else []}
    if not application:
        world.event.custom_form = schema
    world.event.save(update_fields=["registration_audience", "custom_form"])
    if application:
        schema = world.event.hackathon_config.application_form
    data = cmd(event_date_revision=world.event.event_date_revision,
        form={key: schema[key] for key in ("schema_version", "form_id", "revision")},
        answers={"name": "Maker R28"} if base_save else {}, derivations={},
        save_choices={"name": True} if base_save else {}, saved_detail_versions={"name": 0} if base_save else {},
        coc={"revision": 1, "accepted": True})
    if not application:
        data.pop("expected_version")
        data.pop("coc")
    else:
        HackathonCocRevision.objects.get_or_create(event=world.event, revision=1, defaults={"body": "R28 conduct"})
    if child:
        row = definition(SimpleNamespace(event=world.event, now=timezone.now()), questions=[question])
        data["stage_forms"] = [payload(row, answers={"name": "Maker R28"}, save_choices={"name": True},
                                      saved_detail_versions={"name": 0})]
    client = member_client(world.owner, native)
    def invoke():
        if application:
            return send(client, "member-application-submit", {"makerspace_id": world.space.pk,
                "pk": world.event.pk}, data)
        return client.post(reverse("public-event-register", kwargs={"makerspace_slug": world.space.slug,
            "public_token": world.event.public_token}), data, format="json")
    return world, data, invoke


def refuse_at_engine(world, invoke, module, name, key, monkeypatch):
    original, switched, frozen, attempts = getattr(module, name), [], [], []
    def changed(*args, **kwargs):
        field = "enabled_features" if "." in key else "enabled_modules"
        before = list(getattr(world.space, field))
        setattr(world.space, field, [value for value in before if value != key])
        with makerspace_write_boundary((world.space.pk,), role="write", pii_tenants=()):
            world.space.save(update_fields=[field])
        switched.append((field, before))
        frozen.append(snapshot(world))
        with monkeypatch.context() as blocked:
            calls = block_preparation(blocked, world)
            def forbidden(*args, **kwargs):
                calls.append("private form/account preparation")
                pytest.fail("Refused source reached private form/account preparation")
            for owner, attribute in ((prepared_forms, "prepare_derivations"),
                    (prepared_forms, "prepare_saved_detail_intent"), (response_workflow, "prepare_saved_detail_intent"),
                    (intents, "prepare_account_key"), (account_services, "prepare_account_key")):
                blocked.setattr(owner, attribute, forbidden)
            attempts.append(calls)
            with no_writes(http=True):
                return original(*args, **kwargs)
    with monkeypatch.context() as timing:
        timing.setattr(module, name, changed)
        expected = ((409, "reimbursement_unavailable") if key == "event_reimbursements" else
                    (404, "not_found") if key.startswith("events.") else (403, "membership_required"))
        assert response_pair(invoke()) == expected
    assert len(switched) == 1 and attempts == [[]]
    assert snapshot(world) == frozen[0]
    assert AccountPiiKey.objects.filter(user=world.owner).count() == 0
    no_custody(world)
    field, before = switched[0]
    setattr(world.space, field, before)
    world.space.save(update_fields=[field])
    restored = invoke()
    assert response_pair(restored) == (201, None), restored.data
    assert EventRegistration.objects.filter(event=world.event, member=world.owner).count() == 1
    assert AccountPiiKey.objects.filter(user=world.owner).count() == 1
    assert SavedDetailUpdateIntent.objects.filter(user=world.owner).count() == 1
    no_custody(world)


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("cold", [False, True], ids=["legacy-no-key", "encrypted-cold-cache"])
@pytest.mark.parametrize("key", ["membership", "member_accounts", "event_reimbursements"])
def test_ordinary_base_engine_rechecks_audience_and_inline_children_before_private_work(
        make_world, settings, monkeypatch, native, cold, key):
    world, data, invoke = signup(make_world, settings, native, application=False, base_save=True)
    if key == "event_reimbursements":
        data["reimbursement_request"] = block(world)
    with encrypted(world, cold):
        refuse_at_engine(world, invoke, prepared_forms, "prepare", key, monkeypatch)
        intent = SavedDetailUpdateIntent.objects.get(user=world.owner)
        registration = EventRegistration.objects.get(event=world.event, member=world.owner)
        assert (intent.subject_kind, intent.subject_id) == ("registration", registration.pk)
        assert AuditLog.objects.filter(makerspace=world.space, actor=world.owner,
            action="event.registration_created", target_id=str(registration.pk)).count() == 1


INLINE_CASES = [(application, key) for application in (False, True)
    for key in ("membership", "member_accounts", "event_reimbursements", *(
        ("events.hackathons", "events.applications") if application else ()))]


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("cold", [False, True], ids=["legacy-no-key", "encrypted-cold-cache"])
@pytest.mark.parametrize("engine", ["inline", "stage"])
@pytest.mark.parametrize("application,key", INLINE_CASES)
def test_inline_and_stage_response_engines_keep_source_programme_audience_and_children(
        make_world, settings, monkeypatch, native, cold, engine, application, key):
    world, data, invoke = signup(make_world, settings, native, application=application, child=True,
        programme=key if key.startswith("events.") else "events.hackathons")
    if key == "event_reimbursements":
        data["reimbursement_request"] = block(world)
    module = inline_forms if engine == "inline" else inline_submission
    with encrypted(world, cold):
        refuse_at_engine(world, invoke, module, "prepare", key, monkeypatch)
        intent = SavedDetailUpdateIntent.objects.get(user=world.owner)
        assert intent.subject_kind == "stage_response" and intent.subject_id is not None
        assignment = StageFormAssignment.objects.get(event=world.event, owner_member=world.owner)
        assert (assignment.state, assignment.registration_id, assignment.response.pk) == (
            "completed", EventRegistration.objects.get(event=world.event, member=world.owner).pk, intent.subject_id)
        assert StageFormResponseRevision.objects.filter(response_id=intent.subject_id).count() == 1
        assert AuditLog.objects.filter(makerspace=world.space, actor=world.owner,
            action="event.stage_form.submitted", target_id=str(intent.subject_id)).count() == 1
        if application:
            app = HackathonApplication.objects.get(event=world.event, member=world.owner)
            assert app.registration_id == assignment.registration_id
            assert AuditLog.objects.filter(makerspace=world.space, actor=world.owner,
                action="event.hackathon.application_submitted", target_id=str(app.pk)).count() == 1
