"""Exact unresolved-expression reasons. These are obligations, never exemptions.

The template source, declared event capabilities, and scheduled-report feature are derived from their source registries.
New unresolved reads need an exact reason or a source resolver before the gap files regenerate."""
EXPRESSION_REASONS = {
    ('apps/procurement/auto_drafts.py', 'sweep_auto_drafts', 148, 'feature', 'key'):
        'key iterates the two literal capability constants INVENTORY_TOBUY and MACHINES_TOBUY from '
        'makerspaces.folded_capabilities in the variants tuple above it (decision 1683).',
}
