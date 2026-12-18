"""A3 role applications, owner exports and live posting audience projections."""
from zoneinfo import ZoneInfo
import json

import pytest

from tests.events.checkin_helpers import make_member
from tests.events.route_helpers_cx11a_a3 import (
    audit, command, cycle, empty_projection, form_schema, member_foreign, model,
    prepare_admission, send, staff_world, switches,
)
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
OPERATIONS = ("create", "get", "patch", "submit", "withdraw", "date-review", "decline", "export",
              "list", "posting-list", "posting-detail", "public-postings")


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation,kind", [(op, kind) for op in OPERATIONS for kind in ("volunteer", "mentor")
                                          if op != "public-postings" or kind == "volunteer"])
def test_role_owner_effect_is_retained_and_each_switch_hides_only_its_surface(operation, kind, native):
    space, _, _, rows = staff_world(native)
    prepare_admission(rows)
    event, posting, role = rows["event"], rows["posting"], rows["volunteer"]
    if kind == "mentor":
        posting = model("EventRolePosting").objects.create(event=event, makerspace=space, role=kind,
            title="A3 public mentor posting", opens_at=rows["posting"].opens_at, closes_at=event.ends_at)
    posting.state, posting.form_schema = "open", form_schema("a3-" + kind)
    posting.save(update_fields=["state", "form_schema"])
    actor = make_member(space, username="a3-role-applicant")
    client = member_client(actor, native)
    if operation != "create":
        role = model("EventRoleAssignment").objects.create(event=event, makerspace=space, member=actor,
            posting=posting, role=kind)
    role.state = "proposed" if operation == "decline" else "draft"
    role.answers, role.form_schema_version = '{"version":2,"answers":[]}', 2
    role.save(update_fields=["state", "answers", "form_schema_version"])
    foreign, method, body = member_foreign(native), "get", {}
    kwargs = {"makerspace_id": space.pk, "pk": event.pk, "assignment_id": role.pk}
    route = "member-role-application-" + operation
    if operation in ("get", "patch"):
        route = "member-role-application-detail"
        method = operation
    elif operation in ("create", "submit", "withdraw", "date-review", "decline"):
        method = "post"
    if operation in ("create", "patch", "submit"):
        body = command(0 if operation == "create" else 1,
            form={"schema_version": 2, "form_id": "a3-" + kind, "revision": 1},
            answers={}, derivations={}, save_choices={}, saved_detail_versions={},
            event_date_revision=event.event_date_revision, coc={"revision": 1, "accepted": True}, skills=["pcb"])
    elif operation in ("withdraw", "date-review", "decline"):
        body = command(**({"event_date_revision": event.event_date_revision,
            "reviewed_as_of_date": event.starts_at.astimezone(ZoneInfo(event.timezone_name)).date().isoformat()}
            if operation == "date-review" else {"reason": "A3 declined proposal"} if operation == "decline" else {}))
    if operation == "create":
        kwargs.pop("assignment_id")
        kwargs["posting_id"] = posting.pk
    elif operation in ("list", "posting-list", "posting-detail", "public-postings"):
        kwargs.pop("assignment_id")
        if operation.startswith("posting"):
            route = "member-role-posting-" + operation.removeprefix("posting-")
        if operation == "posting-detail":
            kwargs["posting_id"] = posting.pk
        if operation == "public-postings":
            route, kwargs = "public-volunteer-postings", {"public_token": event.public_token}

    def inspect(response):
        if operation.endswith("list") or operation == "public-postings":
            expected = role.pk if operation == "list" else posting.pk
            assert (response.data["count"], [r["id"] for r in response.data["results"]]) == (1, [expected])
        elif operation == "posting-detail":
            assert (response.data["id"], response.data["title"], response.data["form"]["form_id"]) == (
                posting.pk, posting.title, "a3-" + kind)
            assert response.data["application"]["id"] == role.pk
        elif operation == "export":
            assert response.data["answers"] == []
            assert audit(rows, "event.role.owner_exported", role, actor).count() == 1
        else:
            saved = model("EventRoleAssignment").objects.get(pk=response.data["id"], member=actor, event=event)
            state = {"create": "draft", "get": "draft", "patch": "draft", "submit": "applied", "withdraw": "withdrawn",
                     "date-review": "draft", "decline": "declined"}[operation]
            assert (saved.state, response.data["state"], saved.posting_id) == (state, state, posting.pk)
            assert saved.version == (1 if operation in ("create", "get") else 3 if operation == "decline" else 2)
            if operation in ("create", "patch", "submit"):
                assert saved.skills == ["pcb"]
                assert json.loads(saved.answers) == {"version": 2, "form_id": "a3-" + kind,
                    "form_revision": 1, "answers": []}
            if operation != "get":
                action = {"create": "apply", "patch": "edit"}.get(operation, operation.replace("-", "_"))
                assert audit(rows, "event.programme.role." + action, saved, actor).count() == 1
                assert model("EventCommandReceipt").objects.filter(event=event, actor=actor,
                    operation_uuid=body["operation_id"]).count() == 1

    mixed_list = operation in ("list", "posting-list")
    feature = "events.volunteering" if kind == "volunteer" else "events.mentoring"
    gates = switches(feature)
    if mixed_list:
        gates = (gates[0], (feature, (200, None)))
    if operation == "public-postings":
        gates = (("events", (404, "feature_disabled")), ("events.volunteering", (404, "feature_disabled")))

    def off_projection(response):
        if response.status_code == 200:
            assert (response.data["count"], response.data["results"]) == (0, [])

    def outsider(response, enabled, refusal):
        # 486: public postings are open to any account; collections are owner-only.
        if operation in ("posting-list", "posting-detail", "public-postings", "create"):
            assert response_pair(response) == ((201 if operation == "create" else 200, None) if enabled else refusal)
            if enabled and operation == "create":
                saved = model("EventRoleAssignment").objects.get(pk=response.data["id"], event=event)
                assert saved.member_id != actor.pk
            elif enabled and operation != "posting-detail":
                assert [row["id"] for row in response.data["results"]] == [posting.pk]
            elif enabled:
                assert (response.data["id"], response.data["application"]) == (posting.pk, None)
        elif operation == "list":
            empty_projection(response, enabled, refusal)
        else:
            # Personal object ownership is concealed before the domain feature gate (520).
            assert response_pair(response) == (404, "not_found")
            # 520/539: missing and foreign assignments conceal every switch alike.
            for probe in (client, foreign):
                missing = send(probe, route, {**kwargs, "assignment_id": 2147483647}, body, method)
                assert response_pair(missing) == (404, "not_found")
                assert missing.content == response.content

    def restored(response):
        assert (response.data["answers"], response.data["sources"]) == ([], [])

    cycle(space, client, route, kwargs, body, inspect, gates=gates, method=method,
        status=201 if operation == "create" else 200, foreign=foreign, outsider=outsider,
        outsider_writes=operation == "create", inspect_off=off_projection,
        restored=restored if operation == "export" else None)
