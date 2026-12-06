"""D07 inventory lanes A and E, part 9 (CEN-AE): the reviewed policy tables of the built-state slot probes and the small builders.

Importing this module never touches the database. `apply(op, monkeypatch)` is called by `test_inv_lane_a_08_D07` and
`test_inv_lane_e_03_D07` (function scoped, undone with the test) and patches lane C's reviewed tables for this one operation:

* native WEB-ONLY surfaces: a native token is refused alike (403, same text) for a foreign and a missing id, the browser half carries
  the real home control. Three classes: organization governance consoles (docs/mobile/MOBILE-API-0.12.0.md:161-163), account-wide member
  routes that name no makerspace (:18-26, :195-207) and the LEGACY `/api/public/...` mount, whose only native-reachable member-surface
  path is `/api/v1/public/` (apps/accounts/surface_policy.py:255-262; the v1 twin of each route is probed on both transports);
* result witnesses of routes whose declared schema cannot name the paged envelope;
* GET query strings the shared factory does not know.
"""
SPACE_FREE_MEMBER = frozenset({
    "auth-access-token-revoke", "member-card-job", "member-card-job-result", "member-shop-order", "member-shop-order-cancel",
    "membership-invitation-claim", "membership-invitation-claim-legacy", "membership-request-resubmit"})
# Account-wide object routes: the caller's OWN object is refused natively (403, the native cut) while a foreign and a missing id answer the
# same 404 (apps/accounts/surface_policy.py `_conceal_outsider`): `native_cut_probe` proves exactly that pair.
NATIVE_CUT_404 = frozenset({"admin-organization-hours-ledger", "member-organization-leave", "member-project-banner", "member-project-gallery", "member-project-teammates"})
PUBLIC_WRITES = frozenset({"public-invitation-request", "public-membership-request"})
LEGACY_MOUNT = "/api/public/"
LEGACY_ROUTES = frozenset({"public-inventory-watch", "public-inventory-categories", "public-makerspace-stats"})
ORGANIZATION_PREFIX = "admin-organization"
WITNESSES = {"member-quizzes": (200, None, ("count", "results")),
             "member-skills-suggestions": (200, None, ("results",)),
             "public-member-units": (200, None, ("levels", "units", "selected", "plan_ids"))}


def _quiz_diff(world):
    """`from`/`to` revision numbers of the census quiz (`inv_lane_e_10_D07.quiz_version` writes the matching `FormVersion`)."""
    from apps.forms_quiz.models import Quiz
    from tests.census.adapters.d07_models import local_row
    revision = local_row(Quiz, world).revision
    return {"from": revision, "to": revision}


def _availability(world):
    from datetime import timedelta
    from django.utils import timezone
    start = (timezone.now() + timedelta(days=2)).replace(hour=10, minute=0, second=0, microsecond=0)
    return {"starts_at": start.isoformat(), "ends_at": (start + timedelta(hours=1)).isoformat()}


QUERIES = {"admin-quiz-version-diff": _quiz_diff, "public-space-availability": _availability}


def native_cut_probe(op, converter, selector, model, kind, home, away, client):
    """Native half of `NATIVE_CUT_404` routes (no home control exists natively: the route cannot resolve a makerspace)."""
    from tests.census.adapters.d07_factory import prepare
    from tests.census.guard_census_D07 import no_domain_writes
    from tests.census.test_inv_lane_c_02_D07 import slot_value
    from tests.census.inv_lane_c_03_D07 import pre_state
    from tests.census.inventory_census_D07 import MISSING, answer, send
    pre_state(op, home)
    prepared = prepare(op, home, transport="native")
    pre_state(op, away)
    foreign = slot_value(converter, selector, kind, prepare(op, away, transport="native"), away)
    assert str(foreign) != str(slot_value(converter, selector, kind, prepared, home))
    own = answer(send(client, op, body=prepared.body, query=prepared.query, bindings=prepared.bindings))
    assert own[0] != 404 or op.bare_name == "admin-organization-hours-ledger", ("the owner is told the same as a stranger", op.key, own)
    answers = []
    for target in (foreign, MISSING):
        with no_domain_writes(route_name=op.bare_name):
            answers.append(answer(send(client, op, body=prepared.body, query=prepared.query, bindings={**prepared.bindings, selector: target})))
    assert answers[0] == answers[1] and answers[0][0] == 404, (op.key, selector, answers)


class Surface(frozenset):
    """`NATIVE_MEMBER_SURFACE` plus this operation's reviewed web-only classes (`op.bare_name in surface`)."""

    def __new__(cls, base, extra):
        self = super().__new__(cls, base)
        self.extra = extra
        return self

    def __contains__(self, name):
        return frozenset.__contains__(self, name) or self.extra(name)


def apply(op, monkeypatch, request=None, transport=None):
    from tests.census import inv_lane_c_09_D07 as policy
    from tests.census.adapters import d07_route_inputs_r14c as inputs
    from tests.census.inv_lane_a_06_D07 import WITNESSES as lane_a

    def web_only(name):
        return (name in SPACE_FREE_MEMBER or name.startswith(ORGANIZATION_PREFIX)
                or (op.path.startswith(LEGACY_MOUNT) and name in LEGACY_ROUTES))

    monkeypatch.setattr(policy, "NATIVE_MEMBER_SURFACE", Surface(policy.NATIVE_MEMBER_SURFACE, web_only))
    monkeypatch.setattr(policy, "WITNESSES", {**policy.WITNESSES, **lane_a, **WITNESSES})
    # Public WRITE routes: a foreign PUBLIC slug is a legitimate write to that other space (a public space's existence is not secret), so the
    # browser probe's foreign value is a SUSPENDED space, which must conceal with the missing slug's 404 (`inv_lane_c_09_D07.HIDDEN_FOREIGN`).
    monkeypatch.setattr(policy, "HIDDEN_FOREIGN", policy.HIDDEN_FOREIGN | PUBLIC_WRITES)
    # The legacy-mount xfail was removed when `surface_policy._LEGACY_PUBLIC_READS` admitted these routes (CEN-AE defect 1, fixed by FIX-W5-B).
    from tests.census.inv_lane_e_11_D07 import PUBLIC_IMAGE_ROUTES, public_images
    if op.bare_name in PUBLIC_IMAGE_ROUTES:
        public_images(monkeypatch)
    if op.bare_name in {"member-payment-checkout", "member-payment-mobile-intent"}:  # the vendor SDK calls only; the ledger stays real
        from types import SimpleNamespace
        from apps.payments import stripe_client
        monkeypatch.setattr(stripe_client, "create_checkout_session", lambda source, *, idempotency_key, **data: {"id": "cs_d07", "url": "https://checkout.example.test/d07"})
        monkeypatch.setattr(stripe_client, "create_payment_intent", lambda source, *, idempotency_key, **data: {"id": "pi_d07", "client_secret": "pi_d07_secret"})
    if op.bare_name == "member-payment-mobile-intent":  # device-only route: a browser session is refused by design (no home control)
        from tests.census import inv_lane_c_05_D07 as devices
        monkeypatch.setattr(devices, "NATIVE_ONLY", frozenset(devices.NATIVE_ONLY | {"member-payment-mobile-intent"}))
    if op.bare_name in QUERIES and op.method == "GET":
        original = inputs.query_for
        monkeypatch.setattr(inputs, "query_for", lambda operation, world: (
            QUERIES[operation.bare_name](world) if operation.bare_name in QUERIES else original(operation, world)))


def _short(operation):
    return operation.name.split(":")[-1]


def _write(world):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    return boundary_tenant_write(world.space.pk)


def card_organization(operation, world):
    """FACTS (run before the builders): the shared card builder creates the organization with a FIXED slug, so the away world collides
    with the home one. Pre-seat the organization it would make, with a slug per world, and let it find it in `world.objects`."""
    if operation.bare_name != "admin-organization-member-card-design" or world.objects.get("d07_card_org") is not None:
        return {}
    from apps.card_designs import org_default
    from apps.organizations.models import Organization, OrganizationMakerspace
    with _write(world):
        org = Organization.objects.create(name="D07 card org", slug=f"d07-card-org-{world.space.pk}")
        OrganizationMakerspace.objects.create(organization=org, makerspace=world.space, relationship="owner", created_by=world.actor)
        org_default.create(world.actor, org)
    world.objects["d07_card_org"] = org
    return {}


def admission_file(operation, world):
    """The census member's own READY upload (the row `files.complete` writes: bytes, hash and scan result satisfy `appfile_ready_integrity`)."""
    if _short(operation) not in {"member-admission-file", "member-admission-file-link"}:
        return {}
    from uuid import uuid4
    from apps.makerspaces.models import MembershipApplicationFile
    with _write(world):
        row = MembershipApplicationFile.objects.create(
            makerspace_id=world.space.pk, owner=world.actor, question_id="d07-file", state="ready", expected_bytes=10, actual_bytes=10,
            declared_mime="image/png", canonical_mime="image/png", sha256="a" * 64, scan_status="skipped",
            object_key=f"application-files/{world.space.pk}/{uuid4().hex}")
    return {"asset_id": row.pk}


BUILDERS = [admission_file]
FACTS = [card_organization]
