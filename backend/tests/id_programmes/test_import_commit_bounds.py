from datetime import UTC, datetime
from unittest.mock import Mock

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.id_programmes import cards, invites
from apps.card_designs import job_runner
from apps.card_designs.models import CardJob
from apps.integrations.models import EmailLog
from tests.card_designs.flow_cd_world import pair, send
from tests.id_programmes.test_flow_ip_routes import _world

pytestmark = pytest.mark.django_db


def test_commit_approves_501_in_two_decisions(monkeypatch):
    w = _world("import-501")
    approved = Mock(wraps=cards.decide)
    monkeypatch.setattr("apps.id_programmes.imports.decide", approved)
    csv = "Name,Email\n" + "".join(f"Holder {index},holder{index}@example.test\n" for index in range(501))
    reply = send(w.sm, "admin-id-programme-import", {"pk": w.prog.pk},
                 {"content": csv, "mapping": {"name": 0, "email": 1}, "approve": True})
    assert pair(reply) == (200, None)
    assert reply.json() == {"rows_total": 501, "created": 501, "would_create": 501, "skipped": [], "dry_run": False}
    assert [len(call.args[3]) for call in approved.call_args_list] == [500, 1]
    assert w.prog.cards.filter(status="approved", sequence__isnull=False).count() == 501


def test_preview_dry_run_and_commit_agree_on_invalid_rows():
    w = _world("import-row-validation")
    w.prog.form_schema = [{"key": "course", "label": "Course", "required": True, "type": "text"}]
    w.prog.save(update_fields=["form_schema"])
    args = {"pk": w.prog.pk}
    csv = ("Name,Email,Course\n"
           f"{'x' * 121},long@example.test,Physics\n"
           "Email,Bad@example,Physics\n"
           "No course,course@example.test,\n"
           "Valid,valid@example.test,Physics\n")
    preview = send(w.sm, "admin-id-programme-import-preview", args, {"content": csv})
    assert pair(preview) == (200, None)
    body = {"content": csv, "mapping": preview.json()["mapping"]}
    dry = send(w.sm, "admin-id-programme-import", args, {**body, "dry_run": True})
    done = send(w.sm, "admin-id-programme-import", args, body)
    assert pair(dry) == pair(done) == (200, None)
    skipped = [{"row": 2, "reason": "name_too_long"}, {"row": 3, "reason": "bad_email"},
               {"row": 4, "reason": "invalid_answers"}]
    assert preview.json()["skipped"] == dry.json()["skipped"] == done.json()["skipped"] == skipped
    assert preview.json()["to_create"] == dry.json()["would_create"] == done.json()["created"] == 1


def test_import_dispatches_without_smtp_and_worker_audits_the_programme_cap(
        settings, monkeypatch, mailoutbox, django_capture_on_commit_callbacks):
    w = _world("import-invite-cap")
    w.prog.email_daily_cap = 1
    w.prog.save(update_fields=["email_daily_cap"])
    settings.CELERY_TASK_ALWAYS_EAGER = True
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 10, 1, 10, tzinfo=UTC))
    dispatch = Mock()
    monkeypatch.setattr("apps.card_designs.tasks.dispatch", dispatch)

    with django_capture_on_commit_callbacks(execute=True):
        result = send(w.sm, "admin-id-programme-import", {"pk": w.prog.pk},
                      {"content": "Name,Email\nOne,one@example.test\nTwo,two@example.test\n",
                       "mapping": {"name": 0, "email": 1}})
    assert pair(result) == (200, None)
    assert not mailoutbox
    dispatch.assert_not_called()
    job = CardJob.objects.get(kind=CardJob.Kind.PROGRAMME_INVITES, scope_id=w.prog.pk)
    ids, import_id = job.targets, job.params["import_id"]
    assert (job.state, len(ids)) == ("queued", 2) and import_id
    assert job_runner.run_chunk(job.pk) is False
    job.refresh_from_db()
    assert (job.state, job.done, job.failed) == ("succeeded", 1, 1)
    assert len(mailoutbox) == 1
    assert w.prog.cards.get(pk=ids[0]).invite_digest
    assert w.prog.cards.get(pk=ids[1]).invite_digest == ""
    audit = AuditLog.objects.get(action="id_programme.invites_processed", target_id=str(w.prog.pk))
    assert audit.meta == {"programme_id": w.prog.pk, "import_id": import_id,
                          "sent": 1, "daily_cap": 1, "failed": 0, "skipped": 0, "unconfirmed": 0}
    # A resumed job reports the invite that already left and sends no second one.
    again = invites.send_invites(w.space.pk, w.prog.pk, ids, import_id=import_id)
    assert (again["sent"], again["daily_cap"], len(mailoutbox)) == (1, 1, 1)


def test_an_invite_leaves_through_the_real_mail_path_and_only_while_the_card_waits(settings, mailoutbox):
    """Every other test puts its own ``dispatch_email`` in place, so the unregistered sender was never seen."""
    from apps.integrations.delivery_sources import prepare

    settings.CELERY_TASK_ALWAYS_EAGER = True
    w = _world("import-invite-mail")
    result = send(w.sm, "admin-id-programme-import", {"pk": w.prog.pk},
                  {"content": "Name,Email\nOne,one@example.test\n", "mapping": {"name": 0, "email": 1}})
    assert pair(result) == (200, None)
    card = w.prog.cards.exclude(pk=w.card.pk).get()
    assert invites.send_invites(w.space.pk, w.prog.pk, [card.pk])["sent"] == 1
    card.refresh_from_db()
    assert card.invite_digest and [message.to for message in mailoutbox] == [["one@example.test"]]
    log = EmailLog.objects.get(source_kind=invites.SOURCE_KIND, source_id=w.prog.pk)
    assert log.status == "sent" and log.text_body == ""
    first = card.invite_digest
    assert prepare(log) is True  # the stored row holds no link, so a retry writes a new one
    card.refresh_from_db()
    assert card.invite_digest and card.invite_digest != first
    log.text_body = "the link"
    assert prepare(log) is True
    w.prog.cards.update(status="revoked")
    assert prepare(log) is False


@pytest.mark.parametrize("status,metadata,outcome,mails", [
    ("pending", {}, "sent", 1),  # the claim was committed and the worker stopped before sending
    ("sending", {}, "unconfirmed", 0),  # it stopped while the mail server was answering
    ("failed", {"acceptance": "unknown"}, "unconfirmed", 0),
    ("failed", {"acceptance": "definite_nonacceptance"}, "failed", 0),
])
def test_a_resumed_job_neither_repeats_nor_loses_an_invite(settings, mailoutbox, status, metadata, outcome, mails):
    settings.CELERY_TASK_ALWAYS_EAGER = True
    w = _world(f"import-invite-crash-{status}-{outcome}")
    card = cards.add(w.sm, w.prog, name="One", email="one@example.test")
    log = invites._claim_invite(w.space.pk, w.prog.pk, card.pk)
    assert log.status == "pending" and log.text_body == "" and not mailoutbox
    EmailLog.objects.filter(pk=log.pk).update(
        status=status, source_metadata={"card_id": card.pk, **metadata})

    assert invites.send_invites(w.space.pk, w.prog.pk, [card.pk])[outcome] == 1
    assert len(mailoutbox) == mails
    assert EmailLog.objects.filter(source_kind=invites.SOURCE_KIND, source_id=w.prog.pk).count() == 1


@pytest.mark.parametrize("change", [{"status": "revoked"}, {"email": ""}], ids=["withdrawn", "erased"])
def test_a_card_withdrawn_or_erased_after_the_claim_gets_no_mail(settings, mailoutbox, change):
    settings.CELERY_TASK_ALWAYS_EAGER = True
    w = _world("import-invite-withdrawn-" + "-".join(change))
    card = cards.add(w.sm, w.prog, name="One", email="one@example.test")
    log = invites._claim_invite(w.space.pk, w.prog.pk, card.pk)
    for field, value in change.items():
        setattr(card, field, value)
    card.save()

    assert invites._deliver_invite(log) == "skipped"
    assert not mailoutbox and EmailLog.objects.get(pk=log.pk).status == "skipped"


def test_import_rejects_invalid_csv_structure_and_excess_body_columns():
    w = _world("import-csv-structure")
    for csv in ('Name,Email\n"unclosed', "Name,Email\n" + ",".join(["x"] * 41)):
        reply = send(w.sm, "admin-id-programme-import-preview", {"pk": w.prog.pk}, {"content": csv})
        assert (reply.status_code, reply.data["file"].code) == (400, "invalid")
