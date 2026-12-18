"""The member completes their details (decision 10): validate against the CURRENT form, store durably, audit keys.

The member sends the answers for the whole current form (the page pre-fills what is already stored), so the same
validator the join form uses runs unchanged -- required questions, conditions, option ids, sensitive types. Staff-only
questions are never shown or accepted. Only the member's own membership is ever reachable (`own_membership`).
"""
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.forms_schema.validation import validate_answers
from apps.makerspaces.membership_features import require_membership_feature_locked
from apps.makerspaces.models import MakerspaceMembership
from apps.member_answers import completeness, store


def save_details(user, membership, raw_answers):
    """Store the member's answers; returns the fresh `member_status`. Raises 400 when the form is not satisfied."""
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    with transaction.atomic():
        assert_write_allowed(membership.makerspace_id)
        require_membership_feature_locked(membership.makerspace_id, "member_answers")
        locked = get_object_or_404(
            MakerspaceMembership.objects.select_for_update(of=("self",)).select_related("makerspace"),
            pk=membership.pk, user=user, makerspace_id=membership.makerspace_id, status="active",
        )
        schema = completeness.member_status(locked)["schema"]
        if schema is None:
            raise ValidationError({"detail": gettext("Your makerspace has no details to complete.")})
        snapshot = validate_answers(schema, raw_answers, context="application") or {"answers": []}
        rows = [r for r in snapshot.get("answers", ()) if isinstance(r, dict) and r.get("id") is not None
                and "value" in r and r.get("type") not in store.NOT_STORED_TYPES]
        labels = {str(r["id"]): (str(r.get("label") or ""), str(r.get("type") or "")) for r in rows}
        store.record_answers(user, locked, {str(r["id"]): r["value"] for r in rows}, source="member",
                             via="member_details", labels=labels)
    return completeness.member_status(locked)
