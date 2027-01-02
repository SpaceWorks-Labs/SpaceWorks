"""Find a missing export declaration before a release, not in the middle of an export.

An export refuses when its reference registry is incomplete (decision 2214). The cheap half
runs with every system check, so ``migrate`` at start-up runs it too. Reading every source file
for audit calls takes many seconds, so that half is a deployment check: CI and the checkpoint run
``python manage.py check --deploy --tag tenant_export``.
"""

from django.core.checks import Error, register

TAG = "tenant_export"


@register(TAG)
def check_export_reference_registry(app_configs=None, **kwargs):
    from . import reference_guards as guards

    return _errors("tenant_migration.E014", (
        guards.validate_audit_target_references, guards.validate_discriminator_references,
        guards.validate_raw_scalar_references, guards.validate_omitted_target_relations,
        guards.validate_payment_subject_references, guards.validate_notification_url_routes,
    ))


@register(TAG, deploy=True)
def check_export_audit_declarations(app_configs=None, **kwargs):
    from .audit_reference_guards import validate_audit_meta_references

    return _errors("tenant_migration.E015", (validate_audit_meta_references,))


def _errors(check_id, validators):
    from .reference_guards import ReferenceRegistryError

    errors = []
    for validate in validators:
        try:
            validate()
        except ReferenceRegistryError as exc:
            errors.append(Error(
                f"A space cannot be exported: {exc}",
                hint="Declare the reference in apps/tenant_migration (audit_references*.py for audit ids).",
                id=check_id,
            ))
    return errors
