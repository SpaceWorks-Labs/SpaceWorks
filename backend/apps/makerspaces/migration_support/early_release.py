"""Repair applied pre-1.0 source migrations before their dependents run."""

from django.db import connections, router, transaction
from django.db.migrations.recorder import MigrationRecorder
from django.utils.translation import gettext

from apps.makerspaces.migration_support.fixed_roles_audit import record

from .early_release_access import repair_conversion
from .early_release_schema import repair_grants, repair_profiles


PROFILE = ("makerspaces", "0152_account_profile")
GRANTS = ("machines", "0039_machine_access_grants")
CONVERSION = ("machines", "0040_certifications_to_access_grants")
REPORT_PREFIX = "SpaceWorks pre-1.0 repair: "


def repair_before_migrate(sender, *, apps, using, plan=None, stdout=None, **kwargs):
    db = connections[using]
    if db.vendor != "postgresql" or any(backwards for _, backwards in (plan or ())):
        return
    recorder = MigrationRecorder(db)
    if not recorder.has_table():
        return

    with transaction.atomic(using=using), db.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", ["spaceworks-pre-1.0-repair"])
        applied = {(app, name): applied_at for app, name, applied_at in recorder.migration_qs.filter(
            app__in=("makerspaces", "machines"), name__in=(PROFILE[1], GRANTS[1], CONVERSION[1]),
        ).values_list("app", "name", "applied")}
        profiles = PROFILE in applied and router.allow_migrate(using, "makerspaces", model_name="accountprofile")
        grants = GRANTS in applied and router.allow_migrate(using, "machines", model_name="machineaccessgrant")
        if not (profiles or grants):
            return

        tables = set(db.introspection.table_names(cursor))
        schema_changes = []
        with db.schema_editor(atomic=False) as editor:
            if profiles:
                repair_profiles(editor, apps, tables, schema_changes)
            if grants:
                repair_grants(editor, apps, tables, schema_changes)
        conversions = {}
        if grants and CONVERSION in applied:
            conversions = repair_conversion(apps, using, applied[CONVERSION], schema_changes)
        if not (schema_changes or conversions):
            return

        models = {label: apps.get_model(label) for label in ("audit.AuditLog", "audit.AuditMacKey")}
        reports = []
        if schema_changes:
            record(None, "deployment.early_release_schema_repaired", "", "", models=models, alias=using,
                   meta={"schema_objects": schema_changes})
            reports.append(gettext("Restored database schema objects {objects}.").format(
                objects=", ".join(schema_changes),
            ))
        for space_id, counts in sorted(conversions.items()):
            created, corrected = counts["grants_created"], counts["grant_expiries_corrected"]
            record(space_id, "machine_access.early_release_conversion_repaired", "", "", models=models,
                   alias=using, meta={"grants_created": created, "grant_expiries_corrected": corrected})
            reports.append(gettext("Makerspace {space_id} gained {created} converted grants and had "
                                   "{corrected} grant expiries corrected.").format(
                space_id=space_id, created=created, corrected=corrected,
            ))

        def report():
            for message in reports:
                line = REPORT_PREFIX + message
                if stdout is not None:
                    stdout.write(line)
                else:
                    print(line, flush=True)

        transaction.on_commit(report, using=using)
