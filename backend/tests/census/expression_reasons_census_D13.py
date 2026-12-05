"""Exact unresolved-expression reasons. These are obligations, never exemptions.

Round 19 resolved `require_template_source` l66 from source (`dynamic_templates_census_D13`). Round 23 (lane C) resolved
`admit_declared` l96 from source (`r25_c_dynamic_census_D13.admit_feature_keys`, tested by
`test_connections_census_D13_r25c_dynamic.py`), so no dynamic switch read is unresolved and this table is empty. A new
unresolved read must be added here with an exact reason (or resolved from source) before the gap files regenerate."""
EXPRESSION_REASONS = {}
