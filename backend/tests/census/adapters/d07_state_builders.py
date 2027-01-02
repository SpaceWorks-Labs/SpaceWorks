"""Per-state controls outside the six programme families (D07 round 5): state built by the REAL writers.

`d07_workflow_rows.prepare_family` covers the programme families through D02's per-family seeds. This module is the
registry for the rest of the "home control failed" class: an operation whose admitted control needs a row in a
particular state gets it from the writer that production uses (presign -> staging upload -> finalise, invite
service, ...), under the same admitted setup (`boundary_tenant_write`, exited before the HTTP request), never from
`Model.objects.create()` of a state field. A builder returns path bindings (merged before `child_bindings`) and may
leave rows in `world.objects`. A builder that cannot be built honestly is simply absent: that operation keeps its
named gap and its fact. Add a builder here, with the writer it calls, to close one more family.
"""


def _uuid_asset_route(operation):
    from tests.census.inventory_census_D07 import PARAM
    cls = getattr(operation, "cls", None)
    return (cls is not None and cls.__module__.startswith("apps.card_designs.")
            and ("uuid", "asset_id") in PARAM.findall(operation.path))


def png_bytes():
    from io import BytesIO
    from PIL import Image
    buffer = BytesIO()
    Image.new("RGB", (8, 8), (30, 90, 160)).save(buffer, "PNG")
    return buffer.getvalue()


def card_asset(operation, world):
    """A READY card-design artwork row with its bytes: the library `<uuid:asset_id>` the route addresses.

    The route's `asset_id` is CardDesignAsset.asset_id (a UUID). The generic named-row rule would bind the
    inventory `asset` row's integer pk instead and resolve to a 404 before the view runs, so the UUID is bound here.
    """
    if not _uuid_asset_route(operation):
        return {}
    row = world.objects.get("d07_card_asset")
    if row is None:
        from apps.card_designs import assets
        from apps.card_designs.models import CardDesignAsset
        from apps.card_designs.storage import put_bytes
        from apps.evidence.storage import staging_key
        from apps.tenant_migration.gate_runtime import boundary_tenant_write
        with boundary_tenant_write(world.space.pk):
            issued = assets.presign(world.actor, world.space, "background", "image/png")
            created = CardDesignAsset.objects.get(asset_id=issued["asset_id"])
            put_bytes(staging_key(created.object_key), png_bytes(), "image/png")
            row = assets.finalize(world.actor, world.space, created.asset_id)
        world.objects["d07_card_asset"] = row
    return {"asset_id": str(row.asset_id)}


def dispute(operation, world):
    """The space's own dispute: the view looks it up through two scoping calls the selector reader cannot follow."""
    if operation.bare_name != "dispute-detail":
        return {}
    from apps.payments.models_disputes import PaymentDispute
    from tests.census.adapters.d07_models import local_row
    return {"dispute_id": local_row(PaymentDispute, world).pk}


STATION_ROUTES = frozenset({"admin-kiosk-station-detail", "admin-kiosk-station-rotate", "admin-kiosk-station-reveal"})


def kiosk_station(operation, world):
    """A scanner Station from `create_station` (the managed kinds are scanner/handover only).

    The generic row builder takes the first `Station.Kind` choice (event check-in), which `_managed_station`
    (`kind__in=KIOSK_KINDS`) refuses as "No Station matches the given query".
    """
    if operation.bare_name not in STATION_ROUTES:
        return {}
    row = world.objects.get("d07_kiosk_station")
    if row is None:
        from apps.makerspaces.kiosk_station_services import create_station
        from apps.tenant_migration.gate_runtime import boundary_tenant_write
        with boundary_tenant_write(world.space.pk):
            row, _credential, _pin = create_station(world.space, actor=world.actor, name="D07 scanner", kind="scanner")
        world.objects["d07_kiosk_station"] = row
    return {"pk": row.pk}


# Stage each repair-issue control needs before it can succeed (services_issues/services_work `_expect` and quote rules).
ISSUE_STAGES = {"admin-issue-assign": "triaged", "admin-issue-dispatch": "triaged", "admin-issue-start": "triaged",
                "admin-issue-work-log": "triaged", "admin-issue-parts": "triaged", "admin-issue-quote": "triaged",
                "admin-issue-approve": "quote_pending", "admin-issue-payout": "quote_approved",
                "admin-issue-close": "fixed"}


def repair_issue(operation, world):
    """An IssueReport walked to the stage the control needs through the repair writers, never by setting `state`.

    `open_issue` starts a staff job TRIAGED with its work order; `quote` -> `decide_quote` and `fix` are the writers
    that make a pending/approved quote and a FIXED issue. One issue per stage is kept in the world; the HTTP control
    runs in a rolled-back savepoint, so the next probe sees the stage unchanged.
    """
    stage = ISSUE_STAGES.get(operation.bare_name)
    cls = getattr(operation, "cls", None)
    if stage is None or cls is None or not cls.__module__.startswith("apps.maintenance.repairs."):
        return {}
    key = "d07_issue:" + stage
    row = world.objects.get(key)
    if row is None:
        from decimal import Decimal
        from apps.inventory.models import InventoryProduct
        from apps.maintenance.repairs import services_issues as issues, services_work as work
        from apps.tenant_migration.gate_runtime import boundary_tenant_write
        from tests.census.adapters.d07_models import local_row
        from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
        product = local_row(InventoryProduct, world)
        try:
            with boundary_tenant_write(world.space.pk):
                row = issues.open_issue(world.actor, world.space, subject_type="inventory_product", subject=product,
                                        title="D07 census repair")
                if stage in {"quote_pending", "quote_approved"}:
                    row = work.quote(world.actor, row, amount=Decimal("10.00"), currency="usd")
                if stage == "quote_approved":
                    row = work.decide_quote(world.actor, row, approve=True)
                if stage == "fixed":
                    row = issues.fix(world.actor, row, resolution="Fixed for the census")
        except Exception as exc:  # a closed repairs area or authority gap stays a NAMED gap with its cause
            raise UnsupportedAdapter(f"{operation.key}: repair issue could not reach {stage}: "
                                     f"{type(exc).__name__}: {exc}") from exc
        world.objects[key] = row
    return {"pk": row.pk}


from tests.census.adapters import d07_subject_builders_r13 as _r13  # noqa: E402  (round 13: route constants, the subject pattern)

from tests.census.adapters import d07_card_builders_r14e as _r14e  # noqa: E402  (round 14 lane E: card designs)

from tests.census.adapters import d07_subject_builders_r14b as _r14b  # noqa: E402  (round 14 lane B: maintenance, hardware_requests, bookings)

from tests.census.adapters import d07_subject_builders_r14d as _r14d  # noqa: E402  (round 14 lane D: events, operations)

from tests.census.adapters import d07_subject_builders_r14c as _r14c  # noqa: E402  (round 14 lane C: admin_api, accounts, integrations)

from tests.census.adapters import d07_builders_r14a as _r14a  # noqa: E402  (round 14 lane A: payments, shop, procurement, warranty)

from tests.census.adapters import d07_sweep_batch02_rows as _batch02  # 1290 sweep: register the library and GST fixtures; backend/apps/events/certificates/library.py:63-93 and backend/apps/payments/views_tax.py:142-158

BUILDERS = (card_asset, dispute, kiosk_station, repair_issue, *_r13.BUILDERS, *_r14e.BUILDERS, *_r14b.BUILDERS, *_r14d.BUILDERS,
            *_r14c.BUILDERS, *_r14a.BUILDERS, *_batch02.BUILDERS)  # 1290 sweep: add library/GST row preparation; backend/apps/events/certificates/library.py:63-93 and backend/apps/payments/views_tax.py:142-158


def prepare_state(operation, world):
    """Path bindings from every builder that applies to `operation`."""
    bindings = {}
    from tests.census.inv_lanes_D07 import builders as inventory_lane_builders  # D07 inventory lanes: shard-only registration
    for builder in BUILDERS:
        bindings.update(builder(operation, world))
    # 1290 sweep: keep reviewed, live selectors ahead of inventory probe placeholders; backend/apps/events/judging/views_sponsors.py:68-73
    inventory = {}
    for builder in inventory_lane_builders():
        inventory.update(builder(operation, world))
    return {**inventory, **bindings}
