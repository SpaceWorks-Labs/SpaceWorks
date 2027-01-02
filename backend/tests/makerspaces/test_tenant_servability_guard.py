"""AST guard for archived-style tenant exclusions.

This guard sees statically written ``archived_at`` attributes/lookups and calls to the
known archived-ID helpers in Python files under ``apps/``. It cannot see dynamically
constructed ORM lookup names, raw SQL, or policy implemented outside Python, so those
still require review and behavioural tests.
"""

import ast
from dataclasses import dataclass
from pathlib import Path

import pytest

import apps.makerspaces


APPS_DIR = Path(apps.makerspaces.__file__).resolve().parent.parent
ARCHIVE_HELPERS = {"archived_makerspace_ids", "_exclude_archived_ids"}
SERVABILITY_CALLS = {
    "is_servable",
    "servable_q",
    "servable_queryset",
    "unservable_makerspace_ids",
    "archived_or_inactive_makerspace_ids",
    *ARCHIVE_HELPERS,
}

# These operations deliberately need rows that normal traffic must not serve.
EXEMPTIONS = {
    # Finds exactly the archived and moved spaces, and only to replace a refusal with the missing answer (F44, F45).
    ("tenant_migration/hidden_space_answers.py", "conceal_hidden_refusal"),
    # The policy implementation necessarily contains the raw fields it centralizes.
    ("makerspaces/servability.py", "is_servable"),
    ("makerspaces/servability.py", "archived_or_inactive_makerspace_ids"),
    # This status-only boundary deliberately finds paused rows without serving their data.
    ("makerspaces/servability.py", "public_availability_queryset"),
    # Archive recovery must inspect and clear archived_at, and purge must inspect it.
    ("makerspaces/lifecycle_archive.py", "unarchive"),
    ("makerspaces/lifecycle_purge.py", "purge_locked"),
    # /control/ is the superadmin recovery surface for archived/import-failed rows.
    ("makerspaces/admin.py", "ArchivedFilter.queryset"),
    ("makerspaces/admin.py", "MakerspaceAdmin.has_delete_permission"),
    ("makerspaces/admin.py", "MakerspaceAdmin.archived"),
    # Members may discover old charges only after a tenant has actually been archived.
    ("payments/views_member.py", "ArchivedPaymentDiscoveryView.get"),
    # The abort-recovery twin of `unarchive`: cutover archives the source, so reopening
    # it after a failed migration must both inspect and clear `archived_at`. Routing it
    # through the servability policy would make the one operation that undoes a cutover
    # refuse to run on the only state it is ever called in. It is not a hole -- it
    # requires a superuser, a locked pairing, and a verified single-use abort receipt
    # from the target proving it reached ABORTED and can no longer activate.
    ("tenant_migration/cutover.py", "reopen_source"),
    # The same recovery when the target is gone and can never sign that receipt (decision 2269), and the shared
    # step that clears `archived_at`. Superuser only, under the exclusive source gate and the locked handoff.
    ("tenant_migration/cutover.py", "reopen_source_without_receipt"),
    ("tenant_migration/cutover.py", "_reopen_handoff"),
    # Release 2 L4: these read a MEMBERSHIP PLAN's or TITLE's own `archived_at` (a retired
    # plan or title), never the makerspace's; the tenant is gated elsewhere on each path.
    ("admin_api/bulk_import_members.py", "existing_state"),
    ("admin_api/views_membership_plan_archive.py", "_set_archived"),
    ("makerspaces/membership_admission_plans.py", "resolve_join"),
    ("makerspaces/membership_admission_settings.py", "plan_feature_needs"),
    ("makerspaces/membership_import_accept.py", "_open_term"),
    ("makerspaces/membership_invite_links.py", "create_link"),
    ("makerspaces/membership_plan_policy.py", "listed_plans"),
    ("makerspaces/membership_plan_services.py", "create_term"),
    ("makerspaces/membership_titles.py", "assign"),
    ("makerspaces/membership_titles.py", "primary_title"),
    ("makerspaces/membership_titles.py", "set_archived"),
    ("makerspaces/models_membership_plans.py", "MembershipPlan.listed"),
    ("makerspaces/views_public_plans.py", "PublicInviteLinkView.get"),
    # Release 2 L15: a PRICE DISCOUNT rule's own `archived_at` (a retired rule kept for frozen
    # quotes), not tenant archival; the views are already makerspace-scoped and servable.
    ("payments/pricing/discount_services.py", "archive_discount"),
    ("payments/pricing/discount_services.py", "update_discount"),
    ("payments/pricing/discounts.py", "candidates"),
    ("payments/views_pricing_discounts.py", "DiscountListView.get"),
    # Release 2 L21a: an EVENT CHECK-IN LIST's own `archived_at` (a retired desk list); the event
    # and its makerspace are resolved and gated by the check-in surface first.
    ("events/checkin_lists.py", "project"),
    ("events/checkin_lists.py", "scan"),
    ("events/checkin_lists.py", "update"),
    # Parity E-B5: list upkeep reads the same list-level `archived_at`.
    ("events/checkin_lists.py", "_check_quota"),
    ("events/checkin_lists.py", "reorder"),
    ("events/checkin_lists.py", "undo"),
    ("events/staff_list_guests.py", "list_columns"),
    ("managed_hosting/extra_quota_counters.py", "checkin_lists"),
    # Release 2 L18: a SPONSOR's own `archived_at` (a retired sponsor kept for its charges and perks);
    # every path is makerspace-scoped and behind the donations surface's servable tenant.
    ("payments/donations/reports_sponsors.py", "_perk_rows"),
    ("payments/donations/sponsors.py", "archive_sponsor"),
    ("payments/donations/tasks.py", "_due_perks"),
    ("payments/donations/views_sponsors.py", "PerkListView.post"),
    ("payments/donations/views_sponsors.py", "SponsorListView.get"),
    ("payments/donations/wall.py", "live_sponsors"),
    # Release 2 L22: a SHOP PRODUCT's or VARIANT's own `archived_at` (a retired catalogue row kept
    # for past orders); the shop views and the public catalogue resolve a servable space first.
    ("shop/pricing.py", "resolve_items"),
    ("shop/public.py", "_variants"),
    ("shop/public.py", "public_products"),
    ("shop/services_catalogue.py", "_components"),
    ("shop/services_catalogue.py", "archive_product"),
    ("shop/services_catalogue.py", "archive_variant"),
    ("shop/views_staff_catalogue.py", "ShopProductListView.get"),
    # 0.12.0: a CARD DESIGN's, ID PROGRAMME's, DAY-PASS PRODUCT's or SHOP VARIANT's own `archived_at` (a retired
    # catalogue row kept for issued cards, passes and past orders), never the makerspace's; each caller resolves
    # a servable space first.
    # Deliberately stricter than the policy, which admits a paused space for the superadmin: the organisation's
    # default card moves to and from spaces in use only, the same answer for every actor. Archived and
    # non-active spaces are both out.
    ("card_designs/org_default.py", "is_in_use"),
    ("card_designs/archive.py", "archive"),
    ("card_designs/archive.py", "unarchive"),
    # The admitted editor's design is locked again to check its own editability.
    ("card_designs/designs.py", "_locked_editable"),
    ("card_designs/resolution.py", "get_or_create"),
    ("card_designs/resolution.py", "_resolve"),  # the read moved from `resolve` into its helper
    ("card_designs/views_designs.py", "SpaceCardDesignListView.get"),
    ("events/id_cards.py", "has_published_design"),
    ("events/id_cards.py", "reconcile_due"),
    ("id_programmes/services.py", "archive"),
    # The duplicate-name query follows the canonical tenant exclusion in rbac.can.
    ("id_programmes/services.py", "create"),
    ("id_programmes/services.py", "unarchive"),
    ("id_programmes/services.py", "update"),
    ("id_programmes/views.py", "OrganizationProgrammeListView.get"),
    ("makerspaces/guest_pass_day.py", "archive_product"),
    ("makerspaces/guest_pass_day.py", "public_products"),
    ("makerspaces/guest_pass_day.py", "require_on_sale"),  # the product's own archived_at; both callers lock the space first
    ("makerspaces/guest_pass_day.py", "save_product"),
    ("operations/reports_shop_products.py", "build_shop_stock_value"),
    ("shop/event_offers.py", "_variants"),
    # 0.12.0 (member units, title cards, public offers): a MEMBER UNIT's, CARD DESIGN's, MEMBERSHIP TITLE's,
    # MEMBERSHIP PLAN's or SHOP PRODUCT's own `archived_at` (a retired row kept for its history), never the
    # makerspace's; each caller already resolves a servable space (the unit services run under the member-unit
    # module gate, the quota counters under a loaded space, the public offers over the servable public list).
    ("admin_api/bulk_import_members_units.py", "resolve_import_unit"),
    ("card_designs/resolution_roles.py", "get_or_create_variant"),
    ("card_designs/resolution_roles.py", "variant"),
    ("card_designs/title_cards.py", "status_of"),
    ("card_designs/title_cards.py", "title_rows"),
    ("card_designs/views_badges.py", "_event_designs"),
    ("inventory/public_offers.py", "build_public_offers"),
    ("makerspaces/member_unit_assign.py", "_live_unit"),
    ("makerspaces/member_unit_assign.py", "set_plan_units"),
    ("makerspaces/member_units.py", "archive_unit"),
    ("makerspaces/member_units.py", "create_unit"),
    ("makerspaces/member_units.py", "move_unit"),
    ("makerspaces/member_units.py", "restore_unit"),
    ("makerspaces/member_units.py", "tree"),
    ("makerspaces/membership_join_units.py", "_existing_unit"),
    ("makerspaces/membership_join_units.py", "_invite_unit"),
    ("makerspaces/membership_join_units.py", "apply_request_unit"),
    ("makerspaces/membership_join_units.py", "unit_by_code"),
    # The same MEMBER UNIT column: a retired unit takes no new people. Reached from the add, invite and walk-in
    # routes after `rbac.can`, which grants nobody an action on an unservable space (rbac.effective_actions).
    ("makerspaces/membership_join_units.py", "unit_for_added_member"),
    ("managed_hosting/extra_quota_counters.py", "member_units"),
    ("managed_hosting/extra_quota_counters.py", "membership_plans"),
    ("managed_hosting/extra_quota_counters.py", "shop_products"),
    ("operations/reports_unit_league.py", "_tallies"),
    # Decision 1119 (FIX-W5-B): a GROUPING DIMENSION's, GROUPING VALUE's, SMART GROUP's, QUIZ's, MEMBERSHIP PLAN's, MEMBER UNIT's, SHOP VARIANT's or
    # CARD DESIGN's own `archived_at` (a retired row kept for its history), never the makerspace's. Staff routes resolve the space through the rbac-scoped
    # `_makerspace` first, member routes through `active_membership` (servable), and the services receive an already-resolved space or row, as for the
    # member-unit exemptions above.
    ("admin_api/views_machine_quiz.py", "MachineQuizView.get"),
    ("admin_api/views_machine_quiz.py", "MachineQuizView.patch"),
    ("admin_api/serializers_membership_plan_rules.py", "_validate_renew_into"),
    ("admin_api/serializers_membership_plan_rules.py", "_validate_renewal_smart_group"),
    ("forms_quiz/serializers.py", "QuizMemberListItemSerializer.get_archived"),
    ("forms_quiz/serializers.py", "QuizMemberListItemSerializer.get_attempts_left"),
    ("forms_quiz/services_attempts.py", "submit_attempt"),
    ("forms_quiz/services_quiz.py", "set_archived"),
    ("forms_quiz/views_member.py", "MemberAttemptsView.get"),
    ("forms_quiz/views_member.py", "_accessible_quizzes"),
    ("forms_quiz/views_staff.py", "QuizListView.get"),
    # Machine access callers supply a scoped space. The nested lookup retires quizzes only.
    ("machines/access_grants.py", "passing_quiz_ids"),
    # The QUIZ's own `archived_at`: a retired test cannot be taken any more, so the refusal says so. Its only caller
    # finds the machine through `servable_queryset` first.
    ("machines/access_grants.py", "quiz_offer"),
    ("groupings/assign.py", "_live_value"),
    ("groupings/assign.py", "apply_request_values"),
    ("groupings/assign.py", "clean_join_values"),
    ("groupings/assign.py", "join_dimensions"),
    ("groupings/assign.py", "set_staff_scope"),
    ("groupings/eligibility.py", "_audience"),
    ("groupings/eligibility_schema.py", "validate"),
    ("groupings/eligibility_services.py", "choices"),
    ("groupings/filters.py", "apply_smart_group_filter"),
    ("groupings/services.py", "_require_free_dimension_name"),
    ("groupings/services.py", "_require_free_value_name"),
    ("groupings/services.py", "create_dimension"),
    ("groupings/services.py", "create_value"),
    ("groupings/services.py", "set_dimension_archived"),
    ("groupings/services.py", "set_value_archived"),
    ("groupings/services.py", "update_dimension"),
    ("groupings/services.py", "update_value"),
    ("groupings/smart_services.py", "create_smart_group"),
    ("groupings/smart_services.py", "set_smart_group_archived"),
    ("groupings/views_smart.py", "SmartGroupListView.get"),
    ("groupings/views_smart.py", "group_dict"),
    ("groupings/views_structure.py", "GroupingDimensionListView.get"),
    ("groupings/views_structure.py", "dimension_dict"),
    ("groupings/views_structure.py", "value_dict"),
    ("integrations/reminder_routing.py", "eligible_memberships"),
    ("inventory/tracking_conversion_blockers.py", "conversion_blockers"),
    ("makerspaces/membership_auto_approval.py", "_check_target"),
    ("makerspaces/membership_auto_approval.py", "_smart_group"),
    ("makerspaces/membership_invite_links.py", "_clean_grouping_presets"),
    ("makerspaces/membership_renewal_conditions.py", "renewal_group_eligible"),
    ("makerspaces/membership_renewal_conditions.py", "target_plan"),
    ("operations/requests_hub/sources_people.py", "_card_designs"),
    # Decision 1119 (FIX-W5-B): the PLAN's / SPONSOR's own `archived_at`, never the makerspace's. `_refuse_if_referenced` runs under
    # `locked_space` (servable) in `set_smart_group_archived`; `raise_charge` resolves the space through `require_fundraising_locked` first.
    ("groupings/smart_services.py", "_refuse_if_referenced"),
    ("payments/donations/sponsors.py", "raise_charge"),
    # The member view passes a servable active membership's tenant to the quiz read.
    ("machines/views_member_machine_access.py", "_required_tests"),
    # The already-authorized To-Buy command checks only its source variant/product.
    ("shop/restock.py", "restock_from_to_buy"),
    # The archive timestamp invalidates a private export's disclosure signature.
    ("operations/report_export_authority.py", "_space_configuration"),
    # Platform archive commands need the transition timestamp to schedule purge.
    ("space_controls/services_schedule.py", "run_archive"),
    ("space_controls/views_lifecycle.py", "ArchiveNowView.run"),
    # Decision 1119: the public lifecycle probe is a status-only boundary like `public_availability_queryset`: it deliberately reads the makerspace's own
    # `archived_at` to answer paused/archived/moved, and answers None (one identical 404) for every state that must stay concealed.
    ("space_controls/public_state.py", "public_state"),
    # A person may delete their account although one of their spaces is archived: that space takes no ordinary
    # write admission, only the privacy departure. A paused or migrating space blocks the deletion beforehand
    # (`makerspace_gated`), so it never reaches this line.
    ("accounts/account_deletion.py", "_attempt"),
    # Expired rollback copies are deleted in archived spaces too. The archive state only picks the authority:
    # the bound `archived_cleanup` for an archived space, ordinary admission for an open one.
    ("backup/object_restore_cleanup.py", "_clean_row"),
    # A person's own picture stands in the rows of all their spaces, so a removed one must also go in a closed space;
    # `servable_q` would leave it there. `_role_in` asks `is_servable` for each space first. This read only picks the
    # authority, as above, and never for the space the change is recorded in or the picture's file belongs to.
    ("makerspaces/profile_images.py", "_lock_spaces"),
    # The write admission itself. `require_servable` decides just above; this read only names the admission
    # for the test observer.
    ("core/lock_order.py", "lock_makerspace_rows"),
    # The opposite check: purge and archived cleanup authority is refused UNLESS the space is archived.
    ("core/makerspace_admission.py", "archived_write_authority"),
    # Retiring a skipped email is allowed in an archived space; finishing its campaign is not, so that step is
    # left out there. `reconcile` takes ordinary write admission for every other space.
    ("integrations/broadcasts_delivery.py", "finished"),
    # Deliberately stricter than the policy, which admits a paused space for the superadmin: queued messages of
    # a paused space are held for everybody and go out after it reopens.
    ("integrations/notification_tasks.py", "sweep_notification_outbox"),
    # A kit PART's own `archived_at` (a retired shop variant), never the makerspace's. The public shop resolves
    # a servable space, the desk goes through rbac, and both orders lock the space for writing.
    ("inventory/availability_shop.py", "sellable"),
    ("shop/pricing.py", "priced_basket"),
    # A MEMBER UNIT's own `archived_at`: no new notice for a retired unit. `notices.post` has locked a servable
    # space and checked the actor's authority there first.
    ("notifications/notice_units.py", "for_post"),
    # A card design's, a saved group's or a membership plan's own `archived_at`, never the makerspace's.
    ("card_designs/org_default.py", "unprinted_shared_design_organization"),
    ("groupings/models.py", "SmartGroup.Meta"),
    ("payments/pricing/public_quote.py", "_quotable_plans"),
    # The superadmin's space list, where archived spaces are one of the filters.
    ("space_controls/health.py", "state_filter"),
    # The opposite question: only a space archived here, whose wallet passes must be told that they are void. A
    # paused, moved or aborted one is not. `_due_passes` picks every other pass through `servable_q`.
    ("card_designs/wallet/content.py", "space_closed"),
    ("card_designs/wallet/content.py", "closed_space_q"),
    ("card_designs/wallet/service.py", "_sweep_pass"),
    # The opposite question again: only a space that is paused, which can resume, holds its event notices for later.
    # An archived or purged one ends them, and `is_servable` answers the same for both. It admits nobody.
    ("events/paused_host.py", "_paused"),
    # The retention purge must also reach an archived or moved-out space: its expired export file is still stored and
    # charged. It only picks ids of expired jobs for the purge and serves no row to anybody
    # (tests/data_export/test_closed_space_purge.py proves the purge is its one caller).
    ("data_export/tasks.py", "archived_expired_jobs"),
    ("data_export/tasks.py", "closed_stale_running_jobs"),  # the same purge, for a crashed worker's row
}


@dataclass(frozen=True, order=True)
class Site:
    path: str
    function: str
    line: int


def _call_name(node):
    return getattr(node.func, "attr", None) or getattr(node.func, "id", None)


def _archive_style(node, parents):
    if isinstance(node, ast.keyword):
        parent = parents.get(node)
        return bool(
            node.arg
            and "archived_at" in node.arg
            and isinstance(parent, ast.Call)
            and _call_name(parent)
            in {"Q", "exclude", "filter", "get", "get_object_or_404", "update"}
        )
    if isinstance(node, ast.Attribute):
        return node.attr == "archived_at"
    return isinstance(node, ast.Call) and _call_name(node) in ARCHIVE_HELPERS


def _function_name(node, parents):
    names = []
    current = node
    while True:
        if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.append(current.name)
        if current not in parents:
            break
        current = parents[current]
    return ".".join(reversed(names)) or "<module>"


def _sites():
    sites = []
    functions = {}
    for path in APPS_DIR.rglob("*.py"):
        if "migrations" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        parents = {
            child: parent
            for parent in ast.walk(tree)
            for child in ast.iter_child_nodes(parent)
        }
        relative = path.relative_to(APPS_DIR).as_posix()
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                functions[(relative, _function_name(node, parents))] = node
            if _archive_style(node, parents):
                sites.append(
                    Site(relative, _function_name(node, parents), node.lineno)
                )
    return sites, functions


def _consults_servability(function):
    return any(
        isinstance(node, ast.Call) and _call_name(node) in SERVABILITY_CALLS
        for node in ast.walk(function)
    )


@pytest.mark.parametrize("source, seen", [
    ("rows.filter(makerspace__archived_at__isnull=True)", True),
    ("Q(makerspace__archived_at__isnull=True) | other", True),
    ("Row(archived_at=None)", False)])
def test_the_guard_reads_conditions_wherever_they_are_written(source, seen):
    tree = ast.parse(source)
    parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
    assert any(_archive_style(node, parents) for node in ast.walk(tree)) is seen


def test_every_archived_style_site_participates_in_tenant_servability():
    sites, functions = _sites()
    uncovered = {
        (site.path, site.function)
        for site in sites
        if (site.path, site.function) not in EXEMPTIONS
        and not _consults_servability(functions[(site.path, site.function)])
    }
    assert not uncovered, (
        "Archived-style tenant exclusions must call the canonical servability policy "
        f"or be documented as recovery/import exemptions: {sorted(uncovered)}"
    )

    discovered_exemptions = {
        (site.path, site.function)
        for site in sites
        if (site.path, site.function) in EXEMPTIONS
    }
    assert discovered_exemptions == EXEMPTIONS, (
        "Stale tenant-servability exemptions must be removed: "
        f"{sorted(EXEMPTIONS - discovered_exemptions)}"
    )


def test_legacy_archived_helpers_delegate_to_unservable_policy():
    _, functions = _sites()
    helper = functions[("accounts/rbac.py", "archived_makerspace_ids")]
    assert any(
        isinstance(node, ast.Call) and _call_name(node) == "unservable_makerspace_ids"
        for node in ast.walk(helper)
    )
    subtractor = functions[("accounts/rbac.py", "_exclude_archived_ids")]
    assert any(
        isinstance(node, ast.Call) and _call_name(node) == "archived_makerspace_ids"
        for node in ast.walk(subtractor)
    )
