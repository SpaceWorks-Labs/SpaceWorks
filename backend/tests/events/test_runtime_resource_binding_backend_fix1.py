"""Backend R1 findings 1-3: resource, raw-envelope and credential custody."""
import base64
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.utils import timezone

from apps.encryption import crypto
from apps.encryption.events_admission import EventsAdmissionRequired, issue_grant, strict_scope
from apps.events.credentials import crypto as credentials
from apps.events.hackathons.team_models import HackathonTeam, TeamComment
from apps.events.mentoring.models_queue import EventHelpComment, EventHelpRequest, EventHelpType
from apps.events.models import Event, EventRegistration
from tests.events.checkin_helpers import make_event, make_member, make_space, register
from tests.events.programme.mentoring.helpers import led_team

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
KEY = b"r" * 32


def grant(event=11, tenant=7, *, subject=("staff",), members=None):
    issue_grant(event_ids=(event,), tenant_ids=(tenant,), account_ids=(23, 24),
                subject=subject, capabilities=("events",), members=members)


def refused(call):
    with pytest.raises(EventsAdmissionRequired) as caught:
        call()
    assert (caught.value.status_code, caught.value.code) == (500, "events_admission_required")


def shared_row(kind, resource):
    event = Event(pk=11, makerspace_id=7)
    if kind == "team_comments":
        team = HackathonTeam(pk=resource, event=event, leader_id=23)
        return TeamComment(pk=resource + 100, team=team, author_id=24, encrypted_body="peer author"), "encrypted_body"
    request = EventHelpRequest(pk=resource, event=event, makerspace_id=7, raised_by_id=24, summary="peer summary")
    if kind == "help_summary":
        return request, "summary"
    return EventHelpComment(pk=resource + 100, event=event, makerspace_id=7,
                            request=request, author_id=24, body="peer comment"), "body"


@pytest.mark.parametrize("kind", ["team_comments", "help_summary", "help_comment"])
@pytest.mark.parametrize("cached", [False, True])
def test_shared_subject_opens_other_authors_only_on_the_addressed_resource(kind, cached, settings, monkeypatch):
    settings.PII_ENCRYPTION_ENABLED = cached
    own, field = shared_row(kind, 51)
    peer, _ = shared_row(kind, 52)
    if cached:
        own.__dict__["_pii_plain_values"] = {field: "cached shared text"}
        peer.__dict__["_pii_plain_values"] = {field: "cached peer secret"}
    loader = Mock(side_effect=AssertionError("unexpected key work"))
    monkeypatch.setattr("apps.encryption.mappers.get_dek", loader)
    subject = "team_comments" if kind == "team_comments" else "help_request"
    with strict_scope():
        grant(subject=(subject, 51, 23))
        assert getattr(own, field) == ("cached shared text" if cached else own.__dict__[field])
        refused(lambda: getattr(peer, field))
        loader.assert_not_called()
        grant()  # Staff/system event-wide admission remains explicit and valid.
        assert getattr(peer, field) == ("cached peer secret" if cached else peer.__dict__[field])


@pytest.mark.parametrize("owner_bound", [False, True])
def test_raw_event_hint_must_match_the_persisted_rows_event(owner_bound, settings):
    settings.PII_ENCRYPTION_ENABLED = False
    space = make_space("r1-envelope")
    first, second = make_event(space), make_event(space, title="Sibling")
    owner = make_member(space)
    row = register(second, owner)
    envelope = crypto.encrypt(b"secret", KEY, key_version=1, makerspace_id=space.pk,
                              table=row._meta.db_table, pk=row.pk, field="name")
    loader = Mock(return_value=KEY)
    with strict_scope():
        grant(first.pk, space.pk, members=(owner.pk,) if owner_bound else None)
        refused(lambda: crypto.decrypt_with_key_loader(envelope, makerspace_id=space.pk,
            table=row._meta.db_table, pk=row.pk, field="name", event_id=first.pk, load_dek=loader))
        loader.assert_not_called()
        grant(second.pk, space.pk, members=(owner.pk,) if owner_bound else None)
        assert crypto.decrypt_with_key_loader(envelope, makerspace_id=space.pk, table=row._meta.db_table,
            pk=row.pk, field="name", event_id=second.pk, load_dek=loader) == b"secret"
    assert loader.call_count == 1


def test_uninserted_envelope_needs_verified_instance_binding_not_a_scalar_hint(settings):
    settings.PII_ENCRYPTION_ENABLED = False
    space = make_space("r1-uninserted")
    event = make_event(space)
    owner = make_member(space)
    row = EventRegistration(pk=987654, event=event, member=owner)
    envelope = crypto.encrypt(b"new private name", KEY, key_version=1, makerspace_id=space.pk,
                              table=row._meta.db_table, pk=row.pk, field="name")
    loader = Mock(return_value=KEY)
    kwargs = dict(makerspace_id=space.pk, table=row._meta.db_table, pk=row.pk,
                  field="name", event_id=event.pk, load_dek=loader)
    with strict_scope():
        grant(event.pk, space.pk, members=(owner.pk,))
        refused(lambda: crypto.decrypt_with_key_loader(envelope, **kwargs))
        loader.assert_not_called()
        assert crypto.decrypt_with_key_loader(envelope, _instance=row, **kwargs) == b"new private name"
    assert not EventRegistration.objects.filter(pk=row.pk).exists()


def test_new_private_document_descriptor_passes_its_verified_instance_binding(settings, monkeypatch):
    from apps.events.submissions import pii
    from apps.events.submissions.models_projects import HackathonSubmission, SubmissionSnapshot
    settings.PII_ENCRYPTION_ENABLED = True
    event = Event(pk=11, makerspace_id=7)
    submission = HackathonSubmission(pk=31, event=event)
    envelope = crypto.encrypt(b'{"title":"new project"}', KEY, key_version=1, makerspace_id=7,
                              table=SubmissionSnapshot._meta.db_table, pk=987655, field="project")
    row = SubmissionSnapshot(pk=987655, submission=submission, submitted_by_id=23, project=envelope)
    monkeypatch.setattr(pii, "_keys", lambda *a, **kw: (1, {1: KEY}))
    with strict_scope():
        grant(subject=("published_snapshot", row.pk))
        assert row.project == {"title": "new project"}
    assert not SubmissionSnapshot.objects.filter(pk=row.pk).exists()


def test_raw_shared_comment_envelope_is_bound_to_its_team_before_key_loading(settings):
    settings.PII_ENCRYPTION_ENABLED = False
    space = make_space("r1-raw-team")
    event, owner = make_event(space), make_member(space)
    peer = make_member(space, username="peer")
    team, sibling = led_team(event, owner, "Addressed"), led_team(event, peer, "Sibling")
    row = TeamComment.objects.create(team=sibling, author=peer, encrypted_body="private")
    loader = Mock(return_value=KEY)
    envelope = crypto.encrypt(b"private", KEY, key_version=1, makerspace_id=space.pk,
                              table=row._meta.db_table, pk=row.pk, field="encrypted_body")
    kwargs = dict(makerspace_id=space.pk, table=row._meta.db_table, pk=row.pk,
                  field="encrypted_body", event_id=event.pk, load_dek=loader)
    with strict_scope():
        grant(event.pk, space.pk, subject=("team_comments", team.pk, owner.pk))
        refused(lambda: crypto.decrypt_with_key_loader(envelope, **kwargs))
        loader.assert_not_called()
        grant(event.pk, space.pk, subject=("team_comments", sibling.pk, owner.pk))
        assert crypto.decrypt_with_key_loader(envelope, **kwargs) == b"private"


@pytest.mark.parametrize("comment", [False, True], ids=["summary", "comment"])
def test_raw_help_envelope_needs_the_addressed_request_even_with_an_event_hint(settings, comment):
    settings.PII_ENCRYPTION_ENABLED = False
    space = make_space("r1-raw-help")
    event, owner = make_event(space), make_member(space)
    peer = make_member(space, username="peer")
    kind = EventHelpType.objects.create(event=event, makerspace=space, key="help", label="Help")
    requests = [EventHelpRequest.objects.create(event=event, makerspace=space, type=kind,
        raised_by=owner, origin="attendee", summary="private", exclusive_until=timezone.now()) for _ in range(2)]
    row, field = requests[1], "summary"
    if comment:
        row = EventHelpComment.objects.create(event=event, makerspace=space, request=row,
                                              author=peer, origin="team", body="private")
        field = "body"
    envelope = crypto.encrypt(b"private", KEY, key_version=1, makerspace_id=space.pk,
                              table=row._meta.db_table, pk=row.pk, field=field)
    loader = Mock(return_value=KEY)
    kwargs = dict(makerspace_id=space.pk, table=row._meta.db_table, pk=row.pk,
                  field=field, event_id=event.pk, load_dek=loader)
    with strict_scope():
        grant(event.pk, space.pk, subject=("help_request", requests[0].pk, owner.pk))
        refused(lambda: crypto.decrypt_with_key_loader(envelope, **kwargs))
        loader.assert_not_called()
        grant(event.pk, space.pk, subject=("help_request", requests[1].pk, owner.pk))
        assert crypto.decrypt_with_key_loader(envelope, **kwargs) == b"private"


def test_credential_unwrap_checks_actual_owner_before_ciphertext_or_keys(settings, monkeypatch):
    settings.PII_ENCRYPTION_ENABLED = False
    settings.EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION = 1
    settings.EVENT_REGISTRATION_CREDENTIAL_KEYS = {"1": base64.b64encode(KEY).decode()}
    settings.EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY = base64.b64encode(b"d" * 32).decode()
    space = make_space("r1-credentials")
    event = make_event(space)
    owner, peer = make_member(space), make_member(space, username="peer")
    own, other = register(event, owner), register(event, peer)
    values = []
    with strict_scope():
        grant(event.pk, space.pk)
        for row in (own, other):
            material = credentials.prepare(event.pk, row.pk, 1)
            values.append(SimpleNamespace(registration_id=row.pk, generation=1, key_version=1,
                token_ciphertext=material.ciphertext, token_digest=material.digest))
        key = Mock(wraps=credentials._key)
        monkeypatch.setattr(credentials, "_key", key)
        grant(event.pk, space.pk, subject=("registration", own.pk, owner.pk), members=(owner.pk,))
        class UnreadablePeer:
            registration_id = other.pk

            @property
            def token_ciphertext(self):
                pytest.fail("peer credential bytes read before admission")

        refused(lambda: credentials.unwrap(UnreadablePeer(), event.pk))
        refused(lambda: credentials.unwrap(values[1], event.pk))
        key.assert_not_called()
        own_payload = credentials.unwrap(values[0], event.pk)
        assert own_payload.startswith("SWEC2.")
        grant(event.pk, space.pk)
        assert credentials.unwrap(values[0], event.pk) == own_payload
        assert credentials.unwrap(values[1], event.pk).startswith("SWEC2.")
        key.reset_mock()
        refused(lambda: credentials.unwrap(values[0], make_event(space, title="Other event").pk))
        key.assert_not_called()


def test_non_events_decryption_stays_outside_the_events_fence():
    envelope = crypto.encrypt(b"ordinary", KEY, key_version=1, makerspace_id=7,
                              table="ordinary_table", pk=1, field="value")
    loader = Mock(return_value=KEY)
    assert crypto.decrypt_with_key_loader(envelope, makerspace_id=7, table="ordinary_table",
        pk=1, field="value", event_id=999, load_dek=loader) == b"ordinary"
    loader.assert_called_once_with(1)


def test_a_strict_explicit_hint_still_requires_that_event_even_for_an_unknown_table():
    loader = Mock(return_value=KEY)
    with strict_scope():
        grant()
        refused(lambda: crypto.decrypt_with_key_loader("", makerspace_id=7, table="ordinary_table",
            pk=1, field="value", event_id=12, load_dek=loader))
    loader.assert_not_called()
