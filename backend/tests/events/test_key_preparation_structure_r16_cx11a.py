"""Closed event preparation call graph plus ordering at every preparing boundary.

This inventory is intentionally explicit: adding any direct or wrapped preparation
entry requires reviewing standing/gates, rather than silently blessing a new site.
"""
import ast
import pytest
from tests.events.preparation_inventory_r16 import inventory, source, call_line, dotted

pytestmark = pytest.mark.area_events

from tests.events.preparation_expected_r18_a import EXPECTED as EXPECTED_A
from tests.events.preparation_expected_r18_b import EXPECTED as EXPECTED_B
from tests.events.preparation_expected_r18_c import EXPECTED as EXPECTED_C

EXPECTED = {**EXPECTED_A, **EXPECTED_B, **EXPECTED_C}
EXPECTED.update({
    'certificates.print_boundary.print_command': ('certificates.print_boundary.prepare_scope', 'credentials.boundary.event_command'),
    'certificates.print_workflow.create': ('certificates.print_boundary.prepare_scope', 'credentials.boundary.event_command', 'credentials.workflow.prepare_issue'),
})


from tests.events.preparation_expected_r37_cx11a import EXPECTED as EXPECTED_R37
EXPECTED.update(EXPECTED_R37)

# Final integration (decision 1109): the studio's recipient-values and preview routes and the previewed event save. Each was
# reviewed against the same rule as every other entry: the caller's event authority is required BEFORE any preparation
# (IssueRecipientValuesView: `event_authority.get_event`; EventCertificatePreviewView: `_event` then `require_design`;
# `sample_context` itself requires authority before `prepare_issuance`; `_prepared.prepared` runs after `_manageable_event`,
# `preflight` and `admit_capabilities`, pinned in ORDER below). Nothing here prepares without that standing.
EXPECTED.update({
    'certificates.issue_plan.recipient_values': ('certificates.issue_plan.sample_context',),
    'certificates.issue_views.IssueRecipientValuesView.post': ('certificates.issue_plan.recipient_values',),
    'services_certificate_templates.preview_context': ('certificates.issue_plan.sample_context',),
    'views_certificate_templates.EventCertificatePreviewView.post': ('services_certificate_templates.preview_context',),
    'views_admin_event_detail._prepared.prepared': ('credentials.preparation.prepare_event_credentials',),
    # Ticket-type waitlist (TICKET-WAITLIST): same shape, authority (`_ticket`), preflight, admission, then preparation.
    'views_ticketing_edit._prepared.prepared': ('credentials.preparation.prepare_event_credentials',),
    'contributions.sponsor_workflow.save_sponsor': ('programme.commands.execute_command',),
    'contributions.views_sponsor_management.SponsorDetailView.delete': ('contributions.sponsor_workflow.save_sponsor',),
    'contributions.views_sponsor_management.SponsorDetailView.patch': ('contributions.sponsor_workflow.save_sponsor',),
    'contributions.views_sponsor_management.SponsorListView.post': ('contributions.sponsor_workflow.save_sponsor',),
})


# Bulk printing records metadata at completion. The stage acknowledgement reader
# and the three preview handlers delegate to the reviewed command boundaries.
EXPECTED.pop("badge_prints.record_bulk")
EXPECTED.pop("id_cards_views.EventCardJobView.post")
EXPECTED.update({
    "hackathons.views_decisions.DecisionPreviewView.post": ("programme.commands.preview_command",),
    "judging.views_results.ResultsPreview.post": ("programme.commands.preview_command",),
    "mentoring.views_operations.AssignmentPreviewView.post": ("programme.commands.preview_command",),
    "programme.commands.preview_command": ("services_write_boundary.write_boundary",),
    "staged_forms.views_member.StageDraftView.post": (
        "staged_forms.transactions.command", "staged_forms.views_member.read_signup_draft",
    ),
    "staged_forms.views_member.read_signup_draft": ("staged_forms.transactions.command",),
})


# A requote is an event write: `_manageable_registration` checks the caller's authority in the view and
# `event_write` admits it before preparing (decision 2268). The certificate notification sources read
# through `subjects.require_read`, which checks standing first.
EXPECTED.update({
    'certificates.notifications.eligible': ('certificates.subjects.require_read',),
    'notification_sources.certificate_eligible': ('certificates.notifications.eligible',),
    'services_requote.requote_registration': ('services_write_boundary.event_write',),
    'views_registration_requote.EventRegistrationRequoteView.post': ('services_requote.requote_registration',),
})


# A member's correction of their own answers: `preflight` checks the row is theirs before anything is prepared,
# and the same write boundary as the staff edit admits it (api-contract-r2 F3).
EXPECTED.update({
    'services_registration_own.edit_own_registration_answers': (
        'services_registration_preparation.ordinary_form', 'services_write_boundary.event_write'),
    'views_registration_own_answers.MemberEventRegistrationAnswersView.patch': (
        'services_registration_own.edit_own_registration_answers',),
})


# A ticket offer whose mail was never sent goes again, from the maintenance sweep and without a caller. `run_admitted`
# admits the read of the event before `_replace` reads the stored address; `_replace` prepares and creates no key. It
# locks the space, then the offer, and asks the checks of the acceptance before `send_offer` reads the address.
EXPECTED.update({
    'transfer_resend._replace': ('transfers.send_offer',),
    'transfer_resend.resend_unsent_offers': ('transfer_resend._replace',),
})


def test_a_resent_ticket_offer_is_replaced_only_inside_its_admission():
    node = source("transfer_resend.py", "resend_unsent_offers")
    admitted = next(child for child in ast.walk(node) if isinstance(child, ast.Call) and dotted(child.func) == "run_admitted")
    inside = [child for child in ast.walk(admitted) if isinstance(child, ast.Call) and dotted(child.func) == "_replace"]
    every = [child for child in ast.walk(node) if isinstance(child, ast.Call) and dotted(child.func) == "_replace"]
    assert inside == every and len(every) == 1


def test_no_unreviewed_key_preparation_entrypoints_or_wrappers():
    assert inventory() == EXPECTED


# Every direct preparing boundary has a read-only check before its first key
# call. Helpers without caller identity are closed over by EXPECTED above.
ORDER = (
    ("submissions/asset_workflow.py", "asset_command", "asset_standing", "locked"),
    ("submissions/api_assets.py", "owned_asset", "asset_standing", "locked"),
    ("submissions/api_assets.py", "resume_upload", "asset_standing", "locked"),
    ("submissions/boundary_runtime.py", "locked", "preflight", "prepare_documents"),
    ("submissions/boundary_runtime.py", "preflight", "participant_standing", "require_switches"),
    ("submissions/boundary_runtime.py", "preflight", "require_switches", "require_team_eligible"),
    ("services_write_boundary.py", "run", "preflight", "write_boundary"),
    ("services_write_boundary.py", "write_boundary", "admit_capabilities", "prepare_tenants"),
    ("services_write_boundary.py", "write_boundary", "admit_capabilities", "prepare_event_credentials"),
    ("services_capabilities.py", "admit_capabilities", "get", "admit_declared"),
    ("services_capability_rules.py", "admit_declared", "revalidate", "require_module"),
    ("website_preparation.py", "wrapped", "_fresh_actor", "prepare_tenants"),
    ("website_preparation.py", "wrapped", "require_feature", "prepare_tenants"),
    ("clone_preparation.py", "prepare", "require_tenant", "prepare_tenants"),
    ("certificates/preparation.py", "prepare_issuance", "require_module", "get_or_create_active_dek"),
    ("certificates/preparation.py", "prepare_issuance", "append", "get_or_create_active_dek"),
    ("certificates/batches.py", "run_chunk", "get_event", "prepare_issuance"),
    ("certificates/template_commands.py", "save_command", "require_feature", "event_command"),
    ("certificates/library.py", "copy_to_event", "require_feature", "event_command"),
    ("credentials/boundary.py", "event_command", "get_event", "write_boundary"),
    ("credentials/workflow.py", "command", "get_event", "prepare_issue"),
    ("certificates/print_workflow.py", "create", "get_event", "prepare_issue"),
    ("certificates/print_boundary.py", "print_command", "admit_capabilities", "prepare_scope"),
    ("services_registration_preparation.py", "wrapped", "preflight", "prepare"),
    ("programme/prepared_forms.py", "prepare", "require_member", "prepare_saved_detail_intent"),
    ("programme/prepared_forms.py", "prepare", "require_module", "prepare_saved_detail_intent"),
    ("programme/commands.py", "execute_command", "authorize", "write_boundary"),
    ("judging/prize_claims.py", "_member_mutation", "gate", "claim_key"),
    ("judging/prize_claims.py", "_finance_mutation", "gate", "prepare_tenants"),
    ("submissions/integrity_jobs.py", "run_check", "preflight", "prepare_documents"),
    ("submissions/integrity_jobs.py", "run_check", "require_feature", "prepare_documents"),
    ("submissions/stage_integrity.py", "sweep_after_deadline", "require_feature", "prepare_documents"),
    ("staged_forms/transactions.py", "command", "require_module", "prepared_keys"),
    ("staged_forms/tasks.py", "reconcile_event", "require_module", "prepared_keys"),
    ("staged_forms/upload_jobs.py", "locked_asset", "require_active_principal", "prepared_keys"),
    ("staged_forms/upload_jobs.py", "locked_asset", "require_module", "prepared_keys"),
    ("staged_forms/response_workflow.py", "prepare", "require_active_principal", "prepare_saved_detail_intent"),
    ("staged_forms/response_workflow.py", "prepare", "require_module", "prepare_saved_detail_intent"),
    ("equipment_window.py", "plan_for_participants", "planning_event", "prepare_tenant_key"),
    ("views_admin_event_detail.py", "_prepared", "preflight", "prepare_event_credentials"),
    ("views_admin_event_detail.py", "_prepared", "admit_capabilities", "prepare_event_credentials"),
    ("views_ticketing_edit.py", "_prepared", "preflight", "prepare_event_credentials"),
    ("views_ticketing_edit.py", "_prepared", "admit_capabilities", "prepare_event_credentials"),
    ("certificates/issue_plan.py", "sample_context", "require", "prepare_issuance"),
    ("services_certificate_templates.py", "preview_context", "require_design", "sample_context"),
    ("services_feedback.py", "submit_identified_feedback", "require_active_member", "prepare_issuance"),
    ("services_feedback.py", "submit_identified_feedback", "require_module", "prepare_issuance"),
    ("submissions/resume_copy.py", "copy_from_saved", "locked", "prepare_saved"),
    ("inline_forms.py", "prepare", "require_preparation_gates", "prepare_inline"),
    ("hackathons/admission_workflow.py", "save_application", "require_preparation_gates", "prepare"),
    ("contributions/role_workflow.py", "apply", "require_role_audience", "prepare"),
    ("contributions/role_workflow.py", "edit", "require_role_audience", "prepare"),
    ("transfer_resend.py", "_replace", "lock_audited_rows", "send_offer"),
    ("transfer_resend.py", "_replace", "_acceptable", "send_offer"),
)


@pytest.mark.parametrize("relative,function,before,after", ORDER)
def test_standing_and_gates_precede_independent_preparation(relative, function, before, after):
    node = source(relative, function)
    assert call_line(node, before) < call_line(node, after)


def assert_credential_admission(node):
    boundary = next(child for child in ast.walk(node) if isinstance(child, ast.Call)
                    and dotted(child.func) == "write_boundary")
    assert {keyword.arg: ast.unparse(keyword.value) for keyword in boundary.keywords}["revalidate"] == "revalidate"
    locked = next(child for child in node.body if isinstance(child, ast.With)
                  and any(item.context_expr is boundary for item in child.items))
    assert call_line(locked, "require_module_locked") < call_line(locked, "revalidate") < call_line(locked, "require")
    callback = next(child for child in node.body if isinstance(child, ast.FunctionDef) and child.name == "revalidate")
    permission = next(child for child in ast.walk(callback) if isinstance(child, ast.Call)
                      and dotted(child.func) == "event_authority.require")
    assert ast.unparse(permission) == "event_authority.require(fresh_actor(actor), fresh, permission)"
    # Inside the admission the caller's own live revalidation (its feature switch) runs first, then the actor's
    # authority is re-required on the fresh actor and event (the surface's switch answers before standing, 448/673).
    # Both must exist and run in that order: dropping either, or putting the authority before the switch, is a change.
    assert call_line(callback, "source_revalidate") < call_line(callback, "require")
    assert any(isinstance(child, ast.Assign) and ast.unparse(child) == "source_revalidate = revalidate"
               for child in node.body)


def test_credential_boundary_propagates_live_admission_and_retains_locked_revalidation():
    assert_credential_admission(source("credentials/boundary.py", "event_command"))
    node = source("services_capabilities.py", "admit_capabilities")
    fresh = next(child for child in ast.walk(node) if isinstance(child, ast.Assign)
                 and any(isinstance(target, ast.Name) and target.id == "target" for target in child.targets))
    assert ast.unparse(fresh.value) == "type(target).objects.select_related('makerspace').get(pk=target.pk)"
    assert fresh.lineno < call_line(node, "admit_declared")
    admission = source("services_capability_rules.py", "admit_declared")
    assert ast.unparse(next(child for child in ast.walk(admission) if isinstance(child, ast.Call)
                           and dotted(child.func) == "revalidate").args[0]) == "target"


@pytest.mark.parametrize("relative,function", [
    ("submissions/asset_workflow.py", "initialize_asset"),
    ("submissions/moderation.py", "triage"),
    ("submissions/moderation.py", "reinstate"),
])
def test_submission_callers_delegate_preparation_to_the_authorizing_boundary(relative, function):
    node = source(relative, function)
    calls = {dotted(child.func).split(".")[-1] for child in ast.walk(node) if isinstance(child, ast.Call)}
    assert "locked" in calls
    assert not calls & {"prepare_documents", "prepare_tenants", "get_or_create_active_dek", "prepare_account_key"}


# Inventory alone cannot distinguish gated branches within the same wrapper.
# Each case also has a production-boundary cold/no-key behavioural proof.
BRANCH_GATES = (
    ("combined_publication", "services_lifecycle", "publish", "events.website"),
    ("offline_sync", "services_checkin", "mark_attended_with_event", "events.offline_checkin"),
    ("venue_station", "services_checkin", "mark_attended_with_event", "events.offline_checkin"),
    ("short_link_create", "short_links", "create", "events.short_links"),
    ("short_link_regenerate", "short_links", "regenerate", "events.short_links"),
)


@pytest.mark.parametrize("branch,module,function,feature", BRANCH_GATES,
                         ids=[case[0] for case in BRANCH_GATES])
def test_each_conditional_preparing_branch_has_its_own_gate(branch, module, function, feature):
    assert "services_write_boundary.event_write" in EXPECTED[module + "." + function]
    preflight = source("services_preflight.py", "preflight")
    candidates = [node for node in ast.walk(preflight) if isinstance(node, ast.If)
                  and f"module == '{module}'" in ast.unparse(node.test)]
    gates = [node for node in candidates if any(isinstance(call, ast.Call)
             and dotted(call.func) == "require_feature"
             and len(call.args) == 2 and isinstance(call.args[1], ast.Constant)
             and call.args[1].value == feature for call in ast.walk(node))]
    assert gates, f"{branch}: missing {feature} preflight gate"
    gate = gates[0]
    assert call_line(preflight, "require_module") < gate.lineno
    if branch == "combined_publication":
        assert "name == 'publish'" in ast.unparse(gate.test)
        assert "values.get('publish_website')" in ast.unparse(gate.test)
        locked = source("services_lifecycle.py", "publish")
        assert call_line(locked, "require_feature") < call_line(locked, "save")
    elif module == "services_checkin":
        assert any(isinstance(node, ast.If) and ast.unparse(node.test) == "values.get('source') in FEATURE_SOURCES"
                   for node in ast.walk(gate))
        from tests.events.preparation_inventory_r16 import EVENTS
        tree = ast.parse((EVENTS / "services_checkin.py").read_text(encoding="utf-8-sig"))
        sources = next(node.value for node in tree.body if isinstance(node, ast.Assign)
                       and any(isinstance(target, ast.Name) and target.id == "FEATURE_SOURCES" for target in node.targets))
        assert {dotted(value).rsplit(".", 1)[-1] for value in sources.elts} == {"OFFLINE_SYNC", "VENUE_STATION"}
    else:
        locked = source("short_links.py", "_require")
        assert call_line(locked, "require") < call_line(locked, "require_feature")
        command = source("short_links.py", function)
        assert call_line(command, "_locked") < call_line(command, "_require") < call_line(command, "_insert")


def test_pass_purchase_gate_does_not_cover_paid_settlement():
    node = source("services_preflight.py", "preflight")
    branch = next(child for child in ast.walk(node) if isinstance(child, ast.If)
                  and "module == 'passes'" in ast.unparse(child.test))
    assert ast.unparse(branch.test) == "module == 'passes' and name == 'place_pass_order'"
    assert call_line(branch, "_require_feature") > branch.lineno


def test_transfer_recipient_prerequisites_follow_standing_and_owning_gates():
    node = source("services_preflight.py", "preflight")
    branch = next(child for child in ast.walk(node) if isinstance(child, ast.If)
                  and ast.unparse(child.test) == "module in {'transfers', 'orders_type_change'} and name != 'cancel_transfer'")
    assert call_line(branch, "require_transfers") < call_line(branch, "require_registration_access")
    recipient = next(child for child in ast.walk(branch) if isinstance(child, ast.If) and child is not branch)
    assert ast.unparse(recipient.test) == "module == 'transfers' and name == '_accept'"


@pytest.mark.parametrize("relative,function", [
    ("submissions/integrity_jobs.py", "run_check"),
    ("submissions/stage_integrity.py", "sweep_after_deadline"),
])
def test_integrity_rechecks_live_gates_after_io_and_under_persistence_locks(relative, function):
    node = source(relative, function)
    calls = [child for child in ast.walk(node) if isinstance(child, ast.Call)]
    io = min(child.lineno for child in calls if dotted(child.func) in {"_evidence", "check_after"})
    prepare = call_line(node, "prepare_documents")
    gates = sorted(child.lineno for child in calls if dotted(child.func) == "integrity_event")
    assert any(io < line < prepare for line in gates)
    assert any(prepare < line < call_line(node, "save") for line in gates)


# These wrappers forward the source caller's declaration; every other source
# boundary must supply its literal table key. No default is accepted by the census.
FORWARDED_DECLARATIONS = {
    ("services_write_boundary.py", "run"), ("credentials/boundary.py", "event_command"),
    ("judging/boundary.py", "mutation"), ("contributions/commands.py", "run"),
    ("hackathons/admission_transactions.py", "command"), ("programme/commands.py", "execute_command"),
    ("services_write_boundary.py", "read_boundary"), ("orders_attendees.py", "_buyer_boundary"),
    # Fix pass 40: the canonical write boundary forwards its caller's declared command
    # into the shared admission (it never supplies a default of its own).
    ("services_write_boundary.py", "write_boundary"),
    ("services_checkin_sync.py", "synchronize"),
}


def _declared_capabilities():
    from tests.events.preparation_inventory_r16 import EVENTS
    tree = ast.parse((EVENTS / "services_capabilities.py").read_text(encoding="utf-8-sig"))
    return ast.literal_eval(next(node.value for node in tree.body if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "COMMAND_CAPABILITIES" for target in node.targets)))


def test_every_source_boundary_and_decorator_declares_a_registered_command():
    from tests.events.preparation_inventory_r16 import boundary_declarations, preparation_admission_failures
    declared = _declared_capabilities()
    used = {"direct", *[relative.removesuffix(".py").replace("/", ".") + "." + function
                       for relative, function in FORWARDED_DECLARATIONS
                       if relative not in {"services_write_boundary.py", "orders_attendees.py"}]}
    for relative, function, boundary, value, line in boundary_declarations():
        assert value is not None, (relative, function, boundary, line, "missing command declaration")
        if isinstance(value, ast.Constant):
            assert value.value in declared, (relative, function, line, value.value)
            used.add(value.value)
        else:
            assert (relative, function) in FORWARDED_DECLARATIONS, (relative, function, line, ast.unparse(value))
            node = source(relative, function)
            if (relative, function) == ("services_checkin_sync.py", "synchronize"):
                assert any(isinstance(child, ast.Assign)
                           and [ast.unparse(target) for target in child.targets] == ["command"]
                           and isinstance(child.value, ast.Constant)
                           and child.value.value == "services_checkin_sync.synchronize"
                           for child in node.body)
            expected_call = "admit_capabilities" if boundary.endswith("admit_capabilities") else "write_boundary"
            assert any(isinstance(call, ast.Call) and dotted(call.func) == expected_call
                       for call in ast.walk(node))
    assert set(declared) == used, ("stale or unenumerated command dependencies", sorted(set(declared) - used))
    assert preparation_admission_failures(declared) == []


@pytest.mark.parametrize("body", ["with write_boundary(event): pass",
                                  "with write_boundary(event, command='unregistered'): pass"])
def test_boundary_census_detects_new_preparing_commands_without_review(body):
    from tests.events.preparation_inventory_r16 import boundary_declarations
    source_text = "from apps.events.services_write_boundary import write_boundary\ndef unreviewed(event):\n    " + body
    sites = [site for site in boundary_declarations({"_unreviewed.py": source_text}) if site[0] == "_unreviewed.py"]
    assert len(sites) == 1
    value = sites[0][3]
    assert value is None or value.value not in _declared_capabilities()


def test_common_admission_runs_before_every_preparation_and_again_under_locks():
    boundary = source("services_write_boundary.py", "write_boundary")
    admissions = sorted(child.lineno for child in ast.walk(boundary) if isinstance(child, ast.Call)
                        and dotted(child.func) == "admit_capabilities")
    assert len(admissions) == 2
    assert admissions[0] < call_line(boundary, "prepare_tenants") < admissions[1]
    assert admissions[0] < call_line(boundary, "prepare_event_credentials") < admissions[1]
    rules = source("services_capability_rules.py", "admit_declared")
    # Callback-dependent capabilities cannot silently omit live admission.
    assert any(isinstance(child, ast.Raise) and "complete live revalidation" in ast.unparse(child)
               for child in ast.walk(rules))
