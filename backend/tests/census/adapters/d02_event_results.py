"""Reviewed stored-result projections of ``events.EventCommandReceipt`` (round 8).

The generic oracle requires every stored key to reappear in the response. The reviewed
writer protocols store a REFERENCE to the result instead of the result itself:

* asset commands (``ctx.finish(row, asset_id=...)``): the receipt keeps the asset identity and
  state; the answer is the asset metadata, the FileCreated descriptor or a bare presign;
* ``ctx.finish(kind, id, **result)`` (review assignment): ``id`` is the internal identity of the
  row the command ran against and the remaining stored keys ARE the response;
* ``ProgrammeReceipts.store_receipt`` (submission stages): only stable references are stored and
  the replay is rebuilt from them, so every stored key must equal the response's;
* ``place_order`` stores the order ID, which the HTTP response projects inside ``order``;
* nothing else: an unknown shape stays an explicit gap.

Each handler still proves the stored identity is non-empty and that every key present on both
sides is equal; the HTTP census separately proves replay == first answer.
"""
PRESIGN = {"method", "url", "fields", "expires_at"}
ASSET_KEYS = {"asset_id", "event_id", "generation", "state", "version", "status_url", "sponsor_consents_revoked"}
INTERNAL = {"kind", "status", "input_sha256"}
STALE_GENERATION_VIEWS = {"apps.events.submissions.views_uploads.AssetResumeView",
                          "apps.events.submissions.views_uploads.AssetPartsView"}
SAME_REPLAY_REFUSALS = {
    # team_lifecycle.py:158 transfers leadership. admission_transactions.py:218-230 still requires live
    # leadership for matching handover receipts, and team_workflow.py:26-28 refuses the former leader.
    "apps.events.hackathons.views_team_commands.HandoverView": (403, "leader_required"),
}


def _equal_overlap(stored, data):
    common = stored.keys() & data.keys()
    assert {key: stored[key] for key in common} == {key: data[key] for key in common}, (stored, data)
    return common


def assert_projection(stored, data):
    """Return True when a reviewed reference protocol matched and held; False otherwise."""
    if "order_id" in stored:
        # orders_checkout.py:119-121,146-148 stores and reopens the order by ID.
        # views_ticketing_orders.py:141-143 puts the order projection inside the response envelope.
        assert set(data) == {"order", "checkout_url"}, data
        assert type(stored["order_id"]) is int and stored["order_id"] > 0, stored
        assert stored == {"order_id": data["order"]["id"]}, (stored, data)
        assert data["checkout_url"] == data["order"]["checkout_url"], data
        return True
    if "campaign_id" in stored:  # broadcast commands (execute_command): the receipt keeps the campaign identity, the answer is the campaign
        assert data.get("id") == stored["campaign_id"], (stored, data)
        for key, field in (("state", "status"), ("version", "version")):
            assert key not in stored or data.get(field) == stored[key], (stored, data)
        return True
    if "kind" in stored:  # ctx.finish(kind, id, **result): id is the bound row, the rest is the answer
        stored = {key: value for key, value in stored.items() if key not in INTERNAL}
        if "id" in data or "id" not in stored or len(stored) < 2:
            return False
    if stored.get("asset_id") is not None:
        assert data.keys() >= {"asset_id"} or set(data) == PRESIGN, (stored, data.keys())
        if "asset_id" in data:
            assert stored["asset_id"] == data["asset_id"], (stored, data)
        if "id" in stored:
            assert stored["id"] == stored["asset_id"], stored
        assert stored.keys() <= ASSET_KEYS | {"id"}, stored.keys()
        # state/version are the asset's position WHEN the command committed (a created upload is 'reserved', the
        # answer is built after its job reached 'uploading'); only the immutable identity must match the answer.
        assert stored.get("state") and stored.get("version", 0) is not None, stored
        common = stored.keys() & data.keys() & {"asset_id", "event_id", "generation", "id", "sponsor_consents_revoked"}
        assert {key: stored[key] for key in common} == {key: data[key] for key in common}, (stored, data)
        return True
    if "id" in stored and "id" not in data and len(stored) > 1:
        assert stored["id"] is not None and stored["id"] != "", stored
        rest = {key: value for key, value in stored.items() if key != "id"}
        assert rest.keys() <= data.keys() and rest == {key: data[key] for key in rest}, (stored, data)
        return True
    if stored.get("revision_id") is not None and "revision_id" not in data:
        # save_form freezes {event_id, version, form_key, revision_id}; the answer re-reads the schema (a form
        # revision is the stored reference, never part of the response).
        rest = {key: value for key, value in stored.items() if key != "revision_id"}
        assert rest and rest.keys() <= data.keys() and rest == {key: data[key] for key in rest}, (stored, data)
        return True
    # A bare version is a position, never an identity: it must stay an explicit gap (test_keyed_census_D02).
    if stored.keys() - {"version"} and stored.keys() <= data.keys() and not {"id", "version"} <= stored.keys():
        assert all(value is not None and value != "" for value in stored.values()), stored
        assert stored == {key: data[key] for key in stored}, (stored, data)
        return True
    return False


def assert_credential(stored, data):
    """``EventCredentialCommand.result``: the identity of the row the command wrote.

    Either the complete JSON answer is frozen (certificates/commands.py, publication.py) or a reference
    ``{id, version|event_version}`` from which the view re-reads the row (badge designs, template copies).
    Both keep a non-empty ``id`` equal to the answer's, and every key present on both sides equal.
    """
    if "phase" in stored:  # EventCertificateLibraryCommand shares this branch
        return assert_library_command(stored, data)
    assert stored.get("id") not in (None, ""), stored
    assert data.get("id") == stored["id"], (stored, data)
    for key in stored.keys() & data.keys():
        assert stored[key] == data[key], (key, stored, data)


def assert_library_command(stored, data):
    """``EventCertificateLibraryCommand.result``: ``{phase: applied, response}`` freezes the complete answer."""
    assert stored.get("phase") == "applied" and isinstance(stored.get("response"), dict), stored
    assert stored["response"].get("id") not in (None, ""), stored
    assert {key: data.get(key) for key in stored["response"]} == stored["response"], (stored, data)


def changed_refusal(operation, request, different, default):
    """The refusal a changed intent under the same key must get.

    ``resume_upload``/``asset_command`` verify the asset's live generation BEFORE comparing the stored digest
    (api_assets.py:73, asset_workflow.py:120), and ``generation`` is the whole intent of an upload refresh, so
    a changed generation is refused as ``upload_generation_changed`` (409, no effect), not ``idempotency_conflict``.
    """
    moved = {key for key, value in request.body.items() if different.body.get(key) != value}
    if operation.view_key in STALE_GENERATION_VIEWS and moved and moved <= {"generation", "expected_version"}:
        return 409, "upload_generation_changed"
    return default


def assert_presentation(receipt, data, world):
    """``EventPresentationCommand`` has no actor/tenant column: it is bound through its presentation row
    (member + event), and freezes the whole owner projection it answered."""
    import json
    from django.core.serializers.json import DjangoJSONEncoder
    row = receipt.presentation
    assert (row.member_id, row.event_id) == (world.actor.pk, world.objects["event"].pk), row
    assert receipt.result == json.loads(json.dumps(data, cls=DjangoJSONEncoder)), (receipt.result, data)


def assert_job_row(receipt, data):
    """``BadgePrintJob`` / ``CertificateIssueBatch``: the receipt row IS the command's result (no ``result`` column).

    The answer is a projection of that very row: its identity, its event, and the facts the writer returns from it
    (print: job_id/state/status_url/row_failures, rendered synchronously by the view; batch: id/event_id/state, where
    the worker may have advanced ``state`` after the answer was built)."""
    if "job_id" in data:
        assert data["job_id"] == receipt.pk and data["state"] == receipt.state, (data, receipt.pk, receipt.state)
        assert data["status_url"] == f"/api/v1/admin/events/{receipt.event_id}/badges/print-jobs/{receipt.pk}/", data
        assert data["row_failures"] == receipt.row_failures, data
        return
    assert data["id"] == receipt.pk and data["event_id"] == receipt.event_id, (data, receipt.pk)
    assert data["state"] in {"queued", "running", "completed", "failed"} and data["allowed_actions"] == [], data
