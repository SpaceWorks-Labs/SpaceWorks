"""D06: failure tests for outbound calls added up to 31 December 2026 that had none. No database, no network.

Each case makes the provider time out (or refuse) and checks what is left behind: the caller gets a typed refusal or
carries on, and nothing is released, deleted or counted as done that was not.
"""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, Mock

import pytest
from botocore.exceptions import ClientError, ConnectTimeoutError, ReadTimeoutError
from django.utils import timezone

TIMEOUTS = (ConnectTimeoutError(endpoint_url="http://storage.invalid"),
            ReadTimeoutError(endpoint_url="http://storage.invalid"))


def test_storage_clients_carry_both_time_limits():
    from apps.evidence import storage

    assert storage.TRANSPORT["connect_timeout"] > 0 and storage.TRANSPORT["read_timeout"] > 0


@pytest.mark.parametrize("failure", TIMEOUTS)
def test_an_unanswered_head_is_unavailable_storage_and_not_a_missing_file(failure):
    from apps.evidence import storage

    client = Mock()
    client.head_object.side_effect = failure
    with pytest.raises(storage.StorageUnavailable):
        storage._object_head("evidence/one", client=client)


@pytest.mark.parametrize("failure", TIMEOUTS)
def test_a_staged_photo_sweep_that_cannot_list_deletes_nothing(monkeypatch, failure):
    from apps.accounts import profile_photo_sweep as sweep

    client, delete = Mock(), Mock()
    client.get_paginator.return_value.paginate.side_effect = failure
    monkeypatch.setattr(sweep.storage, "_client", lambda: client)
    monkeypatch.setattr(sweep.storage, "delete_object", delete)
    assert sweep.sweep_staged_profile_uploads(timezone.now() + timedelta(days=30)) == 0
    delete.assert_not_called()


@pytest.mark.parametrize("failure", TIMEOUTS)
def test_an_unsignable_artwork_upload_is_a_typed_refusal(monkeypatch, failure):
    from apps.events import certificate_artwork_storage as artwork

    signer = Mock()
    signer.generate_presigned_url.side_effect = failure
    monkeypatch.setattr(artwork, "_client", lambda endpoint: signer)
    monkeypatch.setattr(artwork, "direct_upload", lambda *a, **k: nullcontext())
    with pytest.raises(artwork.ArtworkUnavailable):
        artwork.upload_url(NS(object_key="events/artwork/one"), content_type="image/png", content_length=10)


@pytest.mark.parametrize("failure", TIMEOUTS)
def test_a_version_check_that_times_out_is_not_read_as_gone(failure):
    from apps.makerspaces.purge_object_receipts import still_stored

    client = Mock()
    client.head_object.side_effect = failure
    with pytest.raises(type(failure)):
        still_stored(client, "bucket", "key")
    assert client.head_object.call_count == 1


def _claim(monkeypatch, store):
    from apps.makerspaces import claimed_copies as module

    released = Mock()
    monkeypatch.setattr(module.reservations, "reserve", Mock())
    monkeypatch.setattr(module.reservations, "release", released)
    copies = module.ClaimedCopies()
    image = NS(source_key="from/one.png", source_prefix="from/", destination_prefix="to/", max_bytes=100)
    return copies, released, lambda: copies.claim(NS(pk=1), image, storage=store, bucket="bucket")


def test_a_copy_that_times_out_is_still_remembered_and_removed(monkeypatch):
    from apps.evidence.storage import StorageUnavailable

    store = Mock()
    store.is_safe_object_key.return_value = True
    store.object_size.return_value = 10
    store.copy_object.side_effect = StorageUnavailable("timed out")
    store.delete_object.return_value = True
    copies, released, claim = _claim(monkeypatch, store)
    with pytest.raises(StorageUnavailable):
        claim()
    (key,) = (entry[1] for entry in copies.created)
    copies.cleanup()
    store.delete_object.assert_called_once_with(key)
    assert released.call_count == 1


def test_a_removal_that_times_out_keeps_the_reservation_for_the_sweep(monkeypatch):
    from apps.evidence.storage import StorageUnavailable

    store = Mock()
    store.is_safe_object_key.return_value = True
    store.object_size.return_value = 10
    store.delete_object.side_effect = StorageUnavailable("timed out")
    copies, released, claim = _claim(monkeypatch, store)
    claim()
    copies.cleanup()  # never raises over the caller's own failure
    released.assert_not_called()
    assert store.delete_object.call_count == 1


def test_an_operator_alert_nobody_accepted_gives_the_day_back(monkeypatch):
    from apps.operations import operator_alerts

    release, claimed = Mock(), timezone.now()
    monkeypatch.setattr(operator_alerts, "_release", release)
    operator_alerts._send([NS(send=Mock(side_effect=TimeoutError("smtp")))], claimed)
    release.assert_called_once_with(claimed)
    assert release.call_count == 1


def test_a_payment_page_lookup_that_times_out_blocks_a_second_page(monkeypatch):
    import requests

    from apps.managed_hosting import online, online_lookup

    get = Mock(side_effect=requests.Timeout("slow"))
    monkeypatch.setattr(online_lookup.requests, "get", get)
    settings_row = NS(razorpay_key_id="id", secret=lambda name: "secret")
    with pytest.raises(online.ProviderUnavailable):
        online._live(settings_row, "razorpay", "plink_1", NS())
    assert get.call_args.kwargs["timeout"] == online_lookup.TIMEOUT > 0


def _stripe_refunds(monkeypatch, **faults):
    from apps.managed_hosting import online_lookup

    api = Mock()
    for name, fault in faults.items():
        getattr(api.refunds, name).side_effect = fault
    monkeypatch.setattr(online_lookup, "stripe_api", lambda row: api)
    return api


def test_an_unanswered_refund_stays_sent_and_is_not_read_as_refused(monkeypatch):
    from apps.managed_hosting import extra_payments

    api = _stripe_refunds(monkeypatch, create=TimeoutError("slow"), list=TimeoutError("slow"))
    item = {"reference": "pi_1", "method": "online_stripe", "amount_minor": 100, "failures": 0}
    assert extra_payments._send(NS(), NS(pk=1), item) == "unknown"
    assert api.refunds.create.call_args.kwargs["options"]["idempotency_key"] == "hosting-extra-1-pi_1-0"


@pytest.mark.parametrize("method", ["online_stripe", "online_razorpay"])
@pytest.mark.parametrize(("refusal", "outcome"), [(None, "unknown"), (400, "failed")])
def test_an_empty_refund_list_means_unknown_unless_the_provider_refused(monkeypatch, method, refusal, outcome):
    import requests

    from apps.managed_hosting import extra_payments

    fault = requests.Timeout("slow")
    if refusal:
        fault = Exception("refused")
        fault.http_status = refusal
    api = _stripe_refunds(monkeypatch, create=fault)
    api.refunds.list.return_value = {"data": []}
    monkeypatch.setattr(requests, "post", Mock(side_effect=fault))
    monkeypatch.setattr(requests, "get", Mock(return_value=Mock(json=lambda: {"items": []})))
    settings_row = NS(razorpay_key_id="id", secret=lambda name: "s")
    item = {"reference": "p_1", "method": method, "amount_minor": 100, "failures": 0}
    assert extra_payments._send(settings_row, NS(pk=1), item) == outcome
    if method == "online_razorpay":
        assert requests.post.call_args.kwargs["timeout"] > 0 and requests.get.call_args.kwargs["timeout"] > 0


def test_a_refund_lookup_that_times_out_writes_no_answer(monkeypatch):
    from apps.managed_hosting import extra_payments

    _stripe_refunds(monkeypatch, list=TimeoutError("slow"))
    finish = Mock()
    monkeypatch.setattr(extra_payments, "_finish", finish)
    monkeypatch.setattr(extra_payments, "_item", lambda *a: {
        "pending": True, "reference": "pi_1", "method": "online_stripe", "amount_minor": 100})
    with pytest.raises(TimeoutError):  # unpaid_pages catches it and asks again next hour
        extra_payments.follow_refund(NS(), NS(pk=1), "pi_1")
    finish.assert_not_called()
    assert finish.call_count == 0


def test_a_delayed_debit_that_cannot_be_read_blocks_a_second_page(monkeypatch):
    from apps.managed_hosting import online_lookup
    from apps.space_controls.errors import SpaceControlConflict

    api = Mock()
    api.checkout.sessions.retrieve.return_value = {
        "status": "complete", "payment_status": "unpaid", "payment_intent": "pi_1"}
    api.payment_intents.retrieve.side_effect = TimeoutError("slow")
    monkeypatch.setattr(online_lookup, "stripe_api", lambda row: api)
    with pytest.raises(SpaceControlConflict):
        online_lookup._read_old_page(NS(), NS(pk=1), "stripe", "cs_1")
    assert api.payment_intents.retrieve.call_count == 1


def test_an_email_change_mail_nobody_accepted_is_a_typed_refusal(monkeypatch, caplog):
    from apps.accounts import email_change, email_change_mail
    from apps.integrations import dispatch, email

    provider = Mock(side_effect=TimeoutError("smtp"))
    monkeypatch.setattr(dispatch, "dispatch_email", provider)
    monkeypatch.setattr(email, "email_enabled", lambda: True)
    monkeypatch.setattr(email_change_mail, "_render", lambda *a: ("subject", "text", "html"))
    for name, value in (("_require_own_account", None), ("_holder", None), ("_blocks", True)):
        monkeypatch.setattr(email_change, name, lambda *a, _value=value: _value)
    monkeypatch.setattr(email_change.audit_events, "record_auth_event", Mock())
    monkeypatch.setattr(email_change, "reserve_platform_otp_quota", lambda: True)
    with pytest.raises(email_change.EmailChangeUnavailable):
        email_change.request_change(NS(pk=1, email="old@example.test"), "new@example.test")
    assert provider.call_count == 1
    assert [r.getMessage() for r in caplog.records if r.name == email_change_mail.__name__] == ["email_change_mail_failed"]


def test_the_hosting_stripe_client_carries_a_time_limit(monkeypatch):
    from apps.managed_hosting import online_lookup
    from apps.payments import stripe_client

    sdk = Mock()
    monkeypatch.setattr(online_lookup, "stripe_client", stripe_client)  # conftest doubles it for hosting
    monkeypatch.setattr(stripe_client, "_stripe_module", lambda: sdk)
    online_lookup.stripe_api(NS(secret=lambda name: "sk_census"))
    assert sdk.RequestsClient.call_args.kwargs["timeout"]
    assert sdk.StripeClient.call_args.kwargs["http_client"] is sdk.RequestsClient.return_value


@pytest.mark.parametrize("failure", TIMEOUTS)
def test_an_upload_whose_parts_cannot_be_listed_is_not_completed(failure):
    from apps.events.submissions.storage import EventAssetStorage, SubmissionError

    client = Mock()
    client.list_parts.side_effect = failure
    asset = NS(staging_key="staging/one", multipart_upload_id="upload")
    with pytest.raises(SubmissionError) as refused:
        EventAssetStorage(client, client, "bucket").complete(asset)
    assert "storage_unavailable" in str(refused.value.args) + str(getattr(refused.value, "code", ""))
    client.complete_multipart_upload.assert_not_called()


@pytest.mark.parametrize("failure", TIMEOUTS)
def test_parts_that_cannot_be_listed_are_recorded_as_unknown_usage(monkeypatch, failure):
    """Through `sample_storage_chunk`: red if it stops catching the provider's failure."""
    from apps.operations.cloud_quotas import sampling, storage, storage_clients

    client, rows = Mock(), MagicMock()
    client.list_parts.side_effect = failure
    cursor = {"configuration": "f", "phase": "multipart", "uploads": [{"Key": "one", "UploadId": "upload"}]}
    row = NS(started_at=timezone.now(), cursor=cursor, generation=1, observed=0)
    rows.objects.get_or_create.return_value = (row, False)
    rows.objects.select_for_update.return_value.get.return_value = row
    monkeypatch.setattr(sampling, "CloudObjectAccount", rows)
    monkeypatch.setattr(sampling, "transaction", NS(atomic=nullcontext))
    monkeypatch.setattr(sampling, "storage_budget", lambda **_: nullcontext())
    contract = NS(identity=NS(fingerprint="i", bucket="bucket"), fingerprint="f")
    monkeypatch.setattr(sampling, "configured_contracts", lambda: {"evidence": contract})
    monkeypatch.setattr(storage, "enabled", lambda: True)
    monkeypatch.setattr(storage_clients, "binding_client", lambda *_: client)
    result = sampling.sample_storage_chunk(NS(checkpoint={}, check=lambda: None, deadline=None))
    assert result.checkpoint == {"role": 0}
    rows.objects.filter.return_value.update.assert_called_once_with(reason="storage_usage_unknown")
    client.close.assert_called_once()


@pytest.mark.parametrize("failure", (*TIMEOUTS, ClientError({"Error": {"Code": "AccessDenied"}}, "ListObjectsV2")))
def test_a_bucket_that_does_not_answer_never_turns_into_a_lost_file(monkeypatch, failure):
    from apps import object_storage
    from apps.backup import storage as backup
    from apps.events.staged_forms.storage import StageStorage
    from apps.makerspaces.private_upload_transport import PrivateTransportError

    client = Mock()
    client.head_object.side_effect = ClientError({"Error": {"Code": "404"}}, "HeadObject")
    client.list_objects_v2.side_effect = failure
    assert object_storage.bucket_answers(client, "bucket") is False
    client.list_objects_v2.assert_called_once_with(Bucket="bucket", MaxKeys=1)
    assert object_storage.is_missing(failure, client, "bucket") is False  # a timeout carries `response=None`

    staged = StageStorage.__new__(StageStorage)
    staged.client, staged.bucket = client, "bucket"
    with pytest.raises(PrivateTransportError) as refused:  # "no such object" is not believed: retried, not ended
        staged.read_uploaded(NS(staging_key="stage/one"))
    assert (refused.value.code, refused.value.status) == ("storage_unavailable", 503)

    monkeypatch.setattr(backup, "client", lambda: client)
    with pytest.raises(backup.BackupStorageError):  # so a restore records no file as lost
        backup.require_bucket("private")
