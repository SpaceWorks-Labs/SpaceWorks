"""CX11B fixtures and switch runner, reusing the reviewed transport/SQL guards."""
from datetime import timedelta
from contextlib import contextmanager
import re
from unittest.mock import patch

from django.apps import apps
from django.core.cache import cache
from django.db import connection
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.bookings.models import Booking
from apps.makerspaces.capabilities import FEATURES
from tests.accounts.account_factories import make_staff
from tests.modules.switch_matrix_helpers import MODULE_KEYS, dependents_closure, live_space
from tests.modules.switch_matrix_object_helpers import (
    client_for, no_domain_writes as _transport_no_writes, object_world, response_pair, retained,
)
from tests.modules.switch_matrix_object_contracts_rest import OPERATIONS
from tests.modules.test_switch_matrix_objects_rest_isolation import separate_on_case, rolled_back
from tests.modules.test_switch_matrix_objects_rest_additional_support import send


def _no_write(execute, sql, params, many, context):
    from sqlparse import lexer, tokens as T
    forbidden = {"INSERT", "UPDATE", "DELETE", "MERGE", "CREATE", "ALTER", "DROP", "TRUNCATE",
                 "REPLACE", "COPY", "GRANT", "REVOKE", "CALL", "DO", "INTO"}
    # Scan the LEXER token stream of EVERY statement (CTE bodies included). sqlparse.parse() also runs
    # the grouping pass, which refuses big statements ("Maximum number of tokens exceeded", e.g. the
    # teams export); write detection only needs keyword classification, so it skips grouping and has
    # no size limit. Strings/comments are data; UPDATE in FOR [NO KEY] UPDATE is a row lock.
    previous = []
    for ttype, value in lexer.tokenize(sql):
        if ttype in T.Whitespace or ttype in T.Comment:
            continue
        word = value.upper()
        if ttype in T.Punctuation and value == ";":
            previous = []  # a new statement starts
            continue
        keyword = ttype in T.Keyword
        locking = word == "UPDATE" and (previous[-1:] == ["FOR"] or previous[-3:] == ["FOR", "NO", "KEY"])
        # sqlparse classifies ROLLBACK as DML. Transaction control undoes
        # writes; it must remain available when a guarded refusal unwinds.
        control = word in {"BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT", "RELEASE"}
        changing = (ttype in T.Keyword.DDL or
                    ttype in T.Keyword.DML and word != "SELECT" and not control or keyword and word in forbidden)
        assert not (changing and not locking), sql[:160]
        previous.append(word)
    assert not re.search(r'\b(?:ensure_login|drop_login)"?\s*\(', sql, re.I), "Database-role DDL is forbidden in switch refusals"
    return execute(sql, params, many, context)


@contextmanager
def no_domain_writes():
    # Keep the existing real authentication boundary. Extend its detector to
    # CTE DML and SECURITY DEFINER role provisioning as well as plain ORM writes.
    attempts = []
    detector = _no_write
    def recorded(execute, sql, params, many, context):
        try:
            return detector(execute, sql, params, many, context)
        except AssertionError:
            attempts.append(sql[:160])
            raise
    with patch("tests.modules.switch_matrix_object_helpers._no_write", recorded), _transport_no_writes():
        yield
    assert attempts == [], attempts


def switch(space, key, *, original=None):
    field = "enabled_features" if "." in key else "enabled_modules"
    if original is not None:
        setattr(space, field, original)
    else:
        original = list(getattr(space, field))
        off = {key} if "." in key else {key} | dependents_closure(key)
        if "." in key:
            while True:
                children = {name for name, definition in FEATURES.items() if set(definition.requires_features) & off}
                if children <= off:
                    break
                off |= children
        setattr(space, field, sorted(set(original) - off))
    space.save(update_fields=[field])
    cache.clear()
    return original


def command_audits():
    """Without the sampled row-level security capability row: PostgreSQL writes it once per process, whichever test
    comes first, and no route under test writes it (the same exclusion as in switch_matrix_object_helpers)."""
    return AuditLog.objects.exclude(action="rls.capability_used")


def domain_rows():
    """Include children, money, evidence and append-only audit rows, including timestamps."""
    labels = {"bookings", "machines", "event_reimbursements", "events", "payments", "audit", "maintenance",
              "procurement", "warranty", "inventory", "integrations", "operations", "boxes", "evidence", "shop"}
    quote, statements, result = connection.ops.quote_name, [], {}
    for model in apps.get_models():
        if model._meta.app_label not in labels or not model._meta.managed or model._meta.proxy or model._meta.swapped:
            continue
        statements.append(f"SELECT '{model._meta.label}', count(*), "
            f"md5(COALESCE(string_agg(to_jsonb(t)::text, '' ORDER BY t.{quote(model._meta.pk.column)}), '')) "
            f"FROM {quote(model._meta.db_table)} t"
            + (" WHERE t.action <> 'rls.capability_used'" if model is AuditLog else ""))
    with connection.cursor() as cursor:
        for start in range(0, len(statements), 128):
            cursor.execute(" UNION ALL ".join(statements[start:start + 128]))
            result.update({row[0]: (row[1], row[2]) for row in cursor.fetchall()})
    return result


def world(operation, native):
    space, client, objects = object_world(native)
    actor = User.objects.get(username="sx-real-object-manager")
    from tests.rbac_f6_helpers import community_member
    member = community_member(space, "cx11b-booker").user
    room = objects["room"]
    room.approval_mode = "instant"
    room.save(update_fields=["approval_mode"])
    now = timezone.now()
    start = now + timedelta(days=3)
    if operation.seed in {"arrival", "arrived", "issue"}:
        start = now - timedelta(minutes=5)
    if operation.seed == "ended":
        start = now - timedelta(hours=2)
    booking = Booking.objects.create(space=room, member=member, name="Retained borrower", email=member.email,
        starts_at=start, ends_at=start + timedelta(hours=1), status="pending" if operation.seed == "pending" else "confirmed")
    objects["booking"] = booking
    objects["booker"] = member
    body = dict(operation.body)
    if operation.seed == "move":
        body.update(starts_at=(start + timedelta(days=1)).isoformat(),
                    ends_at=(start + timedelta(days=1, hours=1)).isoformat())
    if operation.seed == "cancelled":
        from apps.bookings.services_transitions import cancel_booking
        objects["booking"] = cancel_booking(booking, actor=actor)
    if operation.seed in {"arrival", "arrived"}:
        from apps.bookings.services_arrival import confirm_arrival, qr_value
        if operation.name in {"admin-booking-arrival-resolve", "admin-booking-arrival-confirm"}:
            body["credential"] = qr_value(booking)
        if operation.seed == "arrived":
            objects["booking"] = confirm_arrival(room, qr_value(booking), actor=actor)
            body = dict(operation.body)
    if operation.seed == "issue":
        from apps.bookings.services_departure import record_departure
        from apps.bookings.models_departure import BookingIssue
        objects["booking"] = record_departure(booking, actor=actor, outcome="damaged", remark="Loose door handle")
        objects["issue"] = BookingIssue.objects.get(booking=booking)
    if operation.target == "material":
        from apps.machines.models_materials import MachineMaterial
        objects["material"] = MachineMaterial.objects.create(makerspace=space,
            machine_type=objects["machine_type"], name="Retained material", colours=["Natural"])
    if operation.target in {"job", "machine_batch"}:
        from apps.machines.models import ServiceQueue
        from apps.machines import role_scope, service_workflow as workflow
        queue = ServiceQueue.objects.create(makerspace=space, machine_type=objects["machine_type"], name="Retained queue")
        job = workflow.submit(queue, member, member=member, actor=actor,
            requester_name="Retained borrower", contact_email=member.email, contact_phone="", title="Retained job")
        if operation.seed in {"job_accepted", "job_running", "job_completed", "job_batch", "job_batch_running"}:
            job = workflow.accept(job, actor, estimated_minutes=10)
        if operation.seed in {"job_running", "job_completed"}:
            job = workflow.start(job, actor, role_scope.EXEMPT, machine_id=objects["machine"].pk)
        if operation.seed == "job_completed":
            job = workflow.complete(job, actor, actual_minutes=10, consumptions=[])
            type(job).objects.filter(pk=job.pk).update(completed_at=now - timedelta(days=15))
            job.refresh_from_db()
        objects.update(job=job, queue=queue)
        if operation.seed == "job_priced":
            from apps.machines.models import MakerspaceMachineTypePricing
            kind = objects["machine_type"]
            kind.capability_config = dict(kind.capability_config or {}, metering_unit="minutes", requires_booking=False)
            kind.save(update_fields=["capability_config"])
            MakerspaceMachineTypePricing.objects.create(makerspace=space, machine_type=objects["machine_type"],
                rate_per_unit="2.00", flat_fee="5.00", payment_enabled=True)
        if operation.seed in {"job_batch", "job_batch_running"}:
            second = workflow.submit(queue, member, member=member, actor=actor, requester_name="Retained borrower",
                contact_email=member.email, contact_phone="", title="Second batch job")
            second = workflow.accept(second, actor, estimated_minutes=10)
            objects["second_job"] = second
            if operation.seed == "job_batch":
                body = {"job_ids": [job.pk, second.pk], "machine_id": objects["machine"].pk}
            else:
                from apps.machines.service_workflow_batch import start_batch
                batch, _started = start_batch([job, second], actor, machine_id=objects["machine"].pk)
                objects["machine_batch"] = batch
        if operation.name in {"admin-machine-service-request-start", "admin-machine-job-assign"}:
            body["machine_id"] = objects["machine"].pk
    if operation.target == "session":
        from apps.machines.models import MachineSession
        objects["session"] = MachineSession.objects.create(makerspace=space, machine=objects["machine"],
            machine_type=objects["machine_type"], member=member, source="staff", started_at=now - timedelta(minutes=20),
            **({"ended_at": now, "flagged": True, "stop_reason": "max_length", "duration_minutes": 20}
               if operation.seed == "session_closed" else {}))
    from tests.modules.test_switch_matrix_objects_rest_additional_support import additional
    client, body = additional(operation, space, client, objects, actor, member, body, native)
    kwargs = {"pk": objects[operation.target].pk} if operation.pk_param else {}
    for key, target in operation.params:
        name, _, attribute = target.partition(".")
        row = space if name == "tenant" else objects[name]
        kwargs[key] = getattr(row, attribute or "pk")
    if "type_id" in kwargs:
        kwargs.pop("pk")
    return space, client, objects, reverse(operation.name, kwargs=kwargs), body

# Only the outbox bookkeeping pair is ignored; any other notification.* row still fails the delta.
OUTBOX_ACTIONS = frozenset({"notification.intent_created", "notification.email_accepted"})


def successful(client, operation, url, body, objects, *, silenced=False):
    before = set(AuditLog.objects.values_list("pk", flat=True))
    if operation.target == "reimbursement":
        from tests.event_reimbursements.effects_cx11b_g5 import assertions
        check, expected, prefix = assertions(operation, objects, body, silenced=silenced)
    response = send(client, operation, url, body)
    assert response_pair(response) == (operation.status, operation.code), getattr(response, "data", None)
    if operation.target == "reimbursement":
        check(response)
    else:
        prefix = None
        if operation.target in {"job", "machine_batch", "session", "machine_type", "material", "supervised", "use"}:
            from tests.modules.test_switch_matrix_objects_rest_machine_results import machine_result as result
        elif operation.target in {"schedule", "machine", "vendor", "tobuy", "machine_tobuy", "incident", "incident_action"}:
            from tests.modules.test_switch_matrix_objects_rest_folded_results import folded_result as result
        else:
            from tests.modules.test_switch_matrix_objects_rest_booking_results import booking_result as result
        expected = result(operation, body, objects, response)
    rows = command_audits().exclude(pk__in=before).order_by("pk")
    if prefix:
        rows = rows.filter(action__startswith=prefix)
    actions = list(rows.values_list("action", flat=True))
    if not any(str(action).startswith("notification.") for action in expected):
        # Notification outbox/email rows are an additive side effect of every command (notifications
        # module), not part of the intended operation delta.
        actions = [action for action in actions if action not in OUTBOX_ACTIONS]
    assert actions == list(expected), "Complete intended operation audit delta"
    return response


def prove(case, prepared, operation=None):
    index, key, native = case
    operation = operation or OPERATIONS[index]
    space, client, objects, url, body = prepared
    outsider_space = live_space("cx11b-foreign", MODULE_KEYS)
    from tests.modules.test_switch_matrix_objects_rest_additional_support import PASSWORD, reauthenticate
    outsider = make_staff(outsider_space, username="cx11b-foreign-manager", access_status="active", password=PASSWORD)
    foreign = client_for(outsider, outsider_space, native)
    if operation.target == "reimbursement" and operation.name.startswith("admin-") and not native:
        # Decision 506 is the real event-staff authentication refusal. A forced
        # browser user would skip that gate and measure a different lookup path.
        from apps.accounts.tokens import SpaceWorksRefreshToken
        from rest_framework.test import APIClient
        foreign = APIClient()
        access = str(SpaceWorksRefreshToken.for_user(outsider).access_token)
        foreign.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    if operation.seed == "staff_grant" and native:
        reauthenticate(foreign, outsider)
    # Browser callers are admitted without an Origin pin. Native staff grants
    # keep their actual fixed-tenant authentication refusal (494/524).
    if separate_on_case():
        successful(client, operation, url, body, objects)
        return
    before, rows, audits = retained(objects), domain_rows(), command_audits().count()
    if not connection.get_autocommit():
        with rolled_back():
            successful(client, operation, url, body, objects)
    from tests.modules.test_switch_matrix_objects_rest_reimbursement_support import probe_foreign
    probe_foreign(operation, foreign, url, body, native)
    original = switch(space, key)
    off_code = dict(operation.off_codes).get(key, operation.feature_code if "." in key else operation.module_code)
    probe_foreign(operation, foreign, url, body, native, disabled=key)
    if operation.name == "admin-event-reimbursement-claim-extend" and key == "event_reimbursements":
        # Retained finance can extend an existing claim when intake is off.
        # The separate Events-off case still requires a refusal with no writes.
        assert retained(objects) == before and domain_rows() == rows
        extended = successful(client, operation, url, body, objects, silenced=True)  # no notice while the area is off
        written = domain_rows()
        switch(space, key, original=original)
        assert domain_rows() == written
        probe_foreign(operation, foreign, url, body, native)
        with no_domain_writes():
            replay = send(client, operation, url, body)
        assert response_pair(replay) == (operation.status, operation.code)
        assert replay.data == extended.data
        assert domain_rows() == written
        return
    with no_domain_writes():
        response = send(client, operation, url, body)
    assert response_pair(response) == (404, off_code), (case, getattr(response, "data", None))
    if off_code == "feature_disabled":
        assert response.data["feature"] == (key if "." in key else operation.feature)
    if off_code == "module_disabled":
        assert response.data["module"] == key
    assert retained(objects) == before
    assert domain_rows() == rows
    assert command_audits().count() == audits
    switch(space, key, original=original)
    assert retained(objects) == before
    response = successful(client, operation, url, body, objects)
    assert response_pair(response) == (operation.status, operation.code), (case, getattr(response, "data", None))
    # Keep the actual on-state command and ALL its child rows. A second off/on
    # cycle proves data created through the API survives, including terminal states.
    written = domain_rows()
    switch(space, key)
    if operation.method != "DELETE":
        with no_domain_writes():
            response = send(client, operation, url, body)
        assert response_pair(response) == (404, off_code)
    assert domain_rows() == written
    switch(space, key, original=original)
    assert domain_rows() == written


def run(case, make_world, monkeypatch):
    operation = OPERATIONS[case[0]]
    if operation.name == "admin-booking-broadcast-queue":
        from django.conf import settings
        monkeypatch.setattr(settings, "CLOUD_TASK_PROFILE", "brokerless")
    if operation.seed == "tobuy" and case[1] in {"machines", "machines.tobuy"}:
        from dataclasses import replace
        operation = replace(operation, seed="machine_tobuy", target="machine_tobuy")
    if operation.target == "reimbursement":
        from tests.modules.test_switch_matrix_objects_rest_reimbursement_support import reimbursement_world
        prepared = reimbursement_world(operation, case[2], make_world, monkeypatch)
    else:
        prepared = world(operation, case[2])
    prove(case, prepared, operation)
