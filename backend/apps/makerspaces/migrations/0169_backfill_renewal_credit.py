from django.db import migrations, transaction
from django.db.models import CharField, Exists, OuterRef, Q
from django.db.models.functions import Cast


def backfill(apps, schema_editor):
    from apps.makerspaces.membership_renewal_credit import backfill_term

    using = schema_editor.connection.alias
    terms = apps.get_model("makerspaces", "MembershipTerm").objects.using(using)
    missed = apps.get_model("audit", "AuditLog").objects.using(using).filter(
        makerspace_id=OuterRef("membership__makerspace_id"), target_type="makerspaces.membershipterm",
        target_id=Cast(OuterRef("pk"), CharField()), action="membership.volunteer_credit_restore_unlinked",
    )
    candidates = terms.select_related("membership").filter(
        renewal_payment__isnull=True, next_term__isnull=True, renewal_credit_review_at__isnull=True,
    ).filter(Q(renewal_covered_at__isnull=False) | Exists(missed)).order_by("pk")
    for term_id, space_id in candidates.values_list("pk", "membership__makerspace_id").iterator(chunk_size=500):
        with transaction.atomic(using=using):
            term = terms.select_for_update(of=("self",)).select_related("membership__makerspace").filter(
                pk=term_id, membership__makerspace_id=space_id,
            ).first()
            if term is not None:
                backfill_term(term)


class Migration(migrations.Migration):
    atomic = False
    dependencies = [("makerspaces", "0168_renewal_credit_review"), ("audit", "0011_venue_fee_payment_index")]
    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
