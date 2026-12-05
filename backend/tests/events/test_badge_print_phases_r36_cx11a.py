"""Real print phases enter complete live admission before cold recipient reads."""
from contextlib import contextmanager
from types import SimpleNamespace
import hashlib

import pytest
from django.core.cache import cache
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.encryption.cache import dek_cache
from apps.encryption.crypto import is_envelope
from apps.encryption.models import MakerspaceEncryptionKey
from apps.events import services_capabilities
from apps.events.certificates import print_boundary, print_claims, print_workflow
from apps.events.certificates.print_models import BadgePrintJob
from apps.events.models import EventRegistration
from apps.events.submissions import pii
from tests.encryption.conftest import enabled_encryption
from tests.events.programme.certificates.test_print_policy import desk  # noqa: F401
from tests.events.preparation_helpers_r18_cx11a import block_all_preparation
from tests.events.test_authority_preparation_r35_cx11a import role, frozen
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]
PAYLOAD = b"immutable-rendered-pdf"
DIGEST = hashlib.sha256(PAYLOAD).hexdigest()


@pytest.fixture
def plaintext(settings):
    settings.PII_ENCRYPTION_ENABLED = False


@contextmanager
def recipients(world, registration, cold):
    with enabled_encryption():
        if cold:
            values = {field: getattr(registration, field) for field in ("name", "email", "phone")}
            with pii.prepare_documents(world.event.pk):
                for field, value in values.items():
                    setattr(registration, field, value)
                registration.save(update_fields=list(values))
            raw = EventRegistration.objects.filter(pk=registration.pk).values("name", "email", "phone").get()
            assert is_envelope(raw["name"])
            assert all(not value or is_envelope(value) for value in raw.values())
        assert MakerspaceEncryptionKey.objects.filter(makerspace=world.space).count() == int(cold)
        dek_cache.clear()
        try:
            yield
        finally:
            dek_cache.clear()


def phase_setup(job, actor, phase):
    if phase != "claim":
        job = print_claims.claim(job, actor)
    if phase == "finish":
        print_claims.reserve_pdf(job, actor, len(PAYLOAD), DIGEST)
    return job


def phase_call(job, actor, phase):
    if phase == "claim":
        return print_claims.claim(job, actor)
    if phase == "reserve":
        print_claims.reserve_pdf(job, actor, len(PAYLOAD), DIGEST)
        return BadgePrintJob.objects.get(pk=job.pk)
    return print_claims.finish(job, actor, len(PAYLOAD), DIGEST)


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("cold", [False, True], ids=["no-key", "encrypted-cold"])
@pytest.mark.parametrize("phase", ["claim", "reserve", "finish"])
@pytest.mark.parametrize("loss", ["authority", "events"])
def test_print_phase_live_admission_precedes_recipient_projection_and_all_preparation(
        plaintext, desk, monkeypatch, native, cold, phase, loss):
    event, actor, registration, job, values = desk
    world = SimpleNamespace(event=event, space=event.makerspace, actor=actor)
    job = phase_setup(job, actor, phase)
    client = client_for(actor, world.space, native)
    # The real HTTP create route resumes its existing job. Isolate one actual
    # phase so its refusal cannot be replaced by another phase/failure cleanup.
    monkeypatch.setattr(print_workflow, "create", lambda *args, **kwargs: job)
    monkeypatch.setattr(print_workflow, "render", lambda job, *, actor: phase_call(job, actor, phase))
    url = reverse("events-programme-admin-badge-print-create", kwargs={"pk": event.pk})
    def send():
        cache.clear()
        return client.post(url, values, format="json")
    original, observations, switches = services_capabilities.admit_capabilities, [], []
    def changed(target, command, **kwargs):
        if command != "certificates.print_boundary.print_command":
            return original(target, command, **kwargs)
        if loss == "authority":
            role(world, "inventory_manager")
        else:
            switches.append(disable(world.space, "events"))
        before = frozen(world)
        with monkeypatch.context() as blocked:
            calls = block_all_preparation(blocked)
            def private(*args, **kw):
                calls.append("recipient-projection")
                raise AssertionError("Refused print phase projected recipient PII")
            blocked.setattr(print_boundary, "prepare_scope", private)
            blocked.setattr(pii, "prepare_documents", private)
            observations.append((before, calls))
            with no_writes(http=True):
                return original(target, command, **kwargs)
    with recipients(world, registration, cold):
        with monkeypatch.context() as timing:
            early = []
            def premature(*args, **kwargs):
                early.append("recipient-projection")
                raise AssertionError("Print phase prepared names before shared admission")
            timing.setattr(print_boundary, "prepare_scope", premature)
            timing.setattr(services_capabilities, "admit_capabilities", changed)
            denied = send()
        assert response_pair(denied) == ((403, "permission_denied") if loss == "authority" else (404, "module_disabled")), denied.data
        assert len(observations) == 1 and observations[0][1] == [] and early == []
        assert frozen(world) == observations[0][0]
        if loss == "authority":
            role(world, "space_manager")
        else:
            restore(world.space, *switches[0])
        action = {"claim": "event.badge_print_claimed", "reserve": "event.badge_pdf_reserved", "finish": "event.badge_print_ready"}[phase]
        before = AuditLog.objects.filter(makerspace=world.space, action=action).count()
        restored = send()
        assert response_pair(restored) == (202, None), restored.data
        job.refresh_from_db()
        assert restored.data["job_id"] == job.pk
        assert job.state == ("ready" if phase == "finish" else "rendering")
        assert job.registration_ids == [registration.pk]
        assert AuditLog.objects.filter(makerspace=world.space, action=action).count() == before + 1
        if phase != "claim":
            assert (job.size_bytes, job.sha256) == (len(PAYLOAD), DIGEST)


def test_actorless_failure_never_prepares_names_and_requires_its_live_render_token(plaintext, desk, monkeypatch):
    from uuid import uuid4
    from apps.events.credentials.errors import ProgrammeConflict
    event, actor, _, job, _ = desk
    job = print_claims.claim(job, actor)
    def private(*args, **kwargs):
        raise AssertionError("Metadata-only failure attempted recipient projection")
    monkeypatch.setattr(print_boundary, "prepare_scope", private)
    valid = job.render_token
    job.render_token = uuid4()
    with no_writes(), pytest.raises(ProgrammeConflict) as exc:
        print_claims.fail(job)
    assert (exc.value.status_code, exc.value.get_codes()) == (409, "print_claim_changed")
    job.render_token = valid
    print_claims.fail(job)
    job.refresh_from_db()
    assert job.state == "failed"
    with no_writes():
        print_claims.fail(job)
    assert AuditLog.objects.filter(makerspace=event.makerspace, action="event.badge_print_failed").count() == 1


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("loss", ["authority", "events"])
def test_full_cold_print_route_renders_the_same_job_once_after_live_admission_is_restored(
        plaintext, desk, monkeypatch, native, loss):
    event, actor, registration, job, values = desk
    world = SimpleNamespace(space=event.makerspace, event=event, actor=actor)
    client = client_for(actor, world.space, native)
    url = reverse("events-programme-admin-badge-print-create", kwargs={"pk": event.pk})
    original, seen, switches, uploaded = services_capabilities.admit_capabilities, [], [], []
    def changed(target, command, **kwargs):
        if command != "certificates.print_boundary.print_command":
            return original(target, command, **kwargs)
        if loss == "authority":
            role(world, "inventory_manager")
        else:
            switches.append(disable(world.space, "events"))
        before = frozen(world)
        with monkeypatch.context() as blocked:
            calls = block_all_preparation(blocked)
            def private(*args, **kw):
                calls.append("private-recipient")
                raise AssertionError("Refused full print projected recipients")
            blocked.setattr(print_boundary, "prepare_scope", private)
            seen.append((before, calls))
            with no_writes(http=True):
                return original(target, command, **kwargs)
    def put(key, payload, mime):
        assert mime == "application/pdf" and payload.startswith(b"%PDF")
        uploaded.append((key, payload))
        return len(payload), hashlib.sha256(payload).hexdigest()
    monkeypatch.setattr(print_workflow.storage, "put", put)
    with recipients(world, registration, True):
        with monkeypatch.context() as timing:
            timing.setattr(services_capabilities, "admit_capabilities", changed)
            cache.clear()
            denied = client.post(url, values, format="json")
        assert response_pair(denied) == ((403, "permission_denied") if loss == "authority" else (404, "module_disabled")), denied.data
        assert len(seen) == 1 and seen[0][1] == [] and frozen(world) == seen[0][0] and uploaded == []
        if loss == "authority":
            role(world, "space_manager")
        else:
            restore(world.space, *switches[0])
        cache.clear()
        result = client.post(url, values, format="json")
        assert response_pair(result) == (202, None), result.data
        job.refresh_from_db()
        assert result.data["job_id"] == job.pk and job.state == "ready"
        assert len(uploaded) == 1 and uploaded[0][0] == job.object_key
        assert (job.size_bytes, job.sha256) == (len(uploaded[0][1]), hashlib.sha256(uploaded[0][1]).hexdigest())
        for action in ("event.badge_print_requested", "event.badge_print_claimed", "event.badge_pdf_reserved", "event.badge_print_ready"):
            assert AuditLog.objects.filter(makerspace=world.space, action=action).count() == 1
        assert AuditLog.objects.filter(makerspace=world.space, action="event.badge_print_failed").count() == 0
