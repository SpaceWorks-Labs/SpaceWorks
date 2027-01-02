"""Lane C inventory shard (payments, accounts, integrations, operations, groupings, hosting_requests, boxes).

Importing this module never touches the database. Exports (see `inv_lanes_D07`): BUILDERS, FACTS, RUNTIME_RELATIONS,
RELATED_DECLARATIONS. `RELATION_CASES` is the lane's own probe table (test_inv_lane_c_01_D07):
(url name, verb, request field, model label, defect reason or "").
"""
CHAT_ROUTES = frozenset({"admin-chat-template", "admin-platform-chat-template"})
DOCUMENT_ROUTES = frozenset({"member-payment-document-url", "payment-document-download"})
MARKER = "d07-lane-c"


def chat_template(operation, world):
    """A ChatTemplate for a registered (feature, event) pair: the generic fixture picks an event the registry does not know."""
    if operation.bare_name not in CHAT_ROUTES:
        return {}
    from apps.integrations.models_chat_templates import ChatTemplate
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    with boundary_tenant_write(world.space.pk):
        row, _created = ChatTemplate.objects.get_or_create(
            makerspace=world.space, feature="hardware_requests", event="deposit_raised",
            defaults={"text_body": "Deposit raised for request {{ request.id }}"})
    world.objects[row._meta.label] = row  # the PATCH serializer instance is THIS row (no generic fixture, which the registry rejects)
    return {"pk": row.pk}


def payment_documents(operation, world):
    """The bill `issue_bill` writes for the pending membership charge (the staff route's writer, for the member and download routes)."""
    if operation.bare_name not in DOCUMENT_ROUTES:
        return {}
    from apps.payments.documents import issue_bill
    from apps.payments.models import PaymentDocument
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_builders_r14a import world_payment
    payment = world_payment(world)
    document = PaymentDocument.objects.filter(payment=payment).order_by("pk").first()
    if document is None:
        with boundary_tenant_write(world.space.pk):
            issue_bill(payment, actor=world.actor)
        document = PaymentDocument.objects.filter(payment=payment).order_by("pk").first()
    return {"document_id": document.pk}


def chat_template_facts(operation, world):
    if operation.bare_name in CHAT_ROUTES and operation.method == "PATCH":
        return {"feature": "hardware_requests", "event": "deposit_raised", "text_body": "Deposit raised {{ request.id }}"}
    return {}


BUILDERS = (chat_template, payment_documents)


def pricing_discount_facts(operation, world):
    """A percentage discount: the sampler fills BOTH `percent_bps` and `amount_off`, which the serializer refuses."""
    if operation.bare_name == "pricing-discounts" and operation.method == "POST":
        return {"percent_bps": 500, "amount_off": None}
    return {}


FACTS = (pricing_discount_facts, chat_template_facts)

D2 = "CENSUS-D07-2: related-field validation returns a field-keyed 400 instead of the canonical 404 "

RELATION_CASES = (
    ("containers", "POST", "parent", "boxes.Box", ""),
    ("container-detail", "PATCH", "parent", "boxes.Box", ""),
    ("admin-platform-native-apps", "POST", "makerspace", "makerspaces.Makerspace", ""),
    ("admin-platform-native-app", "PATCH", "makerspace", "makerspaces.Makerspace", ""),
    ("stocktake-schedules", "POST", "container", "boxes.Box", ""),
    ("stocktake-schedule-detail", "PATCH", "container", "boxes.Box", ""),
    ("report-schedules", "POST", "destination", "integrations.NotificationDestination", ""),
    ("report-schedule-detail", "PATCH", "destination", "integrations.NotificationDestination", ""),
    ("admin-sponsors", "POST", "tier", "payments.SponsorTier", ""),
    ("admin-sponsors", "POST", "organization", "organizations.Organization", ""),
    ("admin-sponsor", "PATCH", "tier", "payments.SponsorTier", ""),
    ("admin-sponsor", "PATCH", "organization", "organizations.Organization", ""),
    ("admin-sponsor-perks", "POST", "tier", "payments.SponsorTier", ""),
    ("admin-sponsor-perks", "POST", "sponsor", "payments.Sponsor", ""),
    ("pricing-discounts", "POST", "plan", "makerspaces.MembershipPlan", ""),
    ("pricing-discounts", "POST", "member", "accounts.User", ""),
    ("pricing-discount", "PATCH", "plan", "makerspaces.MembershipPlan", ""),
    ("pricing-discount", "PATCH", "member", "accounts.User", ""),
)

# Platform-only routes refuse a tenant caller before the relation field is read: the decided answer for BOTH values is the 403.
RELATION_ANSWER = {("admin-platform-native-apps", "POST", "makerspace"): (403, "permission_denied"),
                   ("admin-platform-native-app", "PATCH", "makerspace"): (403, "permission_denied")}

# (qualified serializer, field path): every relation an executed probe of RELATION_CASES exercised (xfail defects included).
RUNTIME_RELATIONS = {
    ("apps.boxes.serializers.BoxSerializer", "parent"),
    ("apps.operations.views_stocktake_discipline.ScheduleSerializer", "container"),
    ("apps.operations.serializers_report_schedules.ReportScheduleSerializer", "destination"),
    ("apps.payments.donations.serializers_sponsors.PerkSerializer", "tier"),
    ("apps.payments.donations.serializers_sponsors.PerkSerializer", "sponsor"),
    ("apps.payments.donations.serializers_sponsors.SponsorSerializer", "tier"),
    ("apps.payments.donations.serializers_sponsors.SponsorSerializer", "organization"),
    ("apps.payments.pricing.serializers_rules.PriceDiscountSerializer", "plan"),
    ("apps.payments.pricing.serializers_rules.PriceDiscountSerializer", "member"),
    ("apps.accounts.views_platform_native_apps.NativeAppSerializer", "makerspace"),
}
RELATED_DECLARATIONS = {
    ("apps/operations/serializers_report_schedules.py", 124, "ConcealedPrimaryKeyRelatedField"),
    ("apps/payments/donations/serializers_sponsors.py", 67, "ConcealedPrimaryKeyRelatedField"),
    ("apps/payments/donations/serializers_sponsors.py", 68, "ConcealedPrimaryKeyRelatedField"),
    ("apps/payments/donations/serializers_sponsors.py", 97, "ConcealedPrimaryKeyRelatedField"),
}

# ---- built-state slot probe (test_inv_lane_c_02_D07): own pins, written ONLY by `record` ----
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).parent
PINS_FILE = HERE / "inv_pins_lane_c_D07.json"
KEY = "lane_c_slots"
SEP = "@@"
APPS = frozenset({"payments", "accounts", "integrations", "operations", "groupings", "hosting_requests", "boxes"})
# Reviewed per-route answers of a PUBLIC space slug (decision 1084(3): a public space's existence is not secret).
# (operation key, selector, transport) -> ((foreign status, code), (missing status, code), "source file:line of the difference")
_PUBLIC = "apps/makerspaces/origin_scope.py:132-138 (decision 1119(b): one text for foreign and missing) (native) / get_public_makerspace + public_space (browser)"
SLOT_ORACLE_OVERRIDES = {
    (("pricing-quote", "POST", "/api/v1/public/<slug:makerspace_slug>/pricing/quote"), "makerspace_slug", "browser"):
        ((200, None), (404, "not_found"), "apps/payments/views_pricing_quote.py:113 " + _PUBLIC),
    (("pricing-quote", "POST", "/api/v1/public/<slug:makerspace_slug>/pricing/quote"), "makerspace_slug", "native"):
        ((403, "permission_denied"), (403, "permission_denied"), "apps/makerspaces/origin_scope.py:132-138 (decision 1119(b): one text for foreign and missing)"),
    (("public-donation-page", "GET", "/api/v1/public/<slug:makerspace_slug>/donations"), "makerspace_slug", "browser"):
        ((200, None), (404, "not_found"), "apps/payments/donations/views_public.py:97 " + _PUBLIC),
    (("public-donation-page", "GET", "/api/v1/public/<slug:makerspace_slug>/donations"), "makerspace_slug", "native"):
        ((403, "permission_denied"), (403, "permission_denied"), "apps/makerspaces/origin_scope.py:132-138 (decision 1119(b): one text for foreign and missing)"),
}

# Decision 1084(2): staff routes that look their `pk` child up INSIDE the already-authorized home makerspace (path `makerspace_id`)
# and are not in `origin_scope_routes.MODEL_LOOKUPS`: a foreign and a missing child both answer the canonical 404 not_found on BOTH
# transports. This is the test-side registration of those routes (the product registry is not edited).
CHILD_LOOKUP_ROUTES = frozenset({
    "admin-grouping-dimension", "admin-grouping-dimension-archive", "admin-grouping-dimension-restore", "admin-grouping-value",
    "admin-grouping-value-archive", "admin-grouping-value-restore", "admin-grouping-value-create", "admin-smart-group",
    "admin-smart-group-archive", "admin-smart-group-preview", "admin-smart-group-restore", "admin-sponsor", "admin-sponsor-archive",
    "admin-sponsor-restore", "admin-sponsor-charges", "admin-sponsor-event-link", "admin-sponsor-logo", "admin-sponsor-tier",
    "admin-chat-template", "admin-sponsor-charge-return", "admin-sponsor-perk-fulfil",
    "admin-donation-campaign", "admin-donation-cancel", "admin-donation-pledge", "email-suppression-delete", "problem-report-resolve",
    # C2 (d07invc2-3: native `pk` answered the identical canonical 404 for a foreign and a missing child):
    "admin-donation-return", "admin-donation-receipt-reissue", "admin-donation-claim-confirm", "admin-donation-claim-reject",
    "admin-donation-tax-receipt", "admin-makerspace-hosting-invitation-cancel", "admin-sponsor-event-links",
})
# Routes documented web-only (docs/mobile/MOBILE-API-0.12.0.md): organization-derived authority (lines 22, 1206-1210), the public/signed
# non-account OAuth callbacks (n/a, lines 1409-1410) and the platform area. A native token is refused with the same 403 for a foreign and a missing id.
NATIVE_WEB_ONLY = {name: "docs/mobile/MOBILE-API-0.12.0.md:1206-1210" for name in (
    "admin-organization-email-sender", "admin-organization-hosting-invitations", "admin-organization-hosting-invitation-cancel",
    "organization-analytics")}
NATIVE_WEB_ONLY.update({name: "docs/mobile/MOBILE-API-0.12.0.md:1409-1410 (n/a: signed non-account protocol)" for name in (
    "notification-slack-oauth", "notification-discord-oauth", "notification-mattermost-oauth")})
# Money routes whose objects need the committed encryption-on world (lane B's pattern, test_inv_lane_c_04).
PAYOUT_PREFIXES = ("finance-event-payee", "finance-event-payout", "member-event-payee", "member-event-payout")
# Tax receipts need an encrypted PAN: the tenant key is minted by the real service in the same committed world (C2).
COMMITTED_PREFIXES = PAYOUT_PREFIXES + ("admin-donation-tax-receipt", "member-donation-tax-receipt")


def committed(op):
    return op.bare_name.startswith(COMMITTED_PREFIXES)


def pinned_ids():
    if not PINS_FILE.exists():
        return frozenset()
    return frozenset(json.loads(PINS_FILE.read_text(encoding="utf-8")).get(KEY, ()))


SLOT_PAIRS = {(tuple(parts[:3]), parts[3]) for parts in (entry.split(SEP) for entry in pinned_ids())}

LINE = re.compile(r"^tests/census/test_inv_lane_c_0[2345]_D07\.py::\w+\[(?:browser|native)-(.*)\] (PASSED|FAILED|ERROR|XFAIL|XPASS|SKIPPED)")


def record(logs):
    seen = {}
    for log in logs:
        for raw in Path(log).read_text(encoding="utf-8", errors="replace").splitlines():
            match = LINE.match(raw)
            if match:
                seen.setdefault(match[1], []).append(match[2])
    data = json.loads(PINS_FILE.read_text(encoding="utf-8")) if PINS_FILE.exists() else {}
    current = set(data.get(KEY, ()))
    for ident, outcomes in seen.items():
        if len(outcomes) >= 2 and all(outcome == "PASSED" for outcome in outcomes):
            current.add(ident)
        else:
            current.discard(ident)
    data[KEY] = sorted(current)  # the generator recorder owns every other key of this file: keep them
    PINS_FILE.write_text(json.dumps(data, indent=0, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print({KEY: len(current)})


if __name__ == "__main__":
    record(sys.argv[1:])
