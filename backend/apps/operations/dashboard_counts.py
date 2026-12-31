import logging
from datetime import timedelta

from django.db.models import Q, Sum
from django.utils import timezone

from .serializers_dashboard import DashboardSerializer
from .dashboard_programmes import programme_counts
from .dashboard_attention import scope_machine_job_members
from .dashboard_due_back import due_back_counts, stock_health_counts
from apps.separability.registry import runtime_active
from apps.accounts import rbac

from apps.hardware_requests.models import (
    PublicProblemReport,
    PublicToolLoan,
)
from apps.integrations.models import EmailLog
from apps.inventory.models import InventoryProduct
from apps.makerspaces.platform import module_enabled, feature_enabled
from apps.makerspaces.local_time import to_local
from apps.machines import role_scope
from apps.operations.stocktake_discipline import approvable_stocktakes
from apps.payments.models import Payment
from apps.payments.outstanding import collectable
from apps.payments.unit_payer_scope import narrow_payments
from apps.warranty.models import Warranty
from apps.makerspaces.constants import MACHINES_MAINTENANCE

logger = logging.getLogger(__name__)


def _failed(counts, area, makerspace, exc):
    """Log a failed counter and name its area (U13) so the UI can say it could not load."""
    logger.error("Dashboard aggregation failed", extra={"makerspace_id": makerspace.pk, "area": area,
                                                        "error_type": type(exc).__name__})
    if area not in counts["failed_areas"]:
        counts["failed_areas"].append(area)


def build_dashboard(
    makerspace,
    *,
    machine_scope=role_scope.EXEMPT,
    machine_only=False,
    direct_collect=False,
    include_pending_payments=True,
    include_failed_emails=True,
    include_events=True,
    include_bookings=True,
    include_hardware=True,
    include_machines=True,
    actor=None,
):
    """Dashboard counters, narrowed two INDEPENDENT ways.

    ``machine_scope`` narrows the machine-derived counters. ``machine_only`` decides
    whether the non-machine counters appear at all. Conflating the two was wrong: roles
    here are editable and action-based, so a custom role can hold ``VIEW_INVENTORY``
    *and* a scoped ``MANAGE_MACHINES``, and treating "has a machine scope" as "is a
    machine-only actor" silently removed hardware and stock counts that role is
    independently authorized for. Machine scoping must narrow machine data without
    revoking other granted actions.
    """
    from apps.operations import views_dashboard
    from .dashboard_handover import handover_home, queue_only_dashboard
    from .dashboard_widgets import build_widgets

    if actor is not None and rbac.is_handout_only(actor, makerspace.pk):
        return queue_only_dashboard(actor, makerspace)

    def scope(queryset, field="makerspace_id"):
        return rbac.scope_by_makerspace(actor, queryset, makerspace_field=field) if actor is not None else queryset

    now = timezone.now()
    today = to_local(makerspace, now).date()
    scoped = machine_scope is not role_scope.EXEMPT
    restricted = machine_only
    if restricted:
        counts = {
            "failed_areas": [],
            "scope_mode": "machine",
            "pending_prints": 0,
            "active_prints": 0,
            "prints_awaiting_collection": 0,
            "warranty_expiring": 0,
            "maintenance_overdue": 0,
        }
    else:
        counts = {
            key: 0
            for key in DashboardSerializer().fields
            if key not in {"scope_mode", "widgets", "queue_tiles", "failed_areas"}
        }
        counts["scope_mode"] = "full"
        counts["failed_areas"] = []
        counts["outstanding_by_currency"] = {}

    if not restricted and include_hardware and feature_enabled(makerspace, "loans.enabled"):
        try:
            # Decision 242(n): a direct or self-checkout loan carries a workflow request AND a
            # tool-loan row; counting both doubled it. Same exclusion as `handover_home`.
            direct = scope(PublicToolLoan.objects.filter(makerspace=makerspace))
            reviewed_overdue = scope(views_dashboard.HardwareRequest.objects.filter(
                makerspace=makerspace,
                status__in=[
                    views_dashboard.HardwareRequest.Status.ISSUED,
                    views_dashboard.HardwareRequest.Status.PARTIALLY_RETURNED,
                ],
                return_due_at__lt=now,
            )).exclude(pk__in=direct.values("request_id")).count()
            direct_overdue = direct.filter(returned_at__isnull=True, due_at__lt=now).count()
            counts["overdue_loans"] = reviewed_overdue + direct_overdue
            counts.update(due_back_counts(actor, makerspace, now))
        except Exception as exc:
            _failed(counts, "inventory", makerspace, exc)
        try:
            counts["pending_requests"] = scope(views_dashboard.HardwareRequest.objects.filter(
                makerspace=makerspace,
                status=views_dashboard.HardwareRequest.Status.PENDING_APPROVAL,
            )).count()
        except Exception as exc:
            _failed(counts, "inventory", makerspace, exc)
        try:
            counts["awaiting_issue"] = scope(views_dashboard.HardwareRequest.objects.filter(
                makerspace=makerspace,
                status=views_dashboard.HardwareRequest.Status.ACCEPTED,
            )).count()
        except Exception as exc:
            _failed(counts, "inventory", makerspace, exc)
        try:
            counts["open_problem_reports"] = scope(PublicProblemReport.objects.filter(
                makerspace=makerspace,
                resolved_at__isnull=True,
            )).count()
        except Exception as exc:
            _failed(counts, "inventory", makerspace, exc)
        try:
            counts["low_stock"] = scope(InventoryProduct.objects.filter(
                makerspace=makerspace,
                is_archived=False,
                available_quantity=0,
            )).count()
            counts.update(stock_health_counts(actor, makerspace))
        except Exception as exc:
            _failed(counts, "inventory", makerspace, exc)
    # Print tiles are machine-service data (the retired `printing` module folded in, 340b):
    # a space without it shows zeros, as the maintenance tile below does without maintenance.
    jobs_on = module_enabled(makerspace, "machine_service")
    if include_machines and jobs_on:
        try:
            from apps.machines.models import MachineServiceRequest

            # Decision 242(n): every machine type's jobs, not just the built-in 3D printer
            # (a laser- or CNC-scoped Machine Manager saw zero). The tile keys keep their
            # historic `*_prints` names so the client contract does not move.
            printers = scope(MachineServiceRequest.objects.filter(makerspace=makerspace))
            prints = scope_machine_job_members(
                printers.filter(role_scope.service_request_scope_q(machine_scope)), actor, makerspace.pk,
            ).distinct()
            counts["pending_prints"] = prints.filter(status=MachineServiceRequest.Status.PENDING).count()
            counts["active_prints"] = prints.filter(status=MachineServiceRequest.Status.IN_PROGRESS).count()
            # Awaiting collection follows COLLECTION authority, which is cumulative and
            # wider than machine scope: a role holding scoped MANAGE_MACHINES plus a
            # DIRECT collect grant can hand over any completed job, so counting only its
            # own machines made the tile disagree with the Handover queue it links to --
            # a job actionable there and invisible here. Built as a separate queryset
            # rather than OR-ing the scope clause, because `scope_q_for` returns an empty
            # `Q()` for an exempt actor and `Q() | X` collapses to `X`.
            awaiting = (printers if direct_collect else prints).filter(
                status=MachineServiceRequest.Status.COMPLETED
            )
            counts["prints_awaiting_collection"] = awaiting.distinct().count()
        except Exception as exc:
            _failed(counts, "machines", makerspace, exc)
    if not restricted and include_failed_emails and module_enabled(makerspace, "email"):
        try:
            counts["failed_emails"] = scope(EmailLog.objects.filter(
                makerspace=makerspace,
                status=EmailLog.Status.FAILED,
                created_at__gte=now - timedelta(days=7),
            )).count()
        except Exception as exc:
            _failed(counts, "email", makerspace, exc)
    if not restricted and include_hardware and feature_enabled(makerspace, "loans.enabled") and module_enabled(makerspace, "stocktake"):
        try:
            counts["stocktakes_awaiting_approval"] = approvable_stocktakes(actor, makerspace).count()
        except Exception as exc:
            _failed(counts, "inventory", makerspace, exc)
    try:
        warranties = scope(Warranty.objects.filter(
            makerspace=makerspace,
            warranty_expires_on__isnull=False,
            warranty_expires_on__lte=today + timedelta(days=30),
        ))
        # Each host kind follows its own parent's warranty switch (#97, C-9).
        loans_on = (not restricted and include_hardware and feature_enabled(makerspace, "loans.enabled")
                    and feature_enabled(makerspace, "inventory.warranty"))
        machines_on = include_machines and feature_enabled(makerspace, "machines.warranty")
        warranties = warranties.filter(
            (Q(asset__isnull=False) if loans_on else Q(pk__in=[]))
            | (Q(machine__isnull=False) if machines_on else Q(pk__in=[]))
        )
        if not runtime_active("warranty"):
            warranties = warranties.none()
        if scoped:
            # The team's own machine warranties, plus asset warranties only when the
            # actor holds non-machine authority: an asset warranty is inventory data, so
            # a machine-only maintainer must not see it, while a mixed role already
            # could and machine scoping has nothing to say about assets.
            in_scope_machine = Q(machine__isnull=False) & role_scope.scope_q_for(
                machine_scope,
                machine_id_paths=("machine_id",),
                type_id_paths=("machine__machine_type_id",),
            )
            warranties = warranties.filter(
                in_scope_machine
                if restricted
                else Q(machine__isnull=True) | in_scope_machine
            )
        counts["warranty_expiring"] = warranties.count()
    except Exception as exc:
        _failed(counts, "warranty", makerspace, exc)
    if include_machines and feature_enabled(makerspace, MACHINES_MAINTENANCE):
        try:
            from apps.maintenance.meters import due_queryset
            from apps.maintenance.models import MaintenanceSchedule

            # persona-fx-machines F9: the list's own rule (calendar or usage meter), so tile and list agree.
            schedules = due_queryset(scope(MaintenanceSchedule.objects.filter(
                machine__makerspace=makerspace,
                is_active=True,
            ), field="machine__makerspace_id"), today)
            # Always scoped: a maintenance schedule names a machine, so there is no
            # non-machine remainder a mixed role could be entitled to.
            if scoped:
                schedules = schedules.filter(
                    role_scope.scope_q_for(
                        machine_scope,
                        machine_id_paths=("machine_id",),
                        type_id_paths=("machine__machine_type_id",),
                    )
                )
            counts["maintenance_overdue"] = schedules.count()
        except Exception as exc:
            _failed(counts, "machines", makerspace, exc)

    if include_pending_payments and not restricted:
        try:
            pending = scope(Payment.objects.filter(
                makerspace=makerspace, status=Payment.Status.PENDING
            ))
            if actor is not None:
                # Unit scope reaches money: the tile counts what the Payments list it links to shows.
                pending = narrow_payments(pending, actor, makerspace.pk, rbac.Action.VIEW_FINANCE)
            pending = collectable(pending)  # decision 2412
            counts["pending_payments"] = pending.count()
            # How much, not just how many. Grouped BY CURRENCY and never summed across
            # them: a space taking both INR and USD has two outstanding figures, and one
            # combined number would be meaningless money.
            counts["outstanding_by_currency"] = {
                row["currency"]: str(row["total"])
                for row in pending.values("currency")
                .annotate(total=Sum("amount"))
                .order_by("currency")
            }
        except Exception as exc:
            _failed(counts, "payments", makerspace, exc)
    elif not restricted:
        counts.pop("pending_payments", None)

    if not restricted:
        try:
            counts.update(programme_counts(makerspace, events=include_events, bookings=include_bookings, actor=actor,
                                           failed_areas=counts["failed_areas"]))
        except Exception as exc:
            _failed(counts, "events", makerspace, exc)
    counts["widgets"] = build_widgets(actor, makerspace) if actor is not None else []
    counts["queue_tiles"] = handover_home(actor, makerspace) if actor is not None else {}
    return counts
