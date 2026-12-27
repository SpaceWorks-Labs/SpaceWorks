"""backend-B09-r8 (decision 2369): a changed payment account tells the space who and which provider, never a key."""
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from apps.payments import account_change_notice as notice
from apps.payments import credential_validation
from apps.payments.models import MakerspacePaymentSettings, PlatformStripeConnectSettings


def _row(**values):
    row = MakerspacePaymentSettings(makerspace_id=4, **values)
    return row


def _providers(before, after):
    with patch.object(notice, "space_account_changed") as told:
        notice.space_settings_saved(notice.snapshot(before, notice.SPACE_FIELDS), after, "actor")
    return [call.args[2] for call in told.call_args_list]


def test_setting_changing_and_removing_a_key_each_count():
    empty, keyed = _row(), _row(stripe_secret_key="one")
    assert _providers(empty, keyed) == ["stripe"]
    assert _providers(keyed, _row(stripe_secret_key="two")) == ["stripe"]
    assert _providers(keyed, empty) == ["stripe"]
    assert _providers(keyed, _row(stripe_secret_key="one", default_currency="inr")) == []
    assert _providers(empty, _row(provider="razorpay", razorpay_key_id="k")) == ["razorpay"]


def test_the_notice_names_who_and_which_provider_and_no_key():
    actor = SimpleNamespace(display_name="Asha", get_username=lambda: "asha")
    with patch.object(notice, "open_spaces") as spaces, patch.object(notice, "tell_spaces") as told, \
            patch.object(notice.transaction, "on_commit", side_effect=lambda run, **_: run()):
        notice.space_account_changed(4, actor, "razorpay")
    spaces.return_value.filter.assert_called_once_with(pk=4)
    title, body = told.call_args.kwargs["message"]()
    assert "Asha" in body and "Razorpay" in body and title
    assert told.call_args.kwargs["event"] == "platform.payment_account_changed"


def test_only_payment_managers_read_it():
    from apps.audit import areas

    assert areas.areas_for_action("platform.payment_account_changed") == areas.areas_for_action("platform.sender_changed")


def test_the_platform_account_is_told_to_the_spaces_that_use_it():
    before = notice.snapshot(PlatformStripeConnectSettings(), notice.CONNECT_FIELDS)
    with patch.object(notice, "open_spaces") as spaces, patch.object(notice, "_queue") as queued:
        notice.connect_platform_saved(before, PlatformStripeConnectSettings(application_fee_bps=5))
        queued.assert_not_called()
        notice.connect_platform_saved(before, PlatformStripeConnectSettings(stripe_connect_client_id="ca_new"))
    spaces.return_value.filter.assert_called_once_with(
        payment_settings__provider="stripe", payment_settings__connect_account_id__isnull=False)
    assert queued.call_args.args[2] == "connect"


def test_the_one_settings_writer_reports_who_changed_the_keys():
    stored = _row(pk=1, stripe_secret_key="")
    stored.save = MagicMock()
    with patch.object(MakerspacePaymentSettings, "objects") as rows, \
            patch.object(credential_validation.transaction, "atomic", nullcontext), \
            patch("apps.core.lock_order.lock_makerspaces", autospec=True), \
            patch.object(credential_validation, "validate_makerspace_credential_changes"), \
            patch.object(credential_validation, "MAKERSPACE_CREDENTIAL_FIELDS", ()), \
            patch.object(notice, "space_account_changed") as told:
        rows.select_for_update.return_value.select_related.return_value.get.return_value = stored
        credential_validation.update_payment_settings(stored, {"stripe_secret_key": "new"}, actor="actor")
    told.assert_called_once_with(4, "actor", "stripe")
