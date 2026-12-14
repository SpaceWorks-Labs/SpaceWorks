"""Exact unresolved-expression reasons. These are obligations, never exemptions.

Round 19 resolved `require_template_source` l66 from source (`dynamic_templates_census_D13`). Round 23 (lane C) resolved
`admit_declared` l96 from source (`r25_c_dynamic_census_D13.admit_feature_keys`, tested by
`test_connections_census_D13_r25c_dynamic.py`), and decision 1683 lists the three reads the EP-14 lanes added. A new
unresolved read must be added here with an exact reason (or resolved from source) before the gap files regenerate."""
EXPRESSION_REASONS = {
    ('apps/events/services_capability_rules.py', 'admit_declared', 96, 'feature', 'feature'):
        'The @feature rule reads the key its capability rule declares; the declared keys are the literal set that '
        'r25_c_dynamic_census_D13.admit_feature_keys enumerates (decision 1683: obligation, re-resolve from source).',
    ('apps/operations/report_schedule_services.py', '_source_skip_reason', 147, 'feature', 'definition.required_feature'):
        'definition.required_feature is a literal on each registered report definition (report_definitions_*); a '
        'scheduled run skips while that switch is off, mirroring the on-demand report gate (decision 1683).',
    ('apps/procurement/auto_drafts.py', 'sweep_auto_drafts', 148, 'feature', 'key'):
        'key iterates the two literal capability constants INVENTORY_TOBUY and MACHINES_TOBUY from '
        'makerspaces.folded_capabilities in the variants tuple above it (decision 1683).',
}
