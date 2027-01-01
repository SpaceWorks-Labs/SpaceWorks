"""Reviewed service-effect declarations for D09 mounts whose writes go through service functions.

A mount here has no ModelSerializer/ORM-create projection: its handler calls a service. The declaration
names the EXACT table set the valid body changes (audit is always implicit) and the audit actions it
emits. generated_service_census_D09 re-derives every claim from the live source on each collection
(the model class and each audit literal must appear in the owning call graph or the declared `sources`),
and generated_service_http_census_D09 re-derives the outcome from execution. A wrong or stale entry
turns the mount red; an unlisted mount stays a named gap.
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone


@dataclass(frozen=True)
class Effect:
    audit: tuple                      # audit actions the valid body emits, in order
    tables: tuple                     # model labels whose rows change; AuditLog is implicit
    rows: dict = field(default_factory=dict)    # label -> {model_field: body_key} checked on changed rows
    scope: dict = field(default_factory=dict)   # label -> {model_field: "actor" | "space"}
    values: dict = field(default_factory=dict)  # domain facts for the valid body (still validated)
    sources: tuple = ()               # extra dotted callables the owning graph does not reach
    status: int = 200
    outsider: object = (404, "not_found")       # member of ANOTHER space; tuple or {transport: tuple}
    anon: tuple = (401, "not_authenticated")
    audit_space: bool = True          # audit rows carry the space id
    idempotent: bool = False          # a repeated valid body may leave the row byte-identical (variants only; baseline stays exact)
    gates: tuple = ()                 # reviewed module/feature gates (non-staff only), re-proven by toggling them off
    setup: object = None              # callable(world) -> {url binding: value}; minimal domain rows via real services
    bodyless: bool = False            # no request body at all (OpenAPI request None, handler never reads request.data)
    after: dict = field(default_factory=dict)   # label -> {field: None | "set" | literal} exact values on the changed row
    object_keys: tuple = ()           # path kwargs naming an addressed row: a missing id is refused (404 not_found), zero change
    foreign: object = None            # callable(world) -> bindings of a row the actor does NOT own: (404 not_found), zero change
    actions: tuple = ()               # staff mounts: reviewed RBAC action values (each must be named in the owning graph)
    member: object = (403, "permission_denied")  # a plain member of the SAME space calling a staff mount; tuple or {transport: tuple}
    self_only: bool = False           # acts on the caller's own account (no space): an outsider's call changes only that outsider
    # --- decision 944/954 executor extensions: every one is an explicit opt-in whose default keeps today's behaviour ---
    graph_bound: int = 0              # 0 = the reviewed default; else this mount's owning helper graph may walk up to N invocations (97..MAX_GRAPH_BOUND)
    custom_save: tuple = ()           # model labels the owning graph writes whose model overrides save(); re-read from the live model, its save source joins the graph text
    lifecycle: tuple = ()             # model labels with a state/status choice field that the owning workflow named in `sources` moves (need not change on every call)
    serializer_ctor: bool = False     # the request serializer is built inside the owning graph (not in the view's mutation function)
    repeat_noop: bool = False         # a repeated valid body may be a 2xx that changes NO row and writes NO audit (variants only; baseline keeps its audit)
    missing: object = (404, "not_found")        # refusal for an addressed id that does not exist; tuple or {transport: tuple}
    foreign_refusal: object = (404, "not_found")  # refusal for an addressed row the actor does not own; tuple or {transport: tuple}
    json_rendered: bool = False       # compare the RENDERED body to its own JSON encoding (raw datetimes in response.data are fine)
    body_code: str = ""              # the success body has its own `code` field (a desk code): its prefix
    address_body: bool = False        # body mounts: also prove missing/foreign object_keys, sending the valid body to the swapped URL
    public: bool = False              # AllowAny mount: the actor is anonymous (audit actor None, no outsider/anonymous denial)
    replay_status: int | None = None   # Additional documented success for replay of a previously admitted command.

    def __post_init__(self):
        if self.graph_bound and not (MIN_GRAPH_BOUND <= self.graph_bound <= MAX_GRAPH_BOUND):
            raise ValueError(f"graph_bound must be 0 or within {MIN_GRAPH_BOUND}..{MAX_GRAPH_BOUND}, got {self.graph_bound}")
        if self.repeat_noop and self.bodyless:
            raise ValueError("repeat_noop only applies to body mounts (bodiless wire probes already run on fresh rows)")
        if self.address_body and not self.object_keys:
            raise ValueError("address_body needs object_keys")
        if self.public and (self.actions or self.self_only):
            raise ValueError("a public mount has neither staff actions nor a self-only account")


MIN_GRAPH_BOUND, MAX_GRAPH_BOUND = 97, 768  # bounded and explicit: a declaration may widen the walk, never remove it

EFFECTS = {}


def register(view_key, method, effect):
    key = f"{view_key}|{method}"
    assert key not in EFFECTS, f"service effect registered twice: {key}"
    EFFECTS[key] = effect


register("apps.notifications.views_preferences.MemberPreferenceView", "PATCH", Effect(
    graph_bound=384,
    audit=("notification.preference_updated",),
    tables=("notifications.MemberNotificationPreference",),
    rows={"notifications.MemberNotificationPreference": {"feature": "feature", "channel": "channel", "enabled": "enabled"}},
    scope={"notifications.MemberNotificationPreference": {"user": "actor", "makerspace": "space"}},
    values={"enabled": False},
    sources=("apps.notifications.views_preferences.save_preference",),
    gates=("notifications", "notifications.member_preferences"),
    outsider={"browser": (404, "not_found"), "native": (403, "permission_denied")},
))


from tests.census.generated_service_setup_census_D09 import (  # noqa: E402
    guest_pass_foreign, guest_pass_ready, inbox_archivable, inbox_foreign, inbox_readable, inbox_restorable, inbox_row, inbox_unread,
    member_card_ready, units_ready, volunteer_ready, waiver_ready,
)

register("apps.notifications.views_inbox_snooze.InboxSnoozeView", "POST", Effect(
    graph_bound=384,
    audit=("notification.inbox_snoozed",),
    tables=("notifications.NotificationInboxRow",),
    rows={"notifications.NotificationInboxRow": {"snoozed_until": "until"}},
    scope={"notifications.NotificationInboxRow": {"user": "actor", "makerspace": "space"}},
    sources=("apps.notifications.access.personal_space",),
    values={"until": lambda: (datetime.now(timezone.utc) + timedelta(days=7)).replace(microsecond=0).isoformat()},
    gates=("notifications", "notifications.member_inbox", "notifications.inbox_snooze"),
    idempotent=True,
    setup=inbox_row,
    outsider={"browser": (404, "not_found"), "native": (403, "permission_denied")},
))

register("apps.makerspaces.views_community_member.MemberVolunteerHoursView", "POST", Effect(
    graph_bound=384,
    audit=("membership.volunteer_hours_logged",),
    tables=("makerspaces.VolunteerHourEntry",),
    rows={"makerspaces.VolunteerHourEntry": {"minutes": "minutes", "worked_on": "worked_on"}},
    scope={"makerspaces.VolunteerHourEntry": {"member": "actor", "makerspace": "space"}},
    values={"minutes": 30},
    sources=("apps.makerspaces.membership_features.membership_feature_on",),
    gates=("membership", "membership.volunteer_credit"),
    setup=volunteer_ready,
    status=201,
    outsider={"browser": (404, "not_found"), "native": (403, "permission_denied")},  # a stranger is not told of the space
))

_INBOX = "notifications.NotificationInboxRow"
_PER_TRANSPORT = {"browser": (404, "not_found"), "native": (403, "permission_denied")}

register("apps.notifications.views_inbox_snooze.InboxArchiveView", "POST", Effect(
    graph_bound=384,
    audit=("notification.inbox_archived",), tables=(_INBOX,), rows={_INBOX: {}},
    scope={_INBOX: {"user": "actor", "makerspace": "space"}}, after={_INBOX: {"archived_on": "set"}},
    sources=("apps.notifications.access.personal_space",),
    gates=("notifications", "notifications.member_inbox", "notifications.inbox_snooze"),
    bodyless=True, object_keys=("pk",), foreign=inbox_foreign, setup=inbox_archivable, outsider=_PER_TRANSPORT,
))

register("apps.notifications.views_inbox_snooze.InboxRestoreView", "POST", Effect(
    graph_bound=384,
    audit=("notification.inbox_restored",), tables=(_INBOX,), rows={_INBOX: {}},
    scope={_INBOX: {"user": "actor", "makerspace": "space"}},
    after={_INBOX: {"archived_on": None, "snoozed_until": None}},
    sources=("apps.notifications.access.personal_space",),
    gates=("notifications", "notifications.member_inbox", "notifications.inbox_snooze"),
    bodyless=True, object_keys=("pk",), foreign=inbox_foreign, setup=inbox_restorable, outsider=_PER_TRANSPORT,
))

register("apps.makerspaces.views_memberships.MemberWaiverAcceptView", "POST", Effect(
    audit=("membership.waiver_accepted",), tables=("makerspaces.MakerspaceMembership",),
    rows={"makerspaces.MakerspaceMembership": {}}, scope={"makerspaces.MakerspaceMembership": {"user": "actor", "makerspace": "space"}},
    after={"makerspaces.MakerspaceMembership": {"waiver_version_accepted": "census-v1", "waiver_accepted_at": "set", "accepted_waiver": "set"}},
    sources=("apps.makerspaces.waiver_services.accept_waiver",),
    bodyless=True, setup=waiver_ready, outsider=_PER_TRANSPORT,
))

register("apps.makerspaces.views_guest_passes.MyGuestPassWaiverView", "POST", Effect(
    graph_bound=384,
    audit=("membership.guest_pass_waiver_stamped",), tables=("makerspaces.GuestPass",), rows={"makerspaces.GuestPass": {}},
    scope={"makerspaces.GuestPass": {"holder": "actor", "makerspace": "space"}},
    after={"makerspaces.GuestPass": {"waiver_version": "census-v1", "waiver_accepted_at": "set"}},
    values={"accepted": True}, body_code="gp1.",
    sources=("apps.makerspaces.membership_features.membership_feature_on", "apps.makerspaces.guest_pass_lifecycle.stamp_waiver"),
    gates=("membership", "membership.guest_passes"), object_keys=("pass_id",), foreign=guest_pass_foreign,
    setup=guest_pass_ready, outsider=_PER_TRANSPORT,
))

register("apps.notifications.views_inbox.InboxReadView", "POST", Effect(
    graph_bound=384,
    audit=("notification.inbox_read",), tables=(_INBOX,), rows={_INBOX: {}},
    scope={_INBOX: {"user": "actor", "makerspace": "space"}}, after={_INBOX: {"read_at": "set"}},
    sources=("apps.notifications.access.personal_space",),
    gates=("notifications", "notifications.member_inbox"),
    bodyless=True, object_keys=("pk",), foreign=inbox_foreign, setup=inbox_readable, outsider=_PER_TRANSPORT,
))

register("apps.notifications.views_inbox.InboxReadAllView", "POST", Effect(
    graph_bound=384,
    audit=("notification.inbox_read_all",), tables=(_INBOX,), rows={_INBOX: {}},
    scope={_INBOX: {"user": "actor", "makerspace": "space"}}, after={_INBOX: {"read_at": "set"}},
    sources=("apps.notifications.access.personal_space",),
    gates=("notifications", "notifications.member_inbox"),
    bodyless=True, setup=inbox_unread, outsider=_PER_TRANSPORT,
))

register("apps.makerspaces.member_card_views.MemberCardOwnView", "PATCH", Effect(
    audit=("member_card.name_updated",), tables=("makerspaces.MemberCard",), rows={"makerspaces.MemberCard": {}},
    scope={"makerspaces.MemberCard": {"makerspace": "space"}},
    gates=("membership",), setup=member_card_ready, outsider={"browser": (403, "membership_required"), "native": (403, "permission_denied")},
))

register("apps.admin_api.views_community_volunteer.VolunteerHoursListView", "POST", Effect(
    graph_bound=384,
    audit=("membership.volunteer_hours_logged",), tables=("makerspaces.VolunteerHourEntry",),
    rows={"makerspaces.VolunteerHourEntry": {"minutes": "minutes", "worked_on": "worked_on"}},
    scope={"makerspaces.VolunteerHourEntry": {"makerspace": "space"}},
    values={"minutes": 45, "member_id": lambda world: world.member.pk},
    after={"makerspaces.VolunteerHourEntry": {"status": "approved"}},
    sources=("apps.makerspaces.membership_features.membership_feature_on", "apps.makerspaces.volunteer_hours.log_hours"),
    actions=("manage_members",), gates=("membership", "membership.volunteer_credit"), setup=volunteer_ready,
    status=201, replay_status=200,
    outsider={"browser": (404, "not_found"), "native": (403, "permission_denied")},
))

register("apps.admin_api.views_member_units.MemberUnitLevelsView", "PUT", Effect(
    audit=("member_unit.levels_updated",), tables=("makerspaces.MemberUnitSettings",), rows={"makerspaces.MemberUnitSettings": {}},
    scope={"makerspaces.MemberUnitSettings": {"makerspace": "space"}}, values={"levels": ["Region", "Team"]},
    sources=("apps.makerspaces.membership_features.membership_feature_on", "apps.makerspaces.member_units.set_level_names"),
    actions=("manage_member_units",), gates=("membership", "membership.units"), setup=units_ready,
    outsider={"browser": (404, "not_found"), "native": (403, "permission_denied")},
))


def _load_lane_shards():
    """Decision 922: parallel D09 lanes add declarations in `d09_effects_<lane>_NN_census_D09.py` shards (each holds its own
    setup helpers and calls register()); a key declared twice fails collection."""
    from importlib import import_module
    from pathlib import Path
    for path in sorted(Path(__file__).parent.glob("d09_effects_*_census_D09.py")):
        import_module("tests.census." + path.stem)


_load_lane_shards()
