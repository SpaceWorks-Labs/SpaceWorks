"""D03 reviewed sites added by line-spaces-03-r2 (O5, at-most-once announcement mail)."""

EXEMPTIONS = {
    'apps/space_controls/announcement_claims.py::claim::save#1': ('a166e9d5fef3fde6de67499f30825772481a20df0ce7d09b5fdc162bfd597fe2', 'The claim rows are locked with select_for_update under the caller-held announcement row lock; the reset of a failed claim writes constants and is serialised with every other claim writer'),
    'apps/space_controls/announcement_claims.py::stuck::save#1': ('b77b478a1e5ad250016c574d6c4cd3712147c1ce1a0bee21bffa85a05a9f4ed9', 'Claim rows are locked with select_for_update under the caller-held announcement row lock; setting retried and a new claimed_at happens once per stuck claim'),
    'apps/space_controls/announcement_claims.py::stuck::save#2': ('b77b478a1e5ad250016c574d6c4cd3712147c1ce1a0bee21bffa85a05a9f4ed9', 'Claim rows are locked with select_for_update under the caller-held announcement row lock; giving up writes the constant failed result once'),
    'apps/space_controls/announcement_claims.py::mark::update#1': ('55a18eb4bfe6f0888676185e18a5d2a1da19076ad990d0a3215843e3d3978b62', 'Single conditional UPDATE guarded by sent_at IS NULL, so only the first outcome for a claim is recorded; idempotent under retries'),
    'apps/space_controls/announcement_claims.py::write_back::update#1': ('08684bec6e82da83922badbd13587f9166b584bc94bc17a97dcba6899e23173e', 'Runs inside _record_deliveries under the announcement row lock; stores the settled outbox status on one claim by pk, idempotent'),
}
