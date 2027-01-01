"""A3 retained effects and exact switch contracts (481/494/506/517/520/524)."""
from uuid import uuid4

from django.apps import apps
from django.core.cache import cache
from django.urls import reverse

from tests.accounts.superadmin_parity_helpers import bearer
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import response_pair, rolled_back
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot, world

P = "events-programme-"


def model(name):
    return apps.get_model("events", name)


def command(version=1, **values):
    return {"operation_id": str(uuid4()), "expected_version": version, **values}


def send(client, route, kwargs, body=None, method="post"):
    cache.clear()
    body = body or {}
    headers = {"HTTP_IDEMPOTENCY_KEY": str(body["operation_id"])} if "operation_id" in body else {}
    return getattr(client, method)(reverse(P + route, kwargs=kwargs), body, format="json", **headers)


def staff_world(native):
    space, client, foreign, rows = world(native)
    if not native:
        foreign = bearer(foreign.handler._force_user)
    foreign._a3_browser = not native
    return space, client, foreign, rows


def audit(rows, action, target=None, actor=None):
    query = apps.get_model("audit", "AuditLog").objects.filter(makerspace=rows["space"],
        actor=actor or rows["role"].member, action=action)
    return query.filter(target_id=str(target.pk)) if target is not None else query


def switches(*features, concealed=False):
    return (("events", (404, "not_found" if concealed else "module_disabled")),
            *((key, (404, "feature_disabled")) for key in features))


def admission_switches(*, member=False):
    return (("events", (404, "not_found" if member else "module_disabled")),
            ("events.hackathons", (404, "not_found")),
            ("events.applications", (404, "not_found")))


def form_schema(form_id):
    return {"schema_version": 2, "form_id": form_id, "revision": 1, "questions": []}


def prepare_admission(rows):
    config = rows["config"]
    config.application_form = form_schema("application")
    config.save(update_fields=["application_form"])
    model("HackathonCocRevision").objects.get_or_create(event=rows["event"], revision=1,
        defaults={"body": "A3 code of conduct"})
    return model("HackathonApplication").objects.get(event=rows["event"], member=rows["membership"].user)


def cycle(space, client, route, kwargs, body, inspect, *, gates, method="post", status=200,
          foreign=None, foreign_pair=(403, "permission_denied"), outsider=None,
          missing=None, alternatives=(), repeat=True, restored=None, inspect_off=None,
          outsider_writes=False, restored_pair=None):
    """Keep the successful write; off rejects fresh commands AND stored receipts.

    Alternative admission switches are tested one at a time with the other off.
    Public/personal collections supply an exact observer for their own projection.
    Audited reads repeat in a savepoint, retaining the first export's real audit.
    """
    result = send(client, route, kwargs, body, method)
    assert response_pair(result) == (status, None), (route, getattr(result, "data", None))
    inspect(result)
    kept = domain_snapshot()

    def outsiders(enabled, refusal):
        if foreign is not None:
            with rolled_back() if outsider_writes and enabled else no_domain_writes():
                denied = send(foreign, route, kwargs, body, method)
                if outsider:
                    outsider(denied, enabled, refusal)
                else:
                    assert response_pair(denied) == foreign_pair, (route, getattr(denied, "data", None))
        if missing is not None:
            with no_domain_writes():
                absent = send(foreign or client, route, missing, body, method)
            assert response_pair(absent) == foreign_pair
            if foreign is not None and getattr(foreign, "_a3_browser", False) and foreign_pair == (403, "permission_denied") and not outsider:
                assert denied.content == absent.content  # 506: identical event-ID refusals.

    for key, refusal in gates:
        isolated = [disable(space, other) for other in alternatives if key in alternatives and other != key]
        if isolated:
            with rolled_back():
                available = send(client, route, kwargs, body, method)
                assert response_pair(available) == (status, None)
        outsiders(True, refusal)
        field, original = disable(space, key)
        attempts = [body]
        if body and "operation_id" in body:
            attempts.append({**body, "operation_id": str(uuid4())})
        for attempt in attempts:
            with no_domain_writes():
                off = send(client, route, kwargs, attempt, method)
            assert response_pair(off) == refusal, (route, key, getattr(off, "data", None))
            if inspect_off:
                inspect_off(off)
        outsiders(False, refusal)
        assert domain_snapshot() == kept
        restore(space, field, original)
        if repeat:
            with rolled_back():
                again = send(client, route, kwargs, body, method)
                assert response_pair(again) == (restored_pair or (status, None)), (route, getattr(again, "data", None))
                if restored:
                    restored(again)
                else:
                    assert again.data == result.data
        outsiders(True, refusal)
        assert domain_snapshot() == kept
        for other_field, other_original in reversed(isolated):
            restore(space, other_field, other_original)
    return result


def missing_event(kwargs):
    return {**kwargs, "pk": 2147483647}


def personal(rows, native):
    return member_client(rows["membership"].user, native)


def member_foreign(native):
    from apps.accounts.models import User
    name = "a3-outsider-" + uuid4().hex[:12]
    actor = User.objects.create_user(username=name,
        email=f"{name}@example.test", phone="1234567890", access_status="active")
    return member_client(actor, native)


def member_no_standing(space):
    # 486: member-audience utilities require membership; 494 does not rewrite
    # person-facing routes into staff standing checks. No local membership exists.
    def inspect(response, enabled, refusal):
        expected = (404, "not_found") if not enabled and "events" not in space.enabled_modules else (403, "membership_required")
        assert response_pair(response) == expected
    return inspect


def empty_projection(response, enabled, refusal):
    # Decision 486: an account utility returns only this person's own rows.
    assert response_pair(response) == ((200, None) if enabled else refusal)
    if enabled:
        assert (response.data["count"], response.data["results"]) == (0, [])
