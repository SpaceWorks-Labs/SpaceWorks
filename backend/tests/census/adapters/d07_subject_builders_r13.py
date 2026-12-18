"""Subject / body / path / report-key builders for subject-dependent routes (D07-HARNESS, decision 1064).

THE PATTERN (area lanes: copy it, do not invent another)

A route whose success needs a SUBJECT (a ledger entry, a payment, a saved view), a PATH VALUE the factory cannot guess (a
report key, an area section) or a BODY the serializer sampler cannot derive is made buildable here, never by loosening the
expectation:

1. Add a builder `fn(operation, world) -> dict` to `BUILDERS` (it is chained into `d07_state_builders.BUILDERS`). It returns
   the PATH bindings for that operation, or `{}` when the operation is not its family. The subject is made by the writer
   production uses (service call under `boundary_tenant_write`, as `repair_issue` does), cached in `world.objects` under a
   `d07_<family>` key so every role probe sees the same subject, and the HTTP control runs in a rolled-back savepoint.
2. A path value that is a constant of the route family goes in `ROUTE_BINDINGS` (url name -> bindings) with the reason.
3. The role contract for the route is a ROUTE row (`role_contracts_r13_NN_census_D07.ROUTE_ROWS`, keyed by URL name) when one
   class serves many URL names, otherwise an ordinary class row. State the gate you READ from the handler in the shard docstring.
4. A builder that cannot be built honestly raises `UnsupportedAdapter` with the cause (the family keeps its named gap).

A SUBJECT the census cannot set (a relation other than `staff`) stays a named gap by design (`kinds_r7.SUBJECT`): do not
bind the Space Manager's own row to another actor to make a verdict green.

Families still open (each needs a builder here; the gates are summarised in `handover/reports/codex/D07-HARNESS.md`):
Ledger/Receipt, Payment mark-offline/waive/refund/settlement/deposit-release/bulk, AreaClaim*/AreaPayLink/AreaReminder,
RefundCase*, Pricing*/PriceOverride, procurement ToBuy*, warranty documents, SavedView*, SavedReportView*, ReportSchedule*,
Issue/SubjectSchedule/WorkOrder POST/PATCH, card design badge/holder/jobs/photo-batch.
"""
# 1290 sweep: bind a VIEW_AUDIT preview key that resolves to the generic callback; backend/apps/operations/urls.py:90-107 and report_definitions_coverage.py:22-26
ANALYTICS_PREVIEW_KEY = "evidence-compliance"

# url name -> path bindings that are constants of the route family.
ROUTE_BINDINGS = {
    # AreaOverviewView serves five sections under one URL name; the census exercises `finance`, whose gate
    # (`finance_space`: view_finance or an area-manager action) is the row in `role_contracts_r13_01`.
    "admin-area-overview": {"section": "finance"},
    # ReportExportView takes any exportable, non-subject, non-platform report key; `taken-items` (required_action view_audit,
    # exportable, no identity) is the smallest one, so the row names that key's action.
    "report-export": {"report_key": "taken-items"},
    "admin-eligibility-area": {"area": "booking"},  # eligibility_schema.AREAS; the sampler's placeholder is "Unknown area."
    "analytics-generic": {"report_key": ANALYTICS_PREVIEW_KEY},
}


def route_bindings(operation, world):
    return dict(ROUTE_BINDINGS.get(operation.bare_name, {}))


def notification_feed(operation, world):
    """The notification feed routes need one row the Space Manager's feed shows (a keyless legacy row is visible to every
    reader, `legacy_feed_scope`); a list control over an empty feed has no result witness."""
    if not operation.bare_name.startswith("notifications-"):
        return {}
    from apps.notifications.models import Notification
    from tests.census.adapters.d07_models import local_row
    local_row(Notification, world)
    return {}


# GET list controls that answered an EMPTY result ("home control lacks the declared result witness"): the world holds no row
# the list can show. route name -> the model whose census row (`local_row`: the production-shaped constructor) the list reads.
WITNESS_MODELS = {
    "admin-quizzes": "forms_quiz.Quiz",
    "admin-smart-groups": "groupings.SmartGroup",
    "admin-grouping-dimensions": "groupings.GroupingDimension",
    "admin-room-outages": "maintenance.RoomOutage",
    "admin-subject-maintenance": "maintenance.SubjectMaintenanceSchedule",
    "admin-service-state": "machines.Machine",  # the list is one row per ACTIVE machine of the space
}


def witness_row(operation, world):
    label = WITNESS_MODELS.get(operation.bare_name)
    if label is None or operation.method != "GET":
        return {}
    from django.apps import apps
    from tests.census.adapters.d07_models import local_row
    local_row(apps.get_model(label), world)
    return {}


def quiz_attempt(operation, world):
    """`<int:pk>` of the attempt routes is a QuizAttempt: the writer-built pending-review attempt (its source lookup is
    not statically resolvable, so the generic binding finds no model)."""
    if operation.bare_name not in {"admin-quiz-attempt", "admin-quiz-attempt-grade"}:
        return {}
    from apps.forms_quiz.models import QuizAttempt
    from tests.census.adapters.d07_models import local_row
    return {"pk": local_row(QuizAttempt, world).pk}


BUILDERS = (route_bindings, notification_feed, witness_row, quiz_attempt)
