"""Payout-ledger replay shapes for the keyed-receipt oracle (round 7).

Two receipts of ``apps.payments.event_payouts`` do not look like the generic
actor/tenant-bound ``*Receipt`` row:

* ``EventPayoutEntry`` IS the durable receipt of record/amend (``payout_workflow._append``): it is keyed
  by ``operation_id``, stores ``command_digest``, and binds the caller through ``recorded_by`` and
  ``obligation.makerspace``. Its replay returns ``{id: obligation, version, state, entry_id: entry}``.
* ``EventPayoutCommandReceipt`` of ``payee.file.create`` stores ``asset_id`` and replays the documented
  ``FileCreated`` response (asset_id, generation, state, transient presign ``upload``).
* ``PayoutExportBatch`` is the durable receipt of ``export.create`` (``exports.create``): a replay answers the
  stored batch identity ``{id, expires_at, allowed_actions}``; ``MaskedPayoutBatchDetail.preview`` is documented optional.
"""
from django.utils.dateparse import parse_datetime

BATCH_REPLAY = {"id", "expires_at", "allowed_actions"}
FILE_CREATED = {"asset_id", "generation", "state", "upload"}


def assert_entry_replay(receipt, data, status, world):
    assert status == 200, status
    assert receipt.recorded_by_id == world.actor.pk, "entry receipt belongs to another actor"
    assert receipt.obligation.makerspace_id == world.space.pk, "entry receipt belongs to another tenant"
    assert str(data["entry_id"]) == str(receipt.pk), (data, receipt.pk)
    assert str(data["id"]) == str(receipt.obligation_id), (data, receipt.obligation_id)
    assert data["version"] is not None and data["state"], data


def is_file_created(stored, data):
    return (isinstance(stored, dict) and "asset_id" in stored and isinstance(data, dict) and "generation" in data
            and "id" not in data)


def assert_file_created(stored, data):
    """The stored identity is the asset the response names; the response keeps every documented field."""
    assert stored["asset_id"] == data["asset_id"], (stored, data)
    assert {"asset_id", "generation", "state"} <= data.keys() and data.keys() <= FILE_CREATED, data.keys()


def assert_batch_replay(receipt, data, status, world):
    assert status == 201, status
    assert receipt.created_by_id == world.actor.pk and receipt.makerspace_id == world.space.pk
    assert str(data["id"]) == str(receipt.pk) and parse_datetime(data["expires_at"]) == receipt.expires_at, data
    preview = data["preview"]
    assert len(preview) == receipt.items.count() and preview, data
    assert {row["batch_id"] for row in preview} == {str(receipt.pk)}, preview


def is_batch_summary(first, replay):
    """A batch replay is the stored identity: the first answer minus its optional preview."""
    return (isinstance(first, dict) and set(first) == BATCH_REPLAY | {"preview"} and set(replay) == BATCH_REPLAY
            and {key: first[key] for key in BATCH_REPLAY} == replay)
