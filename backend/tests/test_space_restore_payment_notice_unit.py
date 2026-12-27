"""backend-B09-r10 F2: a restore that brings back an old payment account is previewed and told."""
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from apps.backup import space_restore_payment_notice as payment_notice
from apps.backup import space_restore_runner as runner
from apps.payments import account_change_notice as notice
from apps.payments.models import MakerspacePaymentSettings


def _row(**values):
    return MakerspacePaymentSettings(makerspace_id=4, **values)


def _archive(carries=True, **fields):
    return SimpleNamespace(carries=lambda _: carries, rows=lambda _: [{"pk": 1, "fields": fields}])


@pytest.mark.parametrize("archive,named", [
    (_archive(stripe_secret_key="old"), ["stripe"]),
    (_archive(stripe_secret_key="new"), []),
    (_archive(stripe_secret_key="new", connect_account_id="acct_old"), ["connect"]),
    (_archive(carries=False), []),
])
def test_the_preview_names_the_providers_the_restore_changes(archive, named):
    with patch.object(payment_notice, "_live", return_value=_row(stripe_secret_key="new")):
        assert payment_notice.preview_change(None, archive) == named


def test_a_restored_other_key_is_told_to_the_payment_managers():
    actor = SimpleNamespace(display_name="Asha")
    before = notice.snapshot(_row(stripe_secret_key="new"), notice.SPACE_FIELDS)
    with patch.object(payment_notice, "_live", return_value=_row(stripe_secret_key="old")), \
            patch.object(notice, "open_spaces"), patch.object(notice, "tell_spaces") as told, \
            patch.object(notice.transaction, "on_commit", side_effect=lambda run, **_: run()):
        payment_notice.tell_after_restore(before, SimpleNamespace(pk=4), actor)
    assert told.call_args.kwargs["event"] == "platform.payment_account_changed"


def test_the_apply_step_reads_before_the_rows_change_and_tells_after_the_gate_opens():
    steps = MagicMock()
    steps.snapshot.return_value.__enter__ = lambda _: None
    steps.apply.return_value = {}
    steps.restore.return_value = {"archived": []}
    steps.delete.return_value = {}

    def quiesced(space, actor, *, owner_id, on_claim):
        on_claim("lease")
        return nullcontext()

    state = SimpleNamespace(mode="normal", active_restore_id=None)
    op = SimpleNamespace(pk=9, makerspace=SimpleNamespace(pk=4), confirmed_by="actor", archive=None,
                         preview_fingerprint="same", snapshot_at=None)
    with patch("apps.tenant_migration.source_gate.quiesced_snapshot", quiesced), \
            patch("apps.backup.space_restore_staging.opened_space_archive", return_value=nullcontext()), \
            patch("apps.backup.space_restore_apply.apply_space_restore", steps.apply), \
            patch("apps.backup.space_restore_payment_notice.account_before", steps.before), \
            patch("apps.backup.space_restore_payment_notice.tell_after_restore", steps.tell), \
            patch("apps.backup.space_restore_preview.live_fingerprint", return_value="same"), \
            patch("apps.backup.space_restore_preview.rows_after_restore_point", return_value=[]), \
            patch("apps.backup.space_restore_objects.named_files", return_value=(set(), set())), \
            patch("apps.backup.space_restore_objects.referenced_keys", return_value=set()), \
            patch("apps.backup.space_restore_objects.restore_objects", steps.restore), \
            patch("apps.backup.space_restore_leftovers.delete_files_of_removed_rows", steps.delete), \
            patch("apps.backup.space_restore_pictures.follow_account_pictures", return_value=0), \
            patch("apps.data_export.loan_context_integrity.validate_loan_context_import"), \
            patch("apps.makerspaces.loan_context_generations.rotate"), \
            patch("apps.backup.station_revocation.revoke_station_credentials", return_value=0), \
            patch.object(runner.DeploymentRecoveryState, "load", return_value=state), \
            patch.object(runner, "lock_makerspace", return_value=op.makerspace, autospec=True), \
            patch.object(runner, "_progress", return_value=1), \
            patch.object(runner, "_reopen_own_gate", steps.reopen):
        runner._apply_and_restore_objects(op)
    order = [name for name, *_ in steps.mock_calls if name in ("before", "apply", "reopen", "tell")]
    assert order == ["before", "apply", "reopen", "tell"]
    steps.tell.assert_called_once_with(steps.before.return_value, op.makerspace, "actor")


def test_the_admin_page_names_the_providers():
    from django.template import Context, Template
    from django.template.loader import get_template

    source = get_template("admin/backup/space_restore.html").template.source
    start = source.index("{% if preview.payment_accounts_changed %}")
    block = Template("{% load i18n %}" + source[start:source.index("{% if preview.no_manager_left %}")])
    page = block.render(Context({"preview": {"payment_accounts_changed": ["razorpay", "connect"]}}))
    assert "where online payments go" in page and "<li>Razorpay</li><li>Stripe Connect</li>" in page
    assert not block.render(Context({"preview": {"payment_accounts_changed": []}})).strip()
