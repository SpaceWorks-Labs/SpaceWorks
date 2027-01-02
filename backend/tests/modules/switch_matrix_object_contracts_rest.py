"""CX11B reviewed object contracts; policy switches live in their owning-area tests.

Keys and responses are selected from handlers, never learned from an HTTP crawl.
The extra URL parameters refer to persisted rows in the shared seeded world.
"""
from dataclasses import dataclass

from tests.modules.switch_matrix_object_contracts import Operation as BaseOperation


@dataclass(frozen=True)
class Operation(BaseOperation):
    seed: str = "base"
    params: tuple = ()
    extra_modules: tuple = ()
    off_codes: tuple = ()
    keys: tuple = ()
    pk_param: bool = True
    foreign_browser: tuple = (404, "not_found")
    foreign_native: tuple = (403, "permission_denied")


MODULES = {"booking": "bookings", "room": "bookings", "issue": "bookings",
           "job": "machine_service", "machine": "machines", "machine_type": "machines",
           "material": "machines", "session": "machines", "supervised": "machines",
           "reimbursement": "event_reimbursements"}
MODULES.update(schedule="machines", vendor="staff_admin", tobuy="staff_admin", machine_tobuy="machines",
               incident="staff_admin", incident_action="staff_admin", use="machines")
MODULES.update(booking_grant="bookings", booking_invite="bookings")
MODULES["machine_batch"] = "machine_service"

OPERATIONS = (
    Operation("booking", "admin-booking-approve", "POST", seed="pending"),
    Operation("booking", "admin-booking-reject", "POST", seed="pending", body=(("reason", "Room unavailable"),)),
    Operation("booking", "admin-booking-cancel", "POST", body=(("reason", "Booker requested cancellation"),)),
    Operation("booking", "admin-booking-complete", "POST", seed="ended"),
    Operation("booking", "admin-booking-no-show", "POST", seed="ended"),
    Operation("booking", "admin-booking-readiness"),
    Operation("booking", "admin-booking-details-edit", "PATCH", "bookings.staff_tools",
              body=(("note", "Retained reservation note — 工房"),)),
    Operation("booking", "admin-booking-time-edit", "POST", "bookings.staff_tools", seed="move"),
    Operation("booking", "admin-booking-restore", "POST", "bookings.staff_tools", seed="cancelled"),
    Operation("room", "admin-bookable-space-clone", "POST", "bookings.clone", status=201),
    Operation("room", "admin-space-booking-list"),
    Operation("room", "admin-booking-arrival-resolve", "POST", "bookings.checkin", seed="arrival",
              feature_code="not_found", extra_modules=()),
    Operation("room", "admin-booking-arrival-confirm", "POST", "bookings.checkin", seed="arrival",
              feature_code="not_found"),
    Operation("room", "admin-booking-arrival-reverse", "POST", "bookings.checkin", seed="arrived",
              params=(("booking_id", "booking"),), feature_code="not_found"),
    Operation("room", "admin-booking-arrival-depart", "POST", seed="arrival",
              params=(("booking_id", "booking"),), body=(("outcome", "all_good"), ("remark", "Retained departure"))),
    # Issue lookup currently hides the row when the module is off.
    Operation("issue", "admin-booking-issue-resolve", "POST", seed="issue", module_code="not_found",
              body=(("note", "Repair verified"),)),
    Operation("room", "admin-bookable-space-photos"),
    Operation("room", "admin-bookable-space-photo-order", "PUT", body=(("order", []),)),
    Operation("machine_type", "machine-type-intake", feature="machines.structured_intake",
              params=(("makerspace_id", "tenant"), ("type_id", "machine_type")),
              extra_modules=("machine_service",), off_codes=(("machine_service", "feature_disabled"),)),
    Operation("material", "machine-material-detail", "PATCH", "machines.material_catalogue",
              body=(("name", "Retained material name"),), params=(("makerspace_id", "tenant"),),
              module_code="module_disabled", feature_code="feature_disabled"),
    Operation("material", "machine-material-detail", "DELETE", "machines.material_catalogue", status=204,
              params=(("makerspace_id", "tenant"),)),
    Operation("job", "admin-machine-service-request-detail"),
    Operation("job", "admin-machine-service-request-accept", "POST", seed="job_pending",
              body=(("estimated_minutes", 10),)),
    Operation("job", "admin-machine-service-request-reject", "POST", seed="job_pending",
              body=(("reason", "Unsupported material"),)),
    Operation("job", "admin-machine-service-request-cancel", "POST", seed="job_pending",
              body=(("reason", "Requested by owner"),)),
    Operation("job", "admin-machine-service-request-start", "POST", seed="job_accepted"),
    Operation("job", "admin-machine-service-request-complete", "POST", seed="job_running",
              body=(("actual_minutes", 10), ("consumptions", []))),
    Operation("job", "admin-machine-service-request-fail", "POST", seed="job_running",
              body=(("reason", "Bad source material"), ("percent_complete", 20), ("actual_minutes", 2),
                    ("consumptions", []), ("fault", "member"), ("code", "other"))),
    Operation("job", "admin-machine-service-request-collect", "POST", seed="job_completed"),
    Operation("job", "admin-machine-job-request-changes", "POST", seed="job_pending",
              body=(("code", "wrong_format"), ("message", "Export the vector paths"))),
    Operation("job", "admin-machine-job-quote", "POST", seed="job_priced", body=(("estimated_minutes", 10),)),
    Operation("job", "admin-machine-job-batch-start", "POST", "machines.batch_start", seed="job_batch",
              pk_param=False, params=(("makerspace_id", "tenant"),)),
    Operation("machine_batch", "admin-machine-job-batch-complete", "POST", seed="job_batch_running",
              body=(("actual_minutes", 20),)),
    Operation("job", "admin-machine-job-reorder", "POST", seed="job_accepted", body=(("position", 1),)),
    Operation("job", "admin-machine-job-urgent", "POST", seed="job_accepted",
              body=(("urgent", True), ("reason", "Workshop today"))),
    Operation("job", "admin-machine-job-assign", "POST", seed="job_accepted"),
    Operation("job", "admin-machine-job-uncollected", "POST", seed="job_completed"),
    Operation("job", "admin-machine-job-consumables", params=(("makerspace_id", "tenant"),)),
    Operation("session", "admin-machine-session-stop", "POST", "machines.sessions", seed="session_live",
              module_code="not_found", feature_code="not_found"),
    Operation("session", "admin-machine-session-amend", "POST", "machines.sessions", seed="session_closed",
              body=(("minutes", 12), ("reason", "Meter checked")), module_code="not_found", feature_code="not_found"),
    Operation("session", "admin-machine-session-confirm", "POST", "machines.sessions", seed="session_closed",
              module_code="not_found", feature_code="not_found"),
)

OPERATIONS += (
    Operation("room", "admin-booking-pass-template", feature="bookings.passes", feature_code="not_found"),
    Operation("room", "admin-booking-pass-template", "PUT", "bookings.passes", feature_code="not_found"),
    Operation("room", "admin-booking-pass-preview", "POST", "bookings.passes", feature_code="not_found"),
    Operation("room", "admin-booking-pass", "POST", "bookings.passes", seed="arrived",
              params=(("booking_id", "booking"),), feature_code="not_found"),
    *(Operation("booking", name, feature="bookings.confirmations", seed="owner_booking", pk_param=False,
                params=(("makerspace_slug", "tenant.slug"), ("public_token", "booking.public_token")),
                feature_code="not_found") for name in (
        "member-booking-confirmation", "member-booking-confirmation-png", "member-booking-calendar")),
    Operation("room", "admin-recurring-bookings", "POST", "bookings.recurring", seed="recurring"),
    Operation("room", "admin-space-organization-booking-choices", feature="bookings.organization_bookings", seed="organization"),
    Operation("room", "admin-space-organization-booking", "POST", "bookings.organization_bookings", seed="organization", status=201),
    Operation("booking_grant", "admin-booking-staff-grant-detail", "PATCH", "bookings.staff_grants", seed="staff_grant",
              body=(("permissions", ["check_in"]),)),
    Operation("booking_grant", "admin-booking-staff-grant-revoke", "POST", "bookings.staff_grants", seed="staff_grant"),
    Operation("booking_invite", "admin-booking-staff-invite-revoke", "POST", "bookings.staff_grants", seed="staff_grant"),
    Operation("room", "admin-booking-broadcasts", feature="bookings.broadcasts", seed="broadcast"),
    Operation("room", "admin-booking-broadcasts", "POST", "bookings.broadcasts", seed="broadcast", status=201),
    Operation("room", "admin-booking-broadcast-queue", "POST", "bookings.broadcasts", seed="broadcast",
              params=(("campaign_id", "campaign"),)),
    Operation("room", "admin-booking-broadcast-cancel", "POST", "bookings.broadcasts", seed="broadcast",
              params=(("campaign_id", "campaign"),)),
    Operation("supervised", "member-supervised-session", feature="machines.supervised_sessions", seed="supervised"),
    Operation("supervised", "member-supervised-people", feature="machines.supervised_sessions", seed="supervised"),
    Operation("supervised", "member-supervised-supervisee-remove", "DELETE", "machines.supervised_sessions",
              seed="supervised", params=(("user_id", "booker"),)),
    Operation("supervised", "member-supervised-use-start", "POST", "machines.supervised_sessions", seed="supervised", status=201),
    Operation("supervised", "member-supervised-session-close", "POST", "machines.supervised_sessions", seed="supervised"),
    Operation("use", "member-supervised-use-end", "POST", "machines.supervised_sessions", seed="supervised_use"),
    Operation("schedule", "admin-maintenance-schedule-detail", "PATCH", "machines.maintenance", seed="schedule",
              body=(("description", "Retained maintenance edit"),), module_code="capability_disabled", feature_code="capability_disabled"),
    Operation("schedule", "admin-maintenance-schedule-deactivate", "POST", "machines.maintenance", seed="schedule",
              module_code="capability_disabled", feature_code="capability_disabled"),
    Operation("machine", "admin-machine-warranty", feature="machines.warranty", seed="warranty",
              module_code="capability_disabled", feature_code="capability_disabled"),
    Operation("machine", "admin-machine-warranty", "PUT", "machines.warranty", seed="warranty",
              body=(("vendor_name", "Retained supplier"),), module_code="capability_disabled", feature_code="capability_disabled"),
    Operation("vendor", "procurement:procurement-vendor-detail", "PATCH", "inventory.vendors", seed="vendor",
              keys=("inventory.vendors",), params=(("makerspace_id", "tenant"),),
              body=(("name", "Retained supplier"),), feature_code="capability_disabled"),
    *(Operation("tobuy", "procurement:to-buy-detail", method, "inventory.tobuy", seed="tobuy",
                keys=("inventory.tobuy", "machines.tobuy", "machines"),
                body=(("name", "Retained procurement edit"),) if method == "PATCH" else (),
                feature_code="not_found", module_code="not_found",
                status=204 if method == "DELETE" else 200)
      for method in ("GET", "PATCH", "DELETE")),
    Operation("incident", "admin-incident-detail", feature="safety.incidents", seed="incident", keys=("safety.incidents",)),
    Operation("incident", "admin-incident-detail", "PATCH", "safety.incidents", seed="incident", keys=("safety.incidents",),
              body=(("title", "Retained safety edit"),)),
    Operation("incident", "admin-incident-actions", "POST", "safety.incidents", seed="incident", status=201,
              keys=("safety.incidents",), body=(("description", "Check the guard"),)),
    Operation("incident_action", "admin-incident-action-detail", "PATCH", "safety.incidents", seed="incident",
              keys=("safety.incidents",), body=(("done", True),)),
)

# Every reimbursement route/method, including owner and receipt routes, uses a real
# event, programme, grant, award, claim and receipt rather than missing-id probes.
REIMBURSEMENT_OPERATIONS = (
    ("admin-event-reimbursement-programme", "GET"),
    ("admin-event-reimbursement-programme", "POST"),
    ("admin-event-reimbursement-programme", "PATCH"),
    ("admin-event-reimbursement-request-list", "GET"),
    ("admin-event-reimbursement-request-decide", "POST"),
    ("admin-event-reimbursement-crew-pool", "POST"),
    ("admin-event-reimbursement-direct-booking", "POST"),
    ("admin-event-reimbursement-direct-booking-cancel", "POST"),
    ("admin-event-reimbursement-staff-claim", "GET"),
    ("admin-event-reimbursement-staff-claim", "POST"),
    ("admin-event-reimbursement-claim-list", "GET"),
    ("admin-event-reimbursement-claim-detail", "GET"),
    ("admin-event-reimbursement-claim-review", "POST"),
    ("admin-event-reimbursement-claim-extend", "POST"),
    ("admin-event-reimbursement-attendance-attest", "POST"),
    ("admin-event-reimbursement-receipt-override", "POST"),
    ("admin-event-reimbursement-claim-correct-decision", "POST"),
    ("member-event-reimbursement", "GET"),
    ("member-event-reimbursement", "POST"),
    ("member-event-reimbursement-request-submit", "POST"),
    ("member-event-reimbursement-request-withdraw", "POST"),
    ("member-event-reimbursement-award-accept", "POST"),
    ("member-event-reimbursement-award-decline", "POST"),
    ("member-event-reimbursement-claim", "GET"),
    ("member-event-reimbursement-claim", "PUT"),
    ("member-event-reimbursement-claim-submit", "POST"),
    ("member-event-reimbursement-claim-appeal", "POST"),
    ("member-event-receipt-file-create", "POST"),
    ("member-event-receipt-file-detail", "GET"),
    ("member-event-receipt-file-detail", "DELETE"),
    ("member-event-receipt-file-complete", "POST"),
)
OPERATIONS += tuple(Operation("reimbursement", name, method, extra_modules=("events",),
    status=(201 if (name, method) in {
        ("admin-event-reimbursement-programme", "POST"),
        ("admin-event-reimbursement-crew-pool", "POST"), ("admin-event-reimbursement-staff-claim", "POST"),
        ("admin-event-reimbursement-attendance-attest", "POST"), ("admin-event-reimbursement-receipt-override", "POST"),
        ("member-event-reimbursement", "POST"), ("member-event-receipt-file-create", "POST")}
        else 202 if name == "member-event-receipt-file-complete" else 200),
    seed="outside_transaction" if name == "member-event-receipt-file-create" else "base",
    feature={"admin-event-reimbursement-crew-pool": "events.crew_claims",
             "admin-event-reimbursement-staff-claim": "events.staff_claims"}.get(name),
    foreign_browser=(403, "permission_denied") if name.startswith("admin-") else (404, "not_found"))
    for name, method in REIMBURSEMENT_OPERATIONS)


SHARDS = 6  # 76 cases x 2 phases passed the 150-per-file limit at five shards


def keys_for(operation):
    return operation.keys or (MODULES[operation.target], *operation.extra_modules,
                             *((operation.feature,) if operation.feature else ()))


def route_kwargs(operation):
    """Nonexistent placeholders solely for the structural URL/method guard; never HTTP probes."""
    from uuid import UUID
    kwargs = {"pk": 1} if operation.pk_param else {}
    kwargs.update({key: ("matrix" if value.endswith(".slug") else UUID(int=1) if value.endswith(".public_token") else 1)
                   for key, value in operation.params})
    if "type_id" in kwargs:
        kwargs.pop("pk", None)
    if operation.target == "reimbursement":
        if operation.name.startswith("member-"):
            kwargs["makerspace_id"] = 1
        if operation.name.endswith(("request-decide", "direct-booking", "direct-booking-cancel")):
            kwargs["request_id"] = 1
        if operation.name.endswith(("claim-detail", "claim-review", "claim-extend", "attendance-attest", "receipt-override", "claim-correct-decision")):
            kwargs["claim_id"] = 1
        if operation.name.endswith(("receipt-file-detail", "receipt-file-complete")):
            kwargs["asset_id"] = 1
    return kwargs


def object_cases(shard, shards=SHARDS):
    cases = [(index, key, native) for index, operation in enumerate(OPERATIONS)
             for key in keys_for(operation)
             for native in (False, True)]
    return cases[shard::shards]


def case_id(case):
    index, key, native = case
    op = OPERATIONS[index]
    return f"{'native' if native else 'web'}:{key}:{op.method}:{op.name}"
