"""Decision 977: the "Who can use" policy rows.

One row is one rule for one AREA (booking, event, loan ...) of one space. `item_key` "" is the space DEFAULT for the
area; "room:12" / "machine_type:3" is a per-item OVERRIDE. No row at all means "behave exactly as before", which is
how an upgrade never makes anything more open or more closed. The rule is a closed JSON shape validated by
`eligibility_schema.validate`; it holds ids of plans, units, smart groups and organisations (remapped by the tenant
projection) and no personal data.
"""
from django.db import models


class EligibilityPolicy(models.Model):
    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.CASCADE,
                                   related_name="eligibility_policies")
    area = models.CharField(max_length=24)
    item_key = models.CharField(max_length=64, blank=True, default="")
    rule = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["area", "item_key", "pk"]
        constraints = [models.UniqueConstraint(fields=["makerspace", "area", "item_key"],
                                               name="uniq_eligibility_policy_scope")]

    def __str__(self):
        return f"{self.area}:{self.item_key or 'default'}"
