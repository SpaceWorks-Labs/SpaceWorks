"""COMP-1 (decision 976): producers and live-authority checks for the operational notice events.

Events (catalogue in `integrations/notification_catalog_wiring.py`): `consumable_low`, `warranty_expiring`,
`stock_transfer`, `work_order_assigned`, `machine_downtime`, `supervised_session` and `day_pass_sold`. Each producer is a
fail-safe adapter (`safe_adapter`: a notice never undoes the workflow that triggered it), writes one intent per source
revision and audience through the shared `fanout`, and carries ids and a subject name only. Recipients, channels, quiet
hours and personal preferences are the notification platform's, never chosen here.

Every source predicate reloads the subject through `rbac.scope_notification_policy` (the current tenant) at send, retry
and digest time, so a stale intent for a deleted, reassigned, closed or restored subject is dropped rather than sent.
"""
from decimal import Decimal

from django.utils.translation import gettext

from apps.accounts import rbac
from apps.hardware_requests.notifications_p2 import fanout, revision, safe_adapter
from apps.integrations.destinations import NotificationScope
from apps.integrations.notification_links import local_link
from apps.integrations.notification_sources import NotificationSource, register_source

CONSUMABLE, WARRANTY, TRANSFER = "machines.consumable_low", "warranty.expiry", "operations.stock_transfer"
WORK_ORDER, DOWNTIME, SUPERVISED, DAY_PASS = ("maintenance.work_order", "machines.downtime",
                                               "machines.supervised_session", "membership.day_pass")


def _scoped(model, envelope):
    return rbac.scope_notification_policy(model.objects.all(), makerspace_id=envelope.makerspace_id)


def _body(space, subject, text, section, audience="admin"):
    return {"subject": subject, "text": text, "html": "", "link": local_link(space, audience, section)}


# --- consumable_low -------------------------------------------------------------------------------------------------
def _pool_label(pool):
    return " ".join(part for part in (pool.material, pool.color) if part) or str(pool.pk)


def _episodes(envelope_or_space, kind, source, event, audience):
    """How many distinct episodes (revisions) this source has already raised for an audience.

    A low-stock alert or an assignment is exactly-once PER EPISODE: the dedup key carries the episode number, so a pool
    that is refilled and runs low again, or an order handed back to an earlier assignee, is announced again (REVIEW-984).
    """
    from apps.integrations.models_contract import NotificationEnvelope
    space_id = getattr(envelope_or_space, "makerspace_id", None) or envelope_or_space.pk
    return NotificationEnvelope.objects.filter(
        makerspace_id=space_id, source_kind=kind, source_id=str(source), event=event, audience=audience,
    ).values("revision").distinct().count()


def _pool_version(pool, episode=None):
    # Normalised: an unsaved instance holds ints, a reloaded one Decimals, and both must give one revision.
    if episode is None:  # the NEXT episode to raise
        episode = _episodes(pool.makerspace, CONSUMABLE, pool.pk, "consumable_low", "staff") + 1
    return revision(pool.pk, f"{Decimal(pool.initial_grams):.2f}", f"{Decimal(pool.low_threshold_grams):.2f}", episode)


def _pool_low(pool):
    if not pool.is_active or not pool.low_threshold_grams:
        return False
    # Django can leave DecimalField inputs as strings on the instance during save signals.
    threshold = Decimal(str(pool.low_threshold_grams))
    return threshold > 0 and Decimal(str(pool.remaining_grams)) <= threshold


def _eligible_pool(envelope):
    from apps.machines.models import MachineConsumablePool
    pool = _scoped(MachineConsumablePool, envelope).filter(pk=envelope.source_id).first()
    if not (pool and envelope.audience == "staff" and _pool_low(pool)):
        return False
    latest = _episodes(envelope, CONSUMABLE, pool.pk, "consumable_low", "staff")  # only the newest episode is live
    return _pool_version(pool, latest) == envelope.revision


@safe_adapter
def notify_consumable_low(pool):
    if not _pool_low(pool):
        return None
    remaining = pool.remaining_grams
    if isinstance(remaining, str):
        remaining = Decimal(remaining)
    space, values = pool.makerspace, {"name": _pool_label(pool), "left": f"{remaining:f}"}
    return fanout(space=space, feature="stock", stream="stock", event="consumable_low", kind=CONSUMABLE,
                  source=pool.pk, version=_pool_version(pool), subject=pool,
                  staff=_body(space, gettext("%(name)s is running low") % values,
                              gettext("%(name)s has %(left)s left, at or below its low-stock level.") % values,
                              "consumables"),
                  scope=NotificationScope(machine=pool.machine_id, machine_type=pool.machine_type_id),
                  context={"pool_id": pool.pk})


# --- warranty_expiring ----------------------------------------------------------------------------------------------
def _warranty_label(warranty):
    host = warranty.machine or warranty.asset
    return getattr(host, "name", "") or getattr(host, "asset_tag", "") or str(warranty.pk)


def _eligible_warranty(envelope):
    from apps.warranty.models import Warranty
    from apps.warranty.status import STATUS_EXPIRING_SOON, warranty_status
    from apps.makerspaces.local_time import to_local
    from django.utils import timezone
    row = _scoped(Warranty, envelope).filter(pk=envelope.source_id).first()
    today = to_local(envelope.makerspace, timezone.now()).date()
    return bool(row and envelope.audience == "staff" and revision(row.pk, row.warranty_expires_on) == envelope.revision
                and warranty_status(row, today) == STATUS_EXPIRING_SOON)


@safe_adapter
def notify_warranty_expiring(warranty):
    space, values = warranty.makerspace, {"name": _warranty_label(warranty), "date": warranty.warranty_expires_on}
    return fanout(space=space, feature="stock", stream="stock", event="warranty_expiring", kind=WARRANTY,
                  source=warranty.pk, version=revision(warranty.pk, warranty.warranty_expires_on), subject=warranty,
                  staff=_body(space, gettext("Warranty for %(name)s ends soon") % values,
                              gettext("The warranty for %(name)s ends on %(date)s.") % values, "warranty"),
                  scope=NotificationScope(machine=warranty.machine_id),
                  context={"warranty_id": warranty.pk})


# --- stock_transfer -------------------------------------------------------------------------------------------------
def _eligible_transfer(envelope):
    from apps.operations.models import StockTransfer
    row = StockTransfer.objects.filter(pk=envelope.source_id, destination_makerspace_id=envelope.makerspace_id,
                                       status=StockTransfer.Status.APPLIED).first()
    return bool(row and envelope.audience == "staff")


@safe_adapter
def notify_stock_transfer(transfer):
    """Tell the RECEIVING space's stock staff (the same space for a move between containers)."""
    from apps.makerspaces.models import Makerspace
    space = Makerspace.objects.filter(pk=transfer.destination_makerspace_id).first()
    if space is None:
        return None
    cross = transfer.destination_makerspace_id != transfer.makerspace_id
    return fanout(space=space, feature="stock", stream="stock", event="stock_transfer", kind=TRANSFER,
                  source=transfer.pk, version=revision(transfer.pk, transfer.status), subject=transfer,
                  staff=_body(space, gettext("Stock received from another makerspace") if cross
                              else gettext("Stock was moved"),
                              gettext("A stock transfer was recorded."), "transfers"),
                  context={"transfer_id": transfer.pk})


# --- work_order_assigned --------------------------------------------------------------------------------------------
def _eligible_work_order(envelope):
    from apps.maintenance.models import WorkOrder
    row = _scoped(WorkOrder, envelope).filter(pk=envelope.source_id).first()
    if not (row and envelope.audience == "requester" and row.assignee_id == envelope.recipient_id
            and row.status in WorkOrder.OPEN_STATUSES):
        return False
    latest = _episodes(envelope, WORK_ORDER, row.pk, "work_order_assigned", "requester")
    return revision(row.pk, row.assignee_id, latest) == envelope.revision


@safe_adapter
def notify_work_order_assigned(order):
    """Personal notice to the assignee (a creator who assigns themselves is filtered by the signal)."""
    assignee = order.assignee
    if assignee is None:
        return None
    space, values = order.makerspace, {"title": order.title}
    return fanout(space=space, feature="maintenance", stream="maintenance", event="work_order_assigned",
                  kind=WORK_ORDER, source=order.pk, subject=order,
                  version=revision(order.pk, order.assignee_id,
                                   _episodes(space, WORK_ORDER, order.pk, "work_order_assigned", "requester") + 1),
                  owner=assignee, rooms=False,
                  own=_body(space, gettext("A work order was assigned to you"),
                            gettext("Work order: %(title)s") % values, "repairs"),
                  context={"work_order_id": order.pk})


# --- machine_downtime -----------------------------------------------------------------------------------------------
def _eligible_downtime(envelope):
    from apps.machines.models import MachineDowntime
    row = _scoped(MachineDowntime, envelope).filter(pk=envelope.source_id).first()
    return bool(row and envelope.audience == "staff")


@safe_adapter
def notify_machine_downtime(row):
    machine, space = row.machine, row.machine.makerspace
    values = {"machine": machine.name, "kind": row.get_kind_display().lower()}
    return fanout(space=space, feature="maintenance", stream="maintenance", event="machine_downtime", kind=DOWNTIME,
                  source=row.pk, version=revision(row.pk, row.kind), subject=row,
                  staff=_body(space, gettext("%(machine)s is out of service") % values,
                              gettext("%(machine)s was taken out of service (%(kind)s).") % values, "machines"),
                  scope=NotificationScope(machine=machine.pk, machine_type=machine.machine_type_id),
                  context={"machine_id": machine.pk, "downtime_id": row.pk})


# --- supervised_session ---------------------------------------------------------------------------------------------
def _eligible_supervised(envelope):
    from apps.machines.models import SupervisedParticipant
    row = SupervisedParticipant.objects.filter(
        session__makerspace_id=envelope.makerspace_id, session_id=envelope.source_id,
        user_id=envelope.recipient_id, removed_at__isnull=True, session__closed_at__isnull=True).first()
    return bool(row and envelope.audience == "requester"
                and revision(row.session_id, row.user_id, row.added_at) == envelope.revision)


@safe_adapter
def notify_supervised_session(participant):
    session, space = participant.session, participant.session.makerspace
    values = {"machine": session.machine.name}
    return fanout(space=space, feature="certifications", stream="certifications", event="supervised_session",
                  kind=SUPERVISED, source=session.pk,
                  version=revision(session.pk, participant.user_id, participant.added_at), subject=session,
                  owner=participant.user, rooms=False,
                  own=_body(space, gettext("You were added to a supervised session"),
                            gettext("You may use %(machine)s while this supervised session is open.") % values,
                            "machines", "member"),
                  context={"session_id": session.pk})


# --- day_pass_sold --------------------------------------------------------------------------------------------------
def _eligible_day_pass(envelope):
    from apps.makerspaces.models import GuestPass
    row = _scoped(GuestPass, envelope).filter(pk=envelope.source_id, kind=GuestPass.Kind.DAY).exclude(
        status=GuestPass.Status.REVOKED).first()
    return bool(row and envelope.audience == "staff")


@safe_adapter
def notify_day_pass_sold(guest_pass):
    """A staff heads-up that a day pass was sold or desk-issued; never names the holder."""
    space, values = guest_pass.makerspace, {"date": guest_pass.pass_date}
    return fanout(space=space, feature="members", stream="membership", event="day_pass_sold", kind=DAY_PASS,
                  source=guest_pass.pk, version=revision(guest_pass.pk, "sold"), subject=guest_pass,
                  staff=_body(space, gettext("A day pass was sold"),
                              gettext("A day pass for %(date)s was issued.") % values, "members"),
                  rooms=False, context={"guest_pass_id": guest_pass.pk})


def register():
    for kind, predicate in ((CONSUMABLE, _eligible_pool), (WARRANTY, _eligible_warranty),
                            (TRANSFER, _eligible_transfer), (WORK_ORDER, _eligible_work_order),
                            (DOWNTIME, _eligible_downtime), (SUPERVISED, _eligible_supervised),
                            (DAY_PASS, _eligible_day_pass)):
        register_source(kind, NotificationSource(predicate))
