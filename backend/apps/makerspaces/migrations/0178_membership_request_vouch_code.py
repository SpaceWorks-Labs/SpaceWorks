from django.db import migrations, models

from apps.core.repeatable_migrations import AddConstraintOnce, AddFieldOnce
from apps.makerspaces.vouch_codes import new_vouch_code

OPEN = ("requested", "invited", "awaiting_vouches", "awaiting_payment", "changes_requested",
        "accepted_awaiting_form", "held")


def backfill(apps, schema_editor):
    rows = apps.get_model("makerspaces", "MembershipRequest").objects.using(schema_editor.connection.alias)
    for pk in rows.filter(state__in=OPEN, vouch_code="").values_list("pk", flat=True).iterator():
        rows.filter(pk=pk).update(vouch_code=new_vouch_code())


class Migration(migrations.Migration):
    atomic = False  # every step may run twice: a stopped update runs all of them again

    dependencies = [("makerspaces", "0177_rollback_defaults")]

    operations = [
        AddFieldOnce("membershiprequest", "vouch_code",
                     models.CharField(blank=True, db_default="", default="", editable=False, max_length=8)),
        migrations.RunPython(backfill, migrations.RunPython.noop),
        AddConstraintOnce("membershiprequest", models.UniqueConstraint(
            condition=~models.Q(vouch_code=""), fields=("makerspace", "vouch_code"),
            name="uniq_membership_request_vouch_code")),
    ]
