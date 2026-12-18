"""AUDIT-ONLY module-rule families for the join/completeness lanes (INTEGRATE-2, decisions 970-984).

Each writer below changes state and is audited; nobody else is told by it (module rules M1-M6, decision 620). A rule is
(id, regex over ``path::qualname``, reason, module-rule id). They are consulted before the generic app rules.
"""
from tests.census.families_module_rules_census_D15 import M1, M2, M3, M5, rule

RULES = (
    rule("join-account-photo", r"^apps/accounts/profile_photo_storage\.py::(finalize|remove)$", M2),
    rule("join-queue-reads", r"^apps/(event_reimbursements/queue_filters\.py::filtered|events/contributions/role_queue\.py::filtered"
         r"|events/hackathons/application_queue\.py::state_counts|operations/requests_hub/listing\.py::HubParams\.__init__)$", M3),
    rule("join-accounting-export-read", r"^apps/payments/views_accounting_export\.py::AccountingJournalExportView\.get$", M3),
    rule("join-quiz-config", r"^apps/forms_quiz/services_quiz\.py::(create_quiz|update_quiz|set_archived)$", M1),
    rule("join-quiz-attempts", r"^apps/forms_quiz/services_attempts\.py::(submit_attempt|grade_attempt)$"
         r"|^apps/forms_schema/quiz\.py::(grade|apply_manual_scores)$", M5),
    rule("join-groupings-config", r"^apps/groupings/(assign|services|smart_services|eligibility_services)\.py::", M1),
)
