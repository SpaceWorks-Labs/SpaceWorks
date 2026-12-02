"""D07 inventory lane B: shard exports and the lane's own pin recorder.

Lane B owns events (member-other + public + check-in stations), event_reimbursements, devices, notifications,
id_programmes, maintenance, procurement and audit. Importing this module never touches the database.

Exports (see inv_lanes_D07):
    BUILDERS, FACTS             shared-probe state builders (none needed yet: the staff world already admits those controls)
    SLOT_PAIRS                  (operation key, selector) of every slot a lane-B member/committed-world probe executed and
                                pinned; the integrator unions it into GENERATED_PATH_CASES (obligation 1)
    SLOT_ORACLE_OVERRIDES       {(operation key, selector): ((foreign answer), (missing answer), "file:line")}: the reviewed
                                per-route answer pair of a member route (decision 1081(2)); the probe asserts EXACTLY the pair

Pins of the lane's own probe (`test_inv_lane_b_01_D07.py`) live under the key `lane_b_slots` of inv_pins_lane_b_D07.json and are
written ONLY by this module's recorder:  python -m tests.census.inv_lane_b_01_D07 <-vv log>...
"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).parent
PINS_FILE = HERE / "inv_pins_lane_b_D07.json"
SEP = "@@"
APPS = frozenset({"events", "event_reimbursements", "devices", "notifications", "id_programmes", "maintenance",
                  "procurement", "audit"})

def _name(operation):
    return operation.bare_name.split(":")[-1]


def inbox_facts(operation, world):
    """`inbox-snooze` takes a time inside the next 30 days."""
    if _name(operation) != "inbox-snooze":
        return {}
    from datetime import timedelta
    from django.utils import timezone
    return {"until": timezone.now() + timedelta(days=2)}


def order_facts(operation, world):
    """An order or quote names a real FREE ticket type of the home event (no payment row, no rail): `tickets` is required."""
    if _name(operation) not in {"member-event-orders", "member-event-order-quote"}:
        return {}
    from decimal import Decimal
    from apps.events.models import Event, EventTicketType
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_models import local_row
    event = local_row(Event, world)
    with boundary_tenant_write(world.space.pk):
        ticket = EventTicketType.objects.filter(event=event, name="D07 lane B ticket").first() or EventTicketType.objects.create(
            makerspace=world.space, event=event, name="D07 lane B ticket", amount=Decimal("0"), pricing_mode="fixed")
    return {"tickets": [{"ticket_type_id": ticket.pk, "quantity": 1}]}


def reimbursement_facts(operation, world):
    """Body facts D02's family maps (VALUES) derive from the state they built (versions, fingerprints, claim lines)."""
    cls = getattr(operation, "cls", None)
    if cls is None or not cls.__module__.startswith(("apps.event_reimbursements.", "apps.payments.event_payouts.")):
        return {}
    if operation.bare_name == "admin-event-reimbursement-claim-review":
        return {}  # a dispatcher serializer with no static fields: D02's facts would be "unknown input fields"
    from tests.census.adapters.d02_family_hooks import values_override
    try:
        return values_override(operation, None, world, {})
    except KeyError:  # the state a family needs is not built in this world (the shared staff probe): no facts
        return {}


from tests.census.inv_lane_b_02_D07 import PRESEED as _PRESEED
from tests.census.inv_lane_b_04_D07 import PRESEED as _PRESEED4
from tests.census.inv_lane_b_05_D07 import PRESEED as _PRESEED5
PRESEED = [*_PRESEED, *_PRESEED4, *_PRESEED5]
from tests.census.inv_lane_b_03_D07 import firebase_facts, issue_report_facts, push_facts  # noqa: E402,F401  (member-world hooks live in the second shard)

# Obligation 3 (scalar request-id reads) and obligation 4 (serializer relations) proved by this lane's probes.
SOURCE_INPUT_HTTP_CASES = {
    ("apps/devices/views_adapter_admin_more.py", 101, "user_id"):
        "tests/census/test_inv_lane_b_03_D07.py::test_adapter_credential_list_user_filter_reads_nothing_of_another_tenant",
}
RUNTIME_RELATIONS = {("apps.procurement.serializers.ToBuyItemSerializer", "machine_type")}

BUILDERS = []  # the fourth shard (inv_lane_b_04_D07) exports its own BUILDERS and FACTS; the loader merges every shard
FACTS = [inbox_facts, order_facts, reimbursement_facts, issue_report_facts, firebase_facts, push_facts]


# Decision 1081 (2): a PUBLIC (servable) space's existence is not secret, so a foreign public space may answer differently from a
# missing id. Reviewed per route: (route name, verb, selector) -> (foreign answer, missing answer, "source file:line" of each side).
# The probe asserts EXACTLY the pair, then proves that an ARCHIVED foreign space answers exactly like a missing id
# (identical status, code and body), which is the hidden-space half of the decision.
_NF = (404, "not_found")
_ORDER = "apps/events/views_ticketing_orders.py:49 (order lookup: No EventOrder matches) vs :48 (No Makerspace matches)"
_REG = "apps/events/participant_access.py:14 (missing space: No Makerspace) vs the registration lookup "
_CERT = "apps/events/certificates/owner_queries.py:25 (registration lookup: No EventRegistration) vs :20 (missing space)"
_EVENT = "apps/events/views_ticketing_orders.py:44 (event lookup in that space) vs :38 (missing space)"
_PUBLIC = "apps/makerspaces/lookup.py:21 (missing slug: Not found.) vs the view's event lookup "
REVIEWED_PAIRS = {
    ("member-event-history", "GET", "makerspace_id"): (
        (403, "permission_denied"), _NF, "apps/events/views_event_history.py:55 (not a member: 403) vs :52 (missing space: 404)"),
    ("member-incidents", "GET", "makerspace_id"): (
        (200, None), _NF, "apps/maintenance/incidents/views.py:199 (the caller's own reports in that space) vs :193 (missing space)"),
    ("member-incidents", "POST", "makerspace_id"): (
        (403, "permission_denied"), _NF, "apps/maintenance/incidents/services.py:97 (not a member) vs views.py:193 (missing space)"),
    ("member-orders", "GET", "makerspace_id"): (
        (200, None), _NF, "apps/events/views_ticketing_orders.py:106 (buyer-scoped list in that space) vs :38 (missing space)"),
    ("member-order-detail", "GET", "makerspace_id"): (_NF, _NF, _ORDER),
    ("member-order-attendees", "POST", "makerspace_id"): (_NF, _NF, _ORDER),
    ("member-order-cancel", "POST", "makerspace_id"): (_NF, _NF, _ORDER),
    ("member-event-ticket", "GET", "makerspace_id"): (_NF, _NF, _REG + "apps/events/views_ticket.py:32"),
    ("member-event-ticket-png", "GET", "makerspace_id"): (_NF, _NF, _REG + "apps/events/views_ticket.py:32"),
    ("member-event-registration-calendar", "GET", "makerspace_id"): (_NF, _NF, _REG + "apps/events/views_ticket.py:32 (via _owned_registration)"),
    ("member-event-registration-cancel", "POST", "makerspace_id"): (_NF, _NF, _REG + "apps/events/views_registration_cancel.py:65"),
    ("public-space-notices", "GET", "makerspace_slug"): (
        (200, None), _NF, "apps/notifications/views_notices.py:158 (the foreign public space's own notices) vs apps/makerspaces/lookup.py:21"),
    ("events-programme-member-certificates", "GET", "makerspace_id"): (
        (200, None), _NF, "apps/events/certificates/output_views.py:46 (the caller's own certificates there) vs owner_queries.py:20"),
    ("events-programme-member-certificate-holder-name", "POST", "makerspace_id"): (_NF, _NF, _CERT),
    ("events-programme-member-certificate-share-image", "GET", "makerspace_id"): (_NF, _NF, _CERT),
    ("member-event-checkin-qr", "GET", "makerspace_id"): (_NF, _NF, _REG + "apps/events/participant_access.py:22"),
    ("member-event-equipment", "GET", "makerspace_id"): (
        _NF, _NF, "apps/events/views_equipment_desk.py:134 (missing space: No Makerspace) vs :137 (registration not in that space)"),
    ("member-event-orders", "POST", "makerspace_id"): (_NF, _NF, _EVENT),
    ("member-event-order-quote", "POST", "makerspace_id"): (_NF, _NF, _EVENT),
    ("events-programme-member-my-prizes", "GET", "makerspace_id"): (
        (200, None), (200, None), "apps/events/judging/views_prize.py:144-147 (a prize list filtered by space id, no space lookup)"),
    # member-personal-calendar-feed GET/DELETE had a reviewed (200 | 204, 404 feature_disabled) pair; decision 1113 (FIX-EVENTS-3) made the
    # feed a personal-surface route: a space where the caller has no standing answers the route's identical 404 for foreign and missing
    # alike, so the pair is no longer needed and the generic identical-refusal check applies.
    ("member-event-feedback", "GET", "makerspace_id"): (
        _NF, _NF, "apps/events/views_feedback_member.py:40-52 (_owned_registration: the registration lookup / participant_space) vs apps/events/participant_access.py:14 (missing space: No Makerspace)"),
    ("member-event-feedback", "POST", "makerspace_id"): (
        _NF, _NF, "apps/events/views_feedback_member.py:40-52 (_owned_registration: the registration lookup / participant_space) vs apps/events/participant_access.py:14 (missing space: No Makerspace)"),
    ("member-series-passes", "GET", "makerspace_id"): (
        _NF, _NF, "apps/events/views_ticketing_claims.py:159-161 (series lookup in that space: No EventSeries) vs views_ticketing_orders.py:48 (missing space: No Makerspace)"),
    ("member-series-passes", "POST", "makerspace_id"): (
        _NF, _NF, "apps/events/views_ticketing_claims.py:159-161 (series lookup in that space: No EventSeries) vs views_ticketing_orders.py:48 (missing space: No Makerspace)"),
    # FINDING (CEN-BF): the revoke does not apply the personal-surface rule of decision 1113 that the GET and POST apply, so a space where the
    # caller has no standing answers 204 (and writes nothing) while a missing id answers 404 feature_disabled: apps/events/views_calendar_feeds_r2.py:91-95.
    ("member-personal-calendar-feed", "DELETE", "makerspace_id"): (
        (204, None), (404, "feature_disabled"), "apps/events/views_calendar_feeds_r2.py:91-95 (revoke: no personal-surface check) vs :56-63"),
    ("public-event-website", "GET", "makerspace_slug"): (_NF, _NF, _PUBLIC + "apps/events/website_visibility.py:43-54 (event lookup in that space)"),
    ("public-event-website-image", "GET", "makerspace_slug"): (_NF, _NF, _PUBLIC + "apps/events/website_visibility.py:43-54 (event lookup in that space)"),
    ("public-event-website-schedule", "GET", "makerspace_slug"): (_NF, _NF, _PUBLIC + "apps/events/website_visibility.py:43-54 (event lookup in that space)"),
    ("public-event-website-section", "GET", "makerspace_slug"): (_NF, _NF, _PUBLIC + "apps/events/website_visibility.py:43-54 (event lookup in that space)"),
    ("public-event-website-session", "GET", "makerspace_slug"): (_NF, _NF, _PUBLIC + "apps/events/website_visibility.py:43-54 (event lookup in that space)"),
    ("public-event-website-speaker", "GET", "makerspace_slug"): (_NF, _NF, _PUBLIC + "apps/events/website_visibility.py:43-54 (event lookup in that space)"),
    ("public-event-feedback", "GET", "makerspace_slug"): (_NF, _NF, _PUBLIC + "apps/events/website_visibility.py:43-54 (event lookup in that space)"),
    ("member-order-chase", "POST", "makerspace_id"): (_NF, _NF, _ORDER),
    ("member-order-seat-claim", "POST", "makerspace_id"): (_NF, _NF, _ORDER),
    ("member-event-certificate-download", "GET", "makerspace_id"): (
        _NF, _NF, "apps/events/certificates/owner_queries.py:29 (participant_space: the registration lookup in that space) vs apps/events/participant_access.py:14 (missing space: No Makerspace)"),
    ("events-programme-member-certificate-png", "GET", "makerspace_id"): (_NF, _NF, _CERT),
    ("events-programme-member-certificate-approvals", "GET", "makerspace_id"): (
        (200, None), _NF, "apps/events/certificates/signatory_views.py:125-126 (the caller's own approvals in that space) vs owner_queries.py:20 (missing space)"),
    ("public-space-notice-image", "GET", "makerspace_slug"): (
        _NF, _NF, "apps/notifications/views_notices.py:222 (notice lookup in that public space: No SpaceNotice) vs apps/makerspaces/lookup.py:21"),
    ("public-event-share-image", "GET", "makerspace_slug"): (_NF, _NF, _PUBLIC + "apps/events/website_visibility.py:52-53 (event lookup in that space)"),
    ("member-machine-use-events", "GET", "makerspace_id"): (
        _NF, _NF, "apps/events/views_machine_use.py:64 (not a member of that servable space: bare NotFound) vs :62 (missing space: No Makerspace)"),
    ("events-programme-member-certificate-approval-preview", "GET", "makerspace_id"): (
        _NF, _NF, "apps/events/certificates/signatory_views.py:144 (signatory lookup in that space: No EventCertificateSignatory) vs owner_queries.py:20 (missing space)"),
    ("events-programme-member-certificate-approve", "POST", "makerspace_id"): (
        _NF, _NF, "apps/events/certificates/signatory_views.py:169 (signatory lookup in that space: No EventCertificateSignatory) vs owner_queries.py:20 (missing space)"),
    ("public-event-ticket-shop", "POST", "makerspace_slug"): (_NF, _NF, _PUBLIC + "apps/events/views_ticketing_shop.py:136"),
    ("public-event-detail", "GET", "makerspace_slug"): (_NF, _NF, _PUBLIC + "apps/events/views_public_detail.py:27"),
    ("public-event-calendar", "GET", "makerspace_slug"): (_NF, _NF, _PUBLIC + "apps/events/views_calendar.py:100"),
    ("public-event-ticket-shop", "GET", "makerspace_slug"): (_NF, _NF, _PUBLIC + "apps/events/views_ticketing_shop.py:136"),
    ("public-event-organization-eligibility", "GET", "makerspace_slug"): (
        _NF, _NF, _PUBLIC + "apps/events/views_organization_audience.py:36"),
    ("public-event-list", "GET", "makerspace_slug"): (
        (200, None), _NF, "apps/events/views_public.py:65 (the foreign public space's own listed events) vs lookup.py:21"),
    ("public-listed-events-calendar", "GET", "makerspace_slug"): (
        (200, None), _NF, "apps/events/views_calendar_feeds_r2.py:170 (the foreign public space's own feed) vs lookup.py:21"),
}


BROWSER_ONLY = frozenset({"browser-firebase-challenge", "browser-firebase-config", "browser-firebase-confirm", "browser-firebase-may-resume"})


def browser_only(op):
    """Browser push is browser-only by design: a native device session is refused 403 "Browser push is not available to native device
    sessions" (apps/notifications/browser_firebase_permissions.py:23) before any slot is read."""
    return _name(op) in BROWSER_ONLY


# Routes proved by a lane probe of their own (their world is a committed adapter world the member probe cannot build): not this probe's.
DEDICATED = frozenset({"member-adapter-watch-end", "member-adapter-watch-frame", "member-adapter-watch-signal",
                       "member-adapter-watch-start", "member-adapter-watch-talk", "member-adapter-artifact-url"})


def dedicated(op):
    return _name(op) in DEDICATED


def keeps_cache(op):
    """The Firebase confirm body names a challenge held in the real (cache) store: the probe must not let `send` clear it."""
    return _name(op) == "browser-firebase-confirm"


def override_for(op, selector):
    return REVIEWED_PAIRS.get((op.name, op.method, selector))


def __getattr__(name):
    """SLOT_ORACLE_OVERRIDES keyed by (operation key, selector); built on first access (needs the resolver, not at import)."""
    if name == "SLOT_ORACLE_OVERRIDES":
        from tests.census.inventory_census_D07 import operations
        return {(op.key, selector): REVIEWED_PAIRS[(op.name, op.method, selector)]
                for op in operations() for (rname, method, selector) in REVIEWED_PAIRS
                if (op.name, op.method) == (rname, method)}
    raise AttributeError(name)


# FIX-EVENTS-3 fixed the former strict-xfail defects (certificate owner routes now conceal an archived space like a missing one; the personal calendar feed POST now requires the personal surface; the own-certificate download admits its private read), so these stay empty and every case runs as a plain test (evidence: handover/testlogs/lanes/fev3-15.log).
HIDDEN_SPACE_DEFECTS = {}
# FIX-W6-A (decisions 733, 1169): the crew link now answers a missing event and a foreign one with the same typed 404, so the three
# crew strict xfails are gone and every case runs as a plain test (evidence: handover/testlogs/lanes/fw6a-*.log).
OTHER_DEFECTS = {}
# Native only (browser is fixed): the crew routes resolve the event by id alone, so the native origin scope has no target for them.
# A row-space lookup would answer a missing id 403 and a foreign one 404 (the oracle decision 1112 removed), and a space-neutral
# entry leaves the native POST holding source-gate locks without a target; both need a design call, so this stays a strict xfail.
_CREW_NATIVE = "apps/makerspaces/origin_scope_routes.py: no native origin-scope target for the crew-signup routes (FIX-W6-A open item)"
NATIVE_OTHER_DEFECTS = {
    "events-programme-member-crew-signup@@GET@@/api/v1/member/events/<int:pk>/crew-signup/@@pk": _CREW_NATIVE,
    "events-programme-member-crew-withdraw@@POST@@/api/v1/member/events/<int:pk>/crew-signup/withdraw/@@pk": _CREW_NATIVE,
    "events-programme-member-crew-signup@@POST@@/api/v1/member/events/<int:pk>/crew-signup/@@pk": _CREW_NATIVE,
}


KEYS = {"01": "lane_b_slots", "02": "lane_b_slots", "04": "lane_b_unknown", "05": "lane_b_signed", "06": "lane_b_device", "07": "lane_b_watch"}
SINGLE_TRANSPORT = frozenset({"05", "06"})  # one signed caller (API client / device), so one outcome per case


def pinned_ids(key="lane_b_slots"):
    if not PINS_FILE.exists():
        return frozenset()
    return frozenset(json.loads(PINS_FILE.read_text(encoding="utf-8")).get(key, ()))


def _pairs():
    return {(tuple(parts[:3]), parts[3]) for key in set(KEYS.values()) for parts in (entry.split(SEP) for entry in pinned_ids(key))}


SLOT_PAIRS = _pairs()

LINE = re.compile(r"^tests/census/test_inv_lane_b_(0[1-7])_D07\.py::\w+\[(?:(?:browser|native)-)?(.*)\] (PASSED|FAILED|ERROR|XFAIL|XPASS|SKIPPED)")


def record(logs):
    seen = {}
    for log in logs:
        for raw in Path(log).read_text(encoding="utf-8", errors="replace").splitlines():
            match = LINE.match(raw)
            if match and match[1] in KEYS:
                seen.setdefault((KEYS[match[1]], match[2], 1 if match[1] in SINGLE_TRANSPORT else 2), []).append(match[3])
    data = json.loads(PINS_FILE.read_text(encoding="utf-8")) if PINS_FILE.exists() else {}
    for key in set(KEYS.values()):
        current = set(data.get(key, ()))
        for (seen_key, ident, needed), outcomes in seen.items():
            if seen_key != key:
                continue
            if len(outcomes) >= needed and "PASSED" in outcomes and all(outcome in ("PASSED", "XFAIL") for outcome in outcomes):
                current.add(ident)
            else:
                current.discard(ident)
        # the generator recorder owns every other key of this file: keep them
        data[key] = sorted(current)
    PINS_FILE.write_text(json.dumps(data, indent=0, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print({key: len(data[key]) for key in set(KEYS.values())})


if __name__ == "__main__":
    record(sys.argv[1:])
