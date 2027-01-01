"""D07 inventory lane F: events member-programme (`/api/v1/member/makerspaces/<id>/events/<pk>/...`), shard exports.

Importing this module never touches the database; every hook returns at once for an operation outside the lane's route set,
so loading the shard cannot change another lane's probes.

Exports (see inv_lanes_D07):
    MINE        the app this lane claims for per-lane qualification (`--inv-qualify=f`, decision 1105; the flag files are inert)
    FACTS       `d02_body_facts`: the body facts D02's per-family maps derive from the state THEIR seeds built (the version of the
                aggregate the route compares, team/application/prize ids, intervals), computed exactly as D02's own `prepare` does.
                The D07 sampler cannot derive them, which is why a valid home command answered stale_version / 403 / 404.
    BUILDERS    none: the shared `child_bindings` already prefers D02's named world rows over a sampled one.
    SLOT_PAIRS  (operation key, selector) of every slot a lane probe (_02, _03) executed and pinned; the integrator unions it into
                GENERATED_PATH_CASES. SOURCE_INPUT_HTTP_CASES likewise credits only PINNED scalar reads (_04).
    Pins of the lane's own probes live under `lane_f_slots` / `lane_f_scalar` of inv_pins_lane_f_D07.json and are written ONLY by
    this module's recorder:   python -m tests.census.inv_lane_f_01_D07 <-vv log>...

Own probe files: test_inv_lane_f_02 (committed, encryption-on world: resume routes), _03 (unknown value refused, slots whose
model the code does not name: decision 1081(3)), _04 (the events scalar request-id reads).
"""
MINE = {"events"}
MEMBER = "/api/v1/member/makerspaces/<int:makerspace_id>/events/<int:pk>/"
# PII-vault routes: probed in the committed, encryption-on world (_02). The prize claim seals the payee's details the same way (the rolled-back
# world answers 503 pii_unavailable for the home control), so its two routes (claim, claim/remove) join them.
RESUME = ("participant-resumes", "resume-consents", "from-saved", "prize-awards/<int:award_id>/claim/")


def mine(operation):
    return operation.path.startswith(MEMBER) and getattr(operation.callback, "cls", None) is not None


def shim(operation):
    """The D02 operation shape (`view_key` is the owning view's dotted path)."""
    from tests.census.adapters.d02_preparation import FactoryOperation
    cls = operation.callback.cls
    return FactoryOperation(operation.path, operation.method, cls.__module__ + "." + cls.__qualname__, operation.callback,
                            operation.name)


def d02_body_facts(operation, world):
    """D02's body composition for the route, over the state the D07 programme/family seed already built in `world`."""
    if not mine(operation) or operation.method == "GET":
        return {}
    from django.urls import resolve
    from tests.census.adapters.d02_dispatch import bindings_for
    from tests.census.adapters.d02_preparation import input_contract, version_input
    from tests.census.adapters.d09_factory import mounted_path
    from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
    from tests.census.input_inventory_census_D09 import instantiate
    adapted = shim(operation)
    try:
        bindings = bindings_for(adapted, world)
        match = resolve(mounted_path(adapted, world, bindings=bindings))
        _kind, schema, inspector = input_contract(adapted, world.actor, match.kwargs)
        if schema is None:
            return {}
        serializer = instantiate(schema, context={"view": inspector.view, "request": inspector.view.request})
        from tests.census.adapters.d02_creation import creation_values
        from tests.census.adapters.d02_domain_inputs import values_for
        values = dict(creation_values(adapted, serializer, world, bindings))
        if "expected_version" in getattr(serializer, "fields", {}):
            values.update(version_input(adapted, world, bindings, serializer))
        values.update(values_for(adapted, serializer, world, bindings))
        return values
    except UnsupportedAdapter:  # a selector D02 cannot prove either: the shared sampler keeps its named gap
        return {}


def peer_and_date_facts(operation, world):
    """Facts the scratch world of `prepare_family` drops: it keeps only ORM rows, so D02's `peer_user_id` (a bare id) is lost and a
    handover / remove-member body named nobody (`invalid_leader`, `No HackathonTeamMember`); a date-review body must quote the
    event's CURRENT date revision (`event_date_changed` 409 otherwise, answer_derivations/dates.py:require_review)."""
    if not mine(operation) or operation.method != "POST":
        return {}
    name = operation.bare_name
    objects = world.objects
    if name in {"events-programme-member-team-handover", "events-programme-member-team-remove-member"}:
        request = objects.get("join_request")
        if request is None:
            return {}
        return {"new_leader_id": request.member_id} if name.endswith("handover") else {"member_id": request.member_id}
    if name == "events-programme-member-role-application-date-review":
        from apps.events.answer_derivations.dates import event_date
        event = objects["event"]
        return {"event_date_revision": event.event_date_revision, "reviewed_as_of_date": event_date(event).isoformat()}
    return {}


def registered_actor(operation, world):
    """`profile_photos.policy.require_owner_event` answers 404 to anyone without a live registration (or a programme subject) in the
    event. These routes are not in a D02 programme family, so nothing registered the world actor: do it with the production helper."""
    if operation.bare_name not in {"events-programme-member-profile-photo-options", "events-programme-member-presentation-detail"}:
        return {}
    from apps.events.models import Event
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_models import local_row
    from tests.events.checkin_helpers import register
    event = local_row(Event, world)
    with boundary_tenant_write(world.space.pk):
        if not event.registrations.filter(member=world.actor).exists():
            register(event, world.actor)
    return {}


def entry_fee_state(operation, world):
    """`entry_fees.request_entry_fee` answers 404 unless the event charges an entry fee: the entry-fee, charge-tracking and hackathon
    switches on, and the programme options row (the way tests/events/test_submission_money_saved_cx11a_a4.py sets it up)."""
    if operation.bare_name != "events-programme-member-teams-entry-fee":
        return {}
    from apps.events.judging.models_options import HackathonProgrammeOptions
    from apps.events.models import Event
    from apps.makerspaces.models import Makerspace
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_models import local_row
    space = world.space
    features = sorted({*space.enabled_features, "events.hackathons", "events.entry_fees", "charges.enabled", "charges.events"})
    Makerspace.objects.filter(pk=space.pk).update(enabled_features=features)
    space.enabled_features = features
    event = local_row(Event, world)
    with boundary_tenant_write(space.pk):
        HackathonProgrammeOptions.objects.update_or_create(event=event, defaults={"entry_fee": "12.50"})
    return {}


BUILDERS = [registered_actor, entry_fee_state]
FACTS = [d02_body_facts, peer_and_date_facts]


# ---- the events scalar request-id reads (obligation 3), probed by test_inv_lane_f_04_D07 -----------------------------------------
# case id -> (module suffix, view class, query key, model label of the object the key names)
SCALARS = {
    "views_l21b.py:31:snapshot_ids": ("judging.views_l21b", "FinalistPreview", "snapshot_ids", "events.SubmissionSnapshot"),
    "views_accessible_events.py:30:makerspace_id": ("views_accessible_events", "AccessibleEventListView", "makerspace_id",
                                                    "makerspaces.Makerspace"),
    "views_badge_prints.py:49:registration_id": ("views_badge_prints", "EventBadgeDeskView", "registration_id", "events.EventRegistration"),
    "views_checkin_lists.py:75:registration_id": ("views_checkin_lists", "CheckInListLookupView", "registration_id",
                                                  "events.EventRegistration"),
    "views_equipment_window.py:70:product_ids": ("views_equipment_window", "EventEquipmentAvailabilityView", "product_ids",
                                                 "inventory.InventoryProduct"),
    "views_loan_context.py:26:intended_event_id": ("views_loan_context", "EventLoanContextView", "intended_event_id", "events.Event"),
}
# (file, line, key) of obligation 3 -> case id above. views_badge_prints.py:51 is the same read as :49 (the registration lookup).
SOURCE_ITEMS = {
    ("apps/events/judging/views_l21b.py", 31, "snapshot_ids"): "views_l21b.py:31:snapshot_ids",
    ("apps/events/views_accessible_events.py", 30, "makerspace_id"): "views_accessible_events.py:30:makerspace_id",
    ("apps/events/views_badge_prints.py", 72, "registration_id"): "views_badge_prints.py:49:registration_id",
    ("apps/events/views_badge_prints.py", 74, "registration_id"): "views_badge_prints.py:49:registration_id",
    ("apps/events/views_badge_prints.py", 76, "registration_id"): "views_badge_prints.py:49:registration_id",
    ("apps/events/views_checkin_lists.py", 74, "registration_id"): "views_checkin_lists.py:75:registration_id",
    ("apps/events/views_equipment_window.py", 70, "product_ids"): "views_equipment_window.py:70:product_ids",
    ("apps/events/views_loan_context.py", 31, "intended_event_id"): "views_loan_context.py:26:intended_event_id",
    # decision 1098: a mapping UUID with no model is probed as "unknown value refused" (test_inv_lane_f_03_D07), not exempted
    ("apps/events/mentoring/views_completion.py", 40, "practice_run_id"): "views_completion.py:39:practice_run_id",
}
PINS_FILE = "inv_pins_lane_f_D07.json"
SCALAR_KEY, SLOT_KEY = "lane_f_scalar", "lane_f_slots"
KEYS = {"02": SLOT_KEY, "03": SLOT_KEY, "04": SCALAR_KEY, "05": SLOT_KEY}
PRACTICE_CASE = "views_completion.py:39:practice_run_id"


def pinned_ids(key):
    import json
    from pathlib import Path
    path = Path(__file__).with_name(PINS_FILE)
    return frozenset(json.loads(path.read_text(encoding="utf-8")).get(key, ())) if path.exists() else frozenset()


pinned_scalars = lambda: pinned_ids(SCALAR_KEY)  # noqa: E731


def _slot_pairs():
    return {(tuple(parts[:3]), parts[3]) for parts in (entry.split("@@") for entry in pinned_ids(SLOT_KEY))}


SLOT_PAIRS = _slot_pairs()


def __getattr__(name):
    """SOURCE_INPUT_HTTP_CASES: only reads whose probe case is PINNED (executed green on browser AND native) are credited."""
    if name == "SOURCE_INPUT_HTTP_CASES":
        keep = pinned_scalars()
        return {item: ("test_inv_lane_f_03_D07::" if case == PRACTICE_CASE else "test_inv_lane_f_04_D07::") + case for item, case in SOURCE_ITEMS.items() if case in keep}
    raise AttributeError(name)


def record(logs):
    """Pin every case whose both transports PASSED in the given -vv logs (a case seen and not all-passing is un-pinned)."""
    import json
    import re
    from pathlib import Path
    line = re.compile(r"^tests/census/(?:test_inv_lane_f_(0[2-5])_D07|(test_inv_slots_D07))\.py::\w+\[(?:(?:browser|native)-)?(.*)\] "
                      r"(PASSED|FAILED|ERROR|XFAIL|XPASS|SKIPPED)")
    seen = {}
    for log in logs:
        for raw in Path(log).read_text(encoding="utf-8", errors="replace").splitlines():
            match = line.match(raw)
            if match:
                seen.setdefault((SCALAR_KEY if match[3] == PRACTICE_CASE else ("slots" if match[2] else KEYS[match[1]]), match[3]), []).append(match[4])
    path = Path(__file__).with_name(PINS_FILE)
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    for key in {*KEYS.values(), "slots"}:
        current = set(data.get(key, ()))
        for (seen_key, ident), outcomes in seen.items():
            if seen_key == key:
                (current.add if len(outcomes) >= 2 and set(outcomes) == {"PASSED"} else current.discard)(ident)
        data[key] = sorted(current)
    path.write_text(json.dumps(data, indent=0, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print({key: len(data[key]) for key in {*KEYS.values(), "slots"}})


if __name__ == "__main__":
    import sys
    record(sys.argv[1:])
