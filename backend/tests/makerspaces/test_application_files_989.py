"""Decision 989: application-form FILE questions end to end (presign, complete, attach, serve, erase)."""
import hashlib
import io
from datetime import timedelta

import pytest
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.core.lock_order import lock_makerspace
from apps.audit.models import AuditLog
from apps.evidence import storage
from apps.forms_schema.validation import validate_form_schema
from apps.makerspaces import application_files as files
from apps.makerspaces import application_files_erase as erase
from apps.makerspaces import membership_admission_changes as changes
from apps.makerspaces import membership_services
from apps.makerspaces.membership_admission_settings import update_settings
from apps.makerspaces.models import MembershipApplicationFile as File, MembershipRequest
from tests.accounts.account_factories import make_staff
from tests.accounts.reauth_helpers import force_recent_authenticate
from tests.makerspaces.l4_helpers import features_on
from tests.makerspaces.test_membership_admission_matrix import _setup
from tests.makerspaces.test_membership_j1 import space as make_space, user

pytestmark = pytest.mark.django_db(transaction=True)

QUESTION = {"id": "doc", "type": "file", "label": "ID document", "required": True, "sensitive": True,
            "file": {"purpose": "application_form_file", "max_files": 1, "max_bytes_each": 50_000,
                     "mime_types": ["image/png", "application/pdf"]}}
TEXT = {"id": "why", "type": "short_text", "label": "Why join?", "required": False}
SCHEMA = validate_form_schema({"schema_version": 2, "form_id": "join", "revision": 1,
                               "questions": [TEXT, QUESTION]}, context="application")


def png(color=(10, 20, 30)):
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (8, 8), color).save(out, "PNG")
    return out.getvalue()


class Store:
    """An in-memory bucket behind the storage seams the feature uses."""

    def __init__(self):
        self.objects, self.presigned = {}, []

    def install(self, monkeypatch):
        from apps.card_designs import storage as card_storage

        def presign(key, content_type, max_bytes=None, *, exact_bytes=None):
            self.presigned.append((key, content_type, exact_bytes))
            return {"url": "https://storage.example/" + storage.staging_key(key), "method": "PUT", "headers": {}}

        class Signer:
            def generate_presigned_url(_self, method, Params, ExpiresIn):  # noqa: N803 - boto signature
                self.signed = (Params, ExpiresIn)
                return f"https://signed.example/{Params['Key']}?ttl={ExpiresIn}"

        monkeypatch.setattr(storage, "presigned_upload", presign)
        monkeypatch.setattr(storage, "object_size", lambda key: len(self.objects[key]) if key in self.objects else None)
        monkeypatch.setattr(storage, "delete_object", lambda key: self.objects.pop(key, None) or True)
        monkeypatch.setattr(storage, "_client", lambda: None)
        monkeypatch.setattr(storage, "_public_client", lambda: Signer())
        monkeypatch.setattr(card_storage, "get_bytes", lambda key, limit=0: self.objects.get(key))
        monkeypatch.setattr(card_storage, "put_bytes", lambda key, data, ct: self.objects.__setitem__(key, data) or len(data))
        return self


@pytest.fixture
def store(monkeypatch):
    return Store().install(monkeypatch)


def world(order="submit_first"):
    space, actor, applicant, plan, _ = _setup("approval")
    features_on(space, "ask_changes", "application_form")
    update_settings(actor, space, {"application_schema": SCHEMA})
    space.refresh_from_db()
    return space, actor, applicant


def stage(store, user, space, data, mime="image/png", question=None):
    """Presign and put the bytes on the staged key; returns the question and the complete() arguments."""
    question = question or files.file_question(SCHEMA, "doc")
    payload = files.create_upload(user, space, question, size=len(data), content_type=mime)
    store.objects[storage.staging_key(f"application-files/{space.pk}/{payload['file_key']}")] = data
    return question, {"file_key": payload["file_key"], "size": len(data), "content_type": mime}


def upload(store, applicant, space, data=None, question=None):
    """Presign + put + complete; returns the answer reference."""
    question, args = stage(store, applicant, space, data or png(), question=question)
    done = files.complete(applicant, space, question, **args)
    return {"asset_id": done["asset_id"], "generation": done["generation"], "sha256": done["sha256"]}


def apply(applicant, space, reference, **extra):
    membership_services.request_membership(applicant, space, application_answers={"doc": [reference], **extra})
    return MembershipRequest.objects.get(makerspace=space, user=applicant)


def codes(error):
    return error.value.detail.get("code") if isinstance(error.value.detail, dict) else None


def test_presign_signs_only_the_staging_key_creates_no_row_and_binds_size_and_type(store):
    space, _, applicant = world()
    data = png()
    payload = files.create_upload(applicant, space, files.file_question(SCHEMA, "doc"), size=len(data),
                                  content_type="image/png")
    key = f"application-files/{space.pk}/{payload['file_key']}"
    assert payload["file_key"].startswith(f"{applicant.pk}-") and store.presigned == [(key, "image/png", len(data))]
    assert payload["url"].endswith("staging/" + key)
    assert not File.objects.exists() and store.objects == {}  # a presign writes no row and no final object
    assert AuditLog.objects.filter(action="membership.application_file_uploaded", makerspace=space).count() == 0  # audited when the upload completes, not at presign


@pytest.mark.parametrize("size, mime", [(60_000, "image/png"), (100, "image/jpeg"), (0, "image/png"), (100, "text/html")])
def test_presign_refuses_size_and_type_outside_the_question(store, size, mime):
    space, _, applicant = world()
    with pytest.raises(ValidationError) as error:
        files.create_upload(applicant, space, files.file_question(SCHEMA, "doc"), size=size, content_type=mime)
    assert codes(error) == "application_file_invalid" and not store.presigned


def test_presign_refuses_a_question_that_takes_no_file_or_does_not_exist(store):
    for question_id in ("why", "ghost"):
        with pytest.raises(ValidationError) as error:
            files.file_question(SCHEMA, question_id)
        assert codes(error) == "application_file_question_invalid"
    staff_only = {**QUESTION, "id": "hidden", "visibility": "server"}
    with pytest.raises(ValidationError):
        files.file_question({"questions": [staff_only]}, "hidden")


def test_a_person_holds_at_most_ten_unattached_uploads(store):
    space, _, applicant = world()
    for _ in range(files.MAX_PENDING):
        upload(store, applicant, space)
    with pytest.raises(ValidationError) as error:
        files.create_upload(applicant, space, files.file_question(SCHEMA, "doc"), size=10, content_type="image/png")
    assert codes(error) == "application_file_limit"


def test_complete_decodes_hashes_and_promotes_once_then_replays(store):
    space, _, applicant = world()
    data = png()
    reference = upload(store, applicant, space, data)
    row = File.objects.get(pk=reference["asset_id"])
    assert row.state == "ready" and row.sha256 == hashlib.sha256(data).hexdigest() == reference["sha256"]
    assert row.canonical_mime == "image/png" and row.actual_bytes == len(data) and row.scan_status == "skipped"
    assert store.objects == {row.object_key: data}  # the final key holds the bytes, the staged copy is gone
    again = files.complete(applicant, space, files.file_question(SCHEMA, "doc"), file_key=row.object_key.rsplit("/", 1)[1],
                           size=len(data), content_type="image/png")
    assert again["sha256"] == row.sha256 and store.objects == {row.object_key: data}
    assert AuditLog.objects.filter(action="membership.application_file_uploaded", makerspace=space).count() == 1  # once; a replay adds none


def test_complete_refuses_wrong_size_bytes_that_are_not_the_declared_type_and_unstaged_keys(store):
    space, _, applicant = world()
    question = files.file_question(SCHEMA, "doc")
    payload = files.create_upload(applicant, space, question, size=500, content_type="image/png")
    staged = storage.staging_key(f"application-files/{space.pk}/{payload['file_key']}")
    store.objects[staged] = png()  # not 500 bytes
    with pytest.raises(ValidationError) as error:
        files.complete(applicant, space, question, file_key=payload["file_key"], size=500, content_type="image/png")
    assert codes(error) == "application_file_size_mismatch" and staged not in store.objects
    fake = b"<html>" + b"x" * 200
    question, args = stage(store, applicant, space, fake)
    with pytest.raises(ValidationError) as error:
        files.complete(applicant, space, question, **args)
    assert codes(error) == "application_file_invalid" and not File.objects.exists()
    nothing = files.create_upload(applicant, space, question, size=10, content_type="image/png")
    with pytest.raises(ValidationError) as error:
        files.complete(applicant, space, question, file_key=nothing["file_key"], size=10, content_type="image/png")
    assert codes(error) == "application_file_not_uploaded"
    with pytest.raises(ValidationError) as error:  # a key of another owner, or not a key at all
        files.complete(applicant, space, question, file_key=f"{applicant.pk + 1}-{'a' * 32}", size=10, content_type="image/png")
    assert codes(error) == "application_file_not_uploaded"


def test_complete_cannot_claim_a_staged_file_that_belongs_to_another_person(store):
    space, _, applicant = world()
    question, args = stage(store, applicant, space, png())
    done = files.complete(applicant, space, question, **args)
    with pytest.raises(ValidationError):
        files.complete(user("intruder"), space, question, **args)
    assert File.objects.get(pk=done["asset_id"]).owner_id == applicant.pk


def test_submit_binds_the_upload_once_and_stores_a_reference_only(store):
    space, _, applicant = world()
    reference = upload(store, applicant, space)
    row = apply(applicant, space, reference, why="because")
    asset = File.objects.get(pk=reference["asset_id"])
    assert asset.state == "attached" and asset.request_id == row.pk and asset.expires_at is None
    stored = row.application_answers
    assert str(reference["asset_id"]) in stored and reference["sha256"] in stored and "ID document" in stored
    assert AuditLog.objects.filter(action="membership.application_file_attached", target_id=str(row.pk)).count() == 1
    assert not any(key.startswith("staging/") for key in store.objects)


def test_submit_refuses_a_forged_reference_a_strangers_file_and_a_missing_required_file(store):
    space, _, applicant = world()
    mine = upload(store, applicant, space)
    stranger = user("file-stranger")
    theirs = upload(store, stranger, space)
    for bad in ({**mine, "sha256": "0" * 64}, {**mine, "generation": 2}, {**mine, "asset_id": mine["asset_id"] + 999},
                theirs):
        with pytest.raises(ValidationError):
            membership_services.request_membership(applicant, space, application_answers={"doc": [bad]})
        assert not MembershipRequest.objects.filter(user=applicant).exists()
    with pytest.raises(ValidationError):
        membership_services.request_membership(applicant, space, application_answers={"why": "no file"})
    assert File.objects.get(pk=mine["asset_id"]).state == "ready"  # nothing was bound by the refusals


def test_a_file_cannot_be_used_for_another_question_or_attached_twice(store):
    space, actor, applicant = world()
    second = {**QUESTION, "id": "doc2", "required": False}
    schema = validate_form_schema({"schema_version": 2, "form_id": "join", "revision": 2,
                                   "questions": [QUESTION, second]}, context="application")
    update_settings(actor, space, {"application_schema": schema})
    reference = upload(store, applicant, space)
    with pytest.raises(ValidationError):
        membership_services.request_membership(applicant, space, application_answers={"doc": [reference], "doc2": [reference]})
    row = apply(applicant, space, reference)
    other = user("second-applicant")
    with pytest.raises(ValidationError):
        membership_services.request_membership(other, space, application_answers={"doc": [reference]})
    assert File.objects.get(pk=reference["asset_id"]).request_id == row.pk


def test_resubmission_replaces_a_file_and_the_old_bytes_go(store):
    space, actor, applicant = world()
    first = upload(store, applicant, space, png((1, 2, 3)))
    row = apply(applicant, space, first)
    sent = changes.request_changes(actor, row, "Please send a clearer scan")
    second = upload(store, applicant, space, png((9, 9, 9)))
    changes.resubmit(applicant, sent, {"doc": [second]})
    new = File.objects.get(pk=second["asset_id"])
    assert new.state == "attached" and new.request_id == row.pk
    # the replaced file is marked inside the transaction and its bytes go when it commits
    assert not File.objects.filter(pk=first["asset_id"]).exists()
    assert list(store.objects) == [new.object_key]
    assert AuditLog.objects.filter(action="membership.application_file_removed", makerspace=space).count() == 1
    # keeping the same reference on a resubmission is allowed and changes nothing
    sent_again = changes.request_changes(actor, MembershipRequest.objects.get(pk=row.pk), "One more thing")
    changes.resubmit(applicant, sent_again, {"doc": [second]})
    assert File.objects.get(pk=second["asset_id"]).state == "attached"


def test_walk_in_desk_upload_binds_to_the_new_application_and_becomes_the_applicants(store):
    from apps.makerspaces.membership_admission_direct import admit_walk_in
    space, actor, applicant = world()
    reference = upload(store, actor, space)  # staged under the staff member: the person does not exist yet
    with transaction.atomic():
        lock_makerspace(space.pk, role="write")  # the walk-in route takes the space first
        admit_walk_in(actor, space, applicant, {"doc": [reference]})
    row = File.objects.get(pk=reference["asset_id"])
    assert row.state == "attached" and row.owner_id == applicant.pk and row.request.user_id == applicant.pk
    attached = AuditLog.objects.get(action="membership.application_file_attached", target_id=str(row.request_id))
    assert attached.actor_id == actor.pk and attached.meta.get("by_staff") is True


def test_a_desk_upload_cannot_be_attached_by_another_staff_member_or_the_applicant(store):
    from apps.makerspaces.membership_admission_direct import admit_walk_in
    space, actor, applicant = world()
    reference = upload(store, actor, space)
    other = make_staff(space, username="other-desk", email="other-desk@example.test", password="password")
    with pytest.raises(ValidationError):
        admit_walk_in(other, space, applicant, {"doc": [reference]})
    with pytest.raises(ValidationError):
        membership_services.request_membership(applicant, space, application_answers={"doc": [reference]})
    assert File.objects.get(pk=reference["asset_id"]).state == "ready"


def test_walk_in_file_routes_need_the_desk_action_and_share_the_lifecycle(store):
    space, actor, _ = world()
    body = {"question_id": "doc", "size": len(png()), "content_type": "image/png"}
    client = staff_client(actor)
    created = client.post(reverse("admin-walk-in-file-presign", args=[space.pk]), body, format="json")
    assert created.status_code == 201, created.content
    store.objects[storage.staging_key(f"application-files/{space.pk}/{created.json()['file_key']}")] = png()
    done = client.post(reverse("admin-walk-in-file-complete", args=[space.pk]),
                       {**body, "file_key": created.json()["file_key"]}, format="json")
    assert done.status_code == 200 and File.objects.get(pk=done.json()["asset_id"]).owner_id == actor.pk
    assert AuditLog.objects.filter(action="membership.application_file_uploaded", actor=actor).exists()
    plain = staff_client(user("not-staff"))
    assert plain.post(reverse("admin-walk-in-file-presign", args=[space.pk]), body, format="json").status_code in (401, 403, 404)
    assert APIClient().post(reverse("admin-walk-in-file-presign", args=[space.pk]), body, format="json").status_code in (401, 403)


def test_only_attached_files_of_retained_applications_travel_and_the_rest_are_purge_only(store):
    from apps.makerspaces.storage_keys_application_files import collect_application_file_keys
    from apps.tenant_migration.admission import export_row_policy
    space, actor, applicant = world()
    attached = upload(store, applicant, space)
    row = apply(applicant, space, attached)
    loose = upload(store, user("loose-uploader"), space)
    keys = []
    collect_application_file_keys(space, keys.append, include_coordination=False)
    assert keys == []  # the application is still open, so an import drops it and its file
    MembershipRequest.objects.filter(pk=row.pk).update(state="revoked")
    collect_application_file_keys(space, keys.append, include_coordination=False)
    assert keys == [File.objects.get(pk=attached["asset_id"]).object_key]
    every = []
    collect_application_file_keys(space, every.append)
    assert len(every) == 4 and any(k.startswith("staging/") for k in every)
    assert export_row_policy("makerspaces.MembershipApplicationFile", File.objects.get(pk=loose["asset_id"])) == (False, False)


def test_walk_in_file_routes_answer_404_module_disabled_when_membership_is_off_after_the_authority_checks(store):
    """Decision 1000: an explicit membership gate, ordered after authority and before body validation."""
    space, actor, _ = world()
    body = {"question_id": "doc", "size": len(png()), "content_type": "image/png"}
    space.enabled_modules = [m for m in space.enabled_modules if m != "membership"]
    space.save(update_fields=["enabled_modules"])
    client = staff_client(actor)
    for name, payload in (("admin-walk-in-file-presign", body), ("admin-walk-in-file-complete", {})):
        response = client.post(reverse(name, args=[space.pk]), payload, format="json")
        assert response.status_code == 404 and response.json().get("code") == "module_disabled", (name, response.content)
        plain = staff_client(user("not-staff-off-" + name[-8:]))
        assert plain.post(reverse(name, args=[space.pk]), payload, format="json").status_code in (401, 403, 404)
        assert APIClient().post(reverse(name, args=[space.pk]), payload, format="json").status_code in (401, 403)
    assert not File.objects.filter(owner=actor).exists()


def staff_client(actor):
    client = APIClient()
    force_recent_authenticate(client, actor)
    return client


def test_reviewer_gets_a_short_lived_download_link_and_every_open_is_audited(store):
    space, actor, applicant = world()
    reference = upload(store, applicant, space)
    row = apply(applicant, space, reference)
    url = reverse("admin-membership-request-file", args=[row.pk, reference["asset_id"]])
    response = staff_client(actor).get(url)
    assert response.status_code == 200
    body = response.json()
    assert body["content_type"] == "image/png" and body["expires_in"] <= 300 and body["url"].startswith("https://signed.example/")
    params, ttl = store.signed
    assert params["ResponseContentDisposition"].startswith("attachment;") and params["ResponseContentType"] == "image/png"
    assert AuditLog.objects.filter(action="membership.application_file_viewed", actor=actor, target_id=str(row.pk)).exists()


def test_reviewer_routes_refuse_other_spaces_missing_action_and_mismatched_files(store):
    space, actor, applicant = world()
    reference = upload(store, applicant, space)
    row = apply(applicant, space, reference)
    url = reverse("admin-membership-request-file", args=[row.pk, reference["asset_id"]])
    other_space = make_space("other-file-space")
    outsider = make_staff(other_space, username="file-outsider", email="file-outsider@example.test", password="password")
    assert staff_client(outsider).get(url).status_code == 404
    limited = make_staff(space, username="file-limited", role_slug="inventory_manager",
                         email="file-limited@example.test", password="password")
    assert staff_client(limited).get(url).status_code in (403, 404)
    assert staff_client(actor).get(reverse("admin-membership-request-file", args=[row.pk, reference["asset_id"] + 77])).status_code == 404
    other = apply_other_request(space, store)
    assert staff_client(actor).get(reverse("admin-membership-request-file", args=[other.pk, reference["asset_id"]])).status_code == 404
    assert APIClient().get(url).status_code in (401, 403)
    assert not AuditLog.objects.filter(action="membership.application_file_viewed").exists()


def test_reviewer_file_route_answers_404_module_disabled_when_membership_is_off(store):
    space, actor, applicant = world()
    reference = upload(store, applicant, space)
    row = apply(applicant, space, reference)
    url = reverse("admin-membership-request-file", args=[row.pk, reference["asset_id"]])
    space.enabled_modules = [m for m in space.enabled_modules if m != "membership"]
    space.save(update_fields=["enabled_modules"])
    response = staff_client(actor).get(url)
    assert response.status_code == 404 and response.json().get("code") == "module_disabled", response.content
    assert not AuditLog.objects.filter(action="membership.application_file_viewed").exists()


def apply_other_request(space, store):
    person = user("other-applicant-view")
    return apply(person, space, upload(store, person, space))


def test_applicant_reads_only_their_own_upload_through_a_signed_link(store):
    space, _, applicant = world()
    reference = upload(store, applicant, space)
    url = reverse("member-admission-file-link", args=[space.pk, reference["asset_id"]])
    own = APIClient()
    force_recent_authenticate(own, applicant)
    assert own.get(url).status_code == 200
    stranger = APIClient()
    force_recent_authenticate(stranger, user("link-stranger"))
    assert stranger.get(url).status_code == 404


def test_presign_complete_and_discard_routes(store):
    space, _, applicant = world()
    client = APIClient()
    force_recent_authenticate(client, applicant)
    body = {"question_id": "doc", "size": len(png()), "content_type": "image/png"}
    created = client.post(reverse("member-admission-file-presign", args=[space.pk]), body, format="json")
    assert created.status_code == 201, created.content
    data = created.json()
    assert data["method"] == "PUT" and data["expected_bytes"] == len(png()) and "asset_id" not in data
    refused = client.post(reverse("member-admission-file-presign", args=[space.pk]),
                          {**body, "question_id": "why"}, format="json")
    assert refused.status_code == 400 and refused.json()["code"] == "application_file_question_invalid"
    store.objects[storage.staging_key(f"application-files/{space.pk}/{data['file_key']}")] = png()
    done = client.post(reverse("member-admission-file-complete", args=[space.pk]),
                       {**body, "file_key": data["file_key"]}, format="json")
    assert done.status_code == 200 and done.json()["state"] == "ready" and len(done.json()["sha256"]) == 64
    deleted = client.delete(reverse("member-admission-file", args=[space.pk, done.json()["asset_id"]]))
    assert deleted.status_code == 204
    assert not File.objects.exists() and store.objects == {}


def test_presign_for_a_request_waits_for_an_editable_state_and_is_the_owners(store):
    space, actor, applicant = world()
    row = apply(applicant, space, upload(store, applicant, space))
    client = APIClient()
    force_recent_authenticate(client, applicant)
    body = {"question_id": "doc", "size": 100, "content_type": "image/png", "request_id": row.pk}
    closed = client.post(reverse("member-admission-file-presign", args=[space.pk]), body, format="json")
    assert closed.status_code == 400 and closed.json()["code"] == "application_file_closed"
    changes.request_changes(actor, row, "again")
    assert client.post(reverse("member-admission-file-presign", args=[space.pk]), body, format="json").status_code == 201
    thief = APIClient()
    force_recent_authenticate(thief, user("presign-thief"))
    assert thief.post(reverse("member-admission-file-presign", args=[space.pk]), body, format="json").status_code == 404


def test_erasure_deletes_every_file_of_the_person_and_keeps_others(store):
    space, _, applicant = world()
    mine = upload(store, applicant, space)
    apply(applicant, space, mine)
    other = user("keeps-file")
    kept = upload(store, other, space)
    assert erase.erase_for_user(space.pk, applicant, reason="erasure") == 1
    assert not File.objects.filter(pk=mine["asset_id"]).exists() and File.objects.filter(pk=kept["asset_id"]).exists()
    assert len(store.objects) == 1
    assert AuditLog.objects.filter(action="membership.application_file_removed").count() == 1


def test_a_storage_outage_leaves_the_row_marked_for_the_sweep(store, monkeypatch):
    space, _, applicant = world()
    reference = upload(store, applicant, space)
    apply(applicant, space, reference)
    monkeypatch.setattr(storage, "delete_object", lambda key: False)
    erase.erase_for_user(space.pk, applicant, reason="erasure")
    assert erase.purge_pending() == 0 and File.objects.get(pk=reference["asset_id"]).state == "deleting"
    monkeypatch.setattr(storage, "delete_object", lambda key: store.objects.pop(key, None) or True)
    assert erase.run_sweep()["deleted"] == 1 and not File.objects.exists()


def test_sweep_drops_abandoned_uploads_and_files_of_ended_applications_after_retention(store):
    space, actor, applicant = world()
    abandoned = upload(store, user("sweep-abandoner"), space)
    File.objects.filter(pk=abandoned["asset_id"]).update(expires_at=timezone.now() - timedelta(minutes=1))
    kept = upload(store, user("kept-ready"), space)
    reference = upload(store, applicant, space)
    row = apply(applicant, space, reference)
    membership_services.revoke_request(actor, row, "no")
    assert erase.run_sweep()["marked"] == 1  # only the abandoned upload so far
    assert not File.objects.filter(pk=abandoned["asset_id"]).exists()
    assert File.objects.filter(pk=reference["asset_id"]).exists()
    MembershipRequest.objects.filter(pk=row.pk).update(updated_at=timezone.now() - timedelta(days=erase.retention_days() + 1))
    assert erase.run_sweep()["marked"] == 1
    assert [f.pk for f in File.objects.all()] == [kept["asset_id"]]


@pytest.mark.parametrize("state", ["quiesced", "read_only"])
def test_sweep_skips_marking_and_deleting_files_in_a_gated_tenant(store, state):
    from tests.write_admission_census.race import change_state

    space, _, applicant = world()
    other = make_space("application-files-sweep-open")
    expired = timezone.now() - timedelta(minutes=1)
    stale = File.objects.get(pk=upload(store, applicant, space)["asset_id"])
    pending = File.objects.get(pk=upload(store, applicant, space)["asset_id"])
    open_file = File.objects.get(pk=upload(store, applicant, other)["asset_id"])
    File.objects.filter(pk__in=[stale.pk, open_file.pk]).update(expires_at=expired)
    File.objects.filter(pk=pending.pk).update(state=File.State.DELETING)
    space.refresh_from_db()
    used = space.storage_bytes_used
    change_state(space.pk, state)

    assert erase.run_sweep()["marked"] == 1
    stale.refresh_from_db()
    pending.refresh_from_db()
    assert (stale.state, pending.state) == (File.State.READY, File.State.DELETING)
    assert set(store.objects) == {stale.object_key, pending.object_key}
    space.refresh_from_db()
    other.refresh_from_db()
    assert (space.storage_bytes_used, other.storage_bytes_used) == (used, 0)
    assert not File.objects.filter(pk=open_file.pk).exists()


def test_the_application_builder_accepts_a_sensitive_application_file_and_refuses_others():
    from rest_framework import serializers
    from apps.forms_schema.serializers import CustomFormSchemaField
    field = CustomFormSchemaField(schema_context="application")
    raw = {"schema_version": 2, "form_id": "f", "revision": 1, "questions": [QUESTION]}
    assert field.to_internal_value(raw)["questions"][0]["file"]["purpose"] == "application_form_file"
    insensitive = {**raw, "questions": [{**QUESTION, "sensitive": False}]}
    with pytest.raises(serializers.ValidationError):
        field.to_internal_value(insensitive)
    wrong_purpose = {**raw, "questions": [{**QUESTION, "file": {**QUESTION["file"], "purpose": "stage_form_file"}}]}
    with pytest.raises(serializers.ValidationError):
        field.to_internal_value(wrong_purpose)
    with pytest.raises(serializers.ValidationError):  # no context at all: a file question stays illegal elsewhere
        CustomFormSchemaField().to_internal_value(raw)


def test_a_space_whose_files_cannot_be_marked_does_not_hold_up_the_others(monkeypatch):
    from apps.operations import sweep_isolation

    spaces = [make_space(f"application-files-turn-{number}") for number in range(3)]
    owner, ended = user("sweep-turn"), timezone.now() - timedelta(minutes=1)
    for space in spaces:
        File.objects.create(makerspace=space, owner=owner, question_id="q", expected_bytes=1, actual_bytes=1,
                            declared_mime="application/pdf", canonical_mime="application/pdf", sha256="a" * 64,
                            scan_status="clean", object_key=f"application-files/{space.pk}/turn", expires_at=ended)
    broken, real, purged = spaces[1], erase.mark, []

    def mark(row, **kwargs):
        if row.makerspace_id == broken.pk:
            raise RuntimeError("broken space")
        return real(row, **kwargs)

    monkeypatch.setattr(erase, "mark", mark)
    monkeypatch.setattr(erase, "purge_pending", lambda *_args, **_kwargs: purged.append(1) or 0)
    with sweep_isolation.collect() as failures:
        assert erase.run_sweep()["marked"] == 2
    assert purged  # the pending deletions still run
    assert failures.summary == "failed=1 job=makerspaces.application_file_sweep first_error=RuntimeError"
    assert list(File.objects.exclude(state=File.State.DELETING).values_list("makerspace_id", flat=True)) == [broken.pk]
