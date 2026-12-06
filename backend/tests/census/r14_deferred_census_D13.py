"""Round 14: (case, key) pairs written unrun in rounds 11-13 that RED on their first run (log ag-d13r14-3) and were not repaired.

Each stays an open named gap (`discovery_gaps` / `named_gaps` list the reader again), never a credited proof: all_cases()
drops the pair, so `r14_proofs()` does not cite it. The reason says what the run showed.
"""
DEFERRED = {
    ('induction', 'events'):
        'run 3: the on phase answered the switch-off value; the stand-in subject does not reach the gated branch',
    ('planned_shortages', 'staff_admin'):
        'run 3: red on first run (E               AssertionError); needs a case rework',
    ('r16_borrowing_history', 'feature:loans.enabled'):
        'run 3: the typed refusal of an earlier guard line answers first, so this switch line never executes in the off phase (needs a world where only this operand differs)',
    ('r16_derived_payload', 'events'):
        'run 3: the typed refusal of an earlier guard line answers first, so this switch line never executes in the off phase (needs a world where only this operand differs)',
    ('r16_loan_member_space', 'feature:loans.enabled'):
        'run 3: the typed refusal of an earlier guard line answers first, so this switch line never executes in the off phase (needs a world where only this operand differs)',
    ('r16_locked_membership', 'member_accounts'):
        'run 3: off phase still reached the body; an earlier line or dependent-feature refusal answers first',
    ('r16_signed_download', 'member_accounts'):
        'run 3: off phase still reached the body; an earlier line or dependent-feature refusal answers first',
    ('r16_source_available', 'request_workflow'):
        'run 3: the typed refusal of an earlier guard line answers first, so this switch line never executes in the off phase (needs a world where only this operand differs)',
    ('r16_sponsor_present', 'presence'):
        'run 3: red on first run (E           apps.presence.policy.PresenceError: {"code": ErrorDetail(string="acc); needs a case rework',
    ('r16_stripe_onboard', 'payments'):
        'run 3: the typed refusal of an earlier guard line answers first, so this switch line never executes in the off phase (needs a world where only this operand differs)',
    ('r16_subject_create', 'member_accounts'):
        'run 3: off phase still reached the body; an earlier line or dependent-feature refusal answers first',
    ('r16_subject_makerspace', 'member_accounts'):
        'run 3: off phase still reached the body; an earlier line or dependent-feature refusal answers first',
    ('r17_authorized_loans', 'feature:loans.enabled'):
        'run 3: red on first run (E           apps.makerspaces.guards.SurfaceOff: request_workflow is turned off f); needs a case rework',
    ('r17_booking_picker', 'feature:loans.enabled'):
        'run 3: the typed refusal of an earlier guard line answers first, so this switch line never executes in the off phase (needs a world where only this operand differs)',
    ('r17_bookings_authorize', 'email'):
        'run 3: off phase still reached the body; an earlier line or dependent-feature refusal answers first',
    ('r17_bookings_authorize', 'notifications'):
        'run 3: off phase still reached the body; an earlier line or dependent-feature refusal answers first',
    ('r17_calendar_maintenance', 'feature:machines.maintenance'):
        'run 3: the on phase answered the switch-off value; the stand-in subject does not reach the gated branch',
    ('r17_calendar_maintenance', 'feature:maintenance.calendar_feed'):
        'run 3: the on phase answered the switch-off value; the stand-in subject does not reach the gated branch',
    ('r17_event_loans', 'request_workflow'):
        'run 3: the typed refusal of an earlier guard line answers first, so this switch line never executes in the off phase (needs a world where only this operand differs)',
    ('r17_events_authorize', 'email'):
        'run 3: off phase still reached the body; an earlier line or dependent-feature refusal answers first',
    ('r17_events_authorize', 'notifications'):
        'run 3: off phase still reached the body; an earlier line or dependent-feature refusal answers first',
    ('r17_functional_links', 'feature:loans.enabled'):
        'run 3: the typed refusal of an earlier guard line answers first, so this switch line never executes in the off phase (needs a world where only this operand differs)',
    ('r17_included_hours', 'bookings'):
        'run 3: the on phase answered the switch-off value; the stand-in subject does not reach the gated branch',
    ('r17_kit_workflow', 'feature:loans.enabled'):
        'run 3: the typed refusal of an earlier guard line answers first, so this switch line never executes in the off phase (needs a world where only this operand differs)',
    ('r17_linked_use', 'staff_admin'):
        'run 3: red on first run (E               AssertionError); needs a case rework',
    ('r17_linked_use_locked', 'staff_admin'):
        'run 3: red on first run (E               AssertionError); needs a case rework',
    ('r17_loan_event', 'events'):
        'run 3: the on phase answered the switch-off value; the stand-in subject does not reach the gated branch',
    ('r17_plan_archive', 'membership'):
        'run 3: the typed refusal of an earlier guard line answers first, so this switch line never executes in the off phase (needs a world where only this operand differs)',
    ('r17_public_catalogue', 'feature:loans.enabled'):
        'run 3: the typed refusal of an earlier guard line answers first, so this switch line never executes in the off phase (needs a world where only this operand differs)',
    ('r17_request_actor', 'feature:loans.enabled'):
        'run 3: the typed refusal of an earlier guard line answers first, so this switch line never executes in the off phase (needs a world where only this operand differs)',
    ('r17_segment_members', 'machines'):
        'run 3: the on phase answered the switch-off value; the stand-in subject does not reach the gated branch',
    ('r18_asset_view', 'staff_admin'):
        'run 3: red on first run (E               AssertionError); needs a case rework',
    ('r18_card_issue', 'membership'):
        'run 3: the typed refusal of an earlier guard line answers first, so this switch line never executes in the off phase (needs a world where only this operand differs)',
    ('r18_equipment_gates', 'feature:loans.enabled'):
        'run 3: the typed refusal of an earlier guard line answers first, so this switch line never executes in the off phase (needs a world where only this operand differs)',
    ('r18_equipment_public', 'public_inventory'):
        'run 3: red on first run (E           apps.makerspaces.guards.SurfaceOff: request_workflow is turned off f); needs a case rework',
    ('r18_member_receipt', 'feature:finance.donations'):
        'run 3: the on phase answered the switch-off value; the stand-in subject does not reach the gated branch',
    ('r18_picker', 'feature:loans.enabled'):
        'run 3: the typed refusal of an earlier guard line answers first, so this switch line never executes in the off phase (needs a world where only this operand differs)',
    ('r18_planning_event', 'feature:loans.enabled'):
        'run 3: the typed refusal of an earlier guard line answers first, so this switch line never executes in the off phase (needs a world where only this operand differs)',
    ('r18_preauthorize_staff_booking', 'bookings'):
        'final integration: the in-branch read (l136) runs only while `can` is False, so the on phase never executes it; proved by tests/separability/test_preauthorize_staff_switch_final.py (r25_na_e)',
    ('r18_preauthorize_staff_event', 'events'):
        'final integration: the in-branch read (l125) runs only while `can` is False, so the on phase never executes it; proved by tests/separability/test_preauthorize_staff_switch_final.py (r25_na_e)',
    ('r18_registration_access', 'member_accounts'):
        'run 3: the typed refusal of an earlier guard line answers first, so this switch line never executes in the off phase (needs a world where only this operand differs)',
    ('r18_staff_desk', 'feature:loans.enabled'):
        'run 3: the typed refusal of an earlier guard line answers first, so this switch line never executes in the off phase (needs a world where only this operand differs)',
    ('r18_update_consumable', 'feature:inventory.consumables'):
        'run 3: off phase still reached the body; an earlier line or dependent-feature refusal answers first',
    ('r18_venue', 'events'):
        'run 3: the typed refusal of an earlier guard line answers first, so this switch line never executes in the off phase (needs a world where only this operand differs)',
    ('r18_warranty_asset', 'staff_admin'):
        'run 3: red on first run (E               AssertionError); needs a case rework',
    ('r18_warranty_machine', 'machine_service'):
        'run 3: the on phase answered the switch-off value; the stand-in subject does not reach the gated branch',
    ('r18_withdraw', 'feature:loans.enabled'):
        'run 3: the typed refusal of an earlier guard line answers first, so this switch line never executes in the off phase (needs a world where only this operand differs)',
    ('r16_reminder_source_enabled', 'feature:inventory.maintenance_reminders'):
        'run 5 (ag-d13r15-1): the on phase still answered False for this parentless feature; the world does not satisfy whatever else the source needs (needs a diagnostic of enabled_features after world())',
    ('r19_calendar_maintenance', 'feature:machines.maintenance'):
        'run 5 (ag-d13r15-1): red after the restore phase (refused, expected reached); the feature closure is not fully re-enabled after the off/on cycle',
}
