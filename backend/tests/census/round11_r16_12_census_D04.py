"""Round 16 shard 12 (decisions 760, 898): the two permanent-custody cleanup sweeps of the events programme (deployment-wide tables, no tenant FK).

Both pick a custody row when ``next_attempt_at <= now`` AND its lease is free (``lease_until`` unset) or has run out (``lease_until <= now``). The stored instant sits at the scenario day's END, the clock at
``end - 1us``, ``end``, ``end + 1us`` (``round11_r5`` liveness table); the per-row cleanup is replaced by a recorder, so the verdict is membership of THIS row in the sweep's selection:

* ``certificates.print_custody.sweep``  badge print cleanup receipts
* ``submissions.obligations.sweep``  asset obligation receipts
"""
from datetime import timedelta
from unittest import mock

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r5_world_census_D04 import liveness, make
from tests.census.scenarios_census_D04 import key

DAY = timedelta(days=1)
_RECEIPT = "apps.events.certificates.print_models.BadgePrintCleanupReceipt"
_OBLIGATION = "apps.events.submissions.models_assets.EventAssetObligation"


def _recording(target, **options):
    def call(invoke, tenant, at, row):
        seen = []
        with mock.patch(target, lambda pk, **kwargs: seen.append(pk)):
            invoke(**options)
        return set(seen)
    return call


def _obligation(field, **extra):
    """An asset obligation must name a real asset (a DB guard): a participant asset of a fresh event."""
    def build(tenant, value):
        from apps.events.models import Event
        from apps.events.submissions.models_assets import EventAssetObligation, HackathonParticipantAsset
        far = value + 400 * DAY
        event = fill(Event, tenant.ctx, makerspace=tenant.space, status="published", starts_at=far, ends_at=far + timedelta(hours=2))
        asset = fill(HackathonParticipantAsset, tenant.ctx, event=event, member=tenant.member, kind="resume", extension="pdf", subtype="pdf",
                     declared_bytes=1, effective_cap=1, reserved_bytes=1, state="aborted")
        values = {field: value, **{name: given(tenant, value) for name, given in extra.items()}}
        return fill(EventAssetObligation, tenant.ctx, asset_uuid=asset.public_id, asset_label="events.HackathonParticipantAsset",
                    asset_id_snapshot=asset.pk, event_id_snapshot=event.pk, makerspace_id_snapshot=tenant.space.pk,
                    object_key=asset.object_key, staging_key=asset.staging_key, verification_key=asset.verification_key, **values)
    return build


def _checks(path):
    if path == _OBLIGATION:
        return ((_obligation("next_attempt_at"), "due_lte", timedelta()),
                (_obligation("lease_until", next_attempt_at=lambda t, v: v - DAY), "due_lte", timedelta()))
    return ((make(path, "next_attempt_at"), "due_lte", timedelta()),
            (make(path, "lease_until", next_attempt_at=lambda t, v: v - DAY), "due_lte", timedelta()))


_TABLE = (
    ("events.certificates.print_custody", "sweep", _checks(_RECEIPT),
     _recording("apps.events.certificates.print_custody.cleanup_receipt")),
    ("events.submissions.obligations", "sweep", _checks(_OBLIGATION),
     _recording("apps.events.submissions.obligations.reconcile", storage=None)),
)
CASES = {}
for _module, _name, _checks_, _call in _TABLE:
    _operation = key(_module, _name)
    CASES[_operation] = liveness(_operation, _checks_, _call, scoped=False)
DATABASE_CASES = set(CASES)
