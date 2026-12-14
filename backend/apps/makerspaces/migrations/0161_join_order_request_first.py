"""Decision 975 (join package, lane A): join order, request-first, auto-approval, Hold and invite presets.

* `join_order` on the space settings and (nullable override) on a plan; `form_due_days`, `auto_approve` and the
  `auto_approval_conditions` allow-list on the space settings.
* `MembershipRequest.state` gains `accepted_awaiting_form` and `held`; the request keeps `form_due_at`,
  `form_completed_at`, `form_reminded_at` and the hold note / expiry / the state it was held from. The two
  "one open request" constraints count both new states as open.
* An invite link can preset grouping values (the plan and unit presets already existed).
"""
from django.db import migrations, models

OPEN = ["requested", "invited", "awaiting_vouches", "awaiting_payment", "changes_requested",
        "accepted_awaiting_form", "held"]
STATES = [
    ("requested", "Requested"), ("invited", "Invited"), ("awaiting_vouches", "Awaiting vouches"),
    ("awaiting_payment", "Awaiting payment"), ("changes_requested", "Changes requested"),
    ("accepted_awaiting_form", "Accepted, form due"), ("held", "On hold"),
    ("expired", "Expired"), ("canceled", "Canceled"), ("active", "Active"), ("revoked", "Revoked"),
]
ORDERS = [("request_first", "Request first, then form"), ("form_first", "Form first"), ("direct", "Direct (automatic)")]


class Migration(migrations.Migration):
    dependencies = [("makerspaces", "0160_plan_renewal_smart_group")]

    operations = [
        migrations.RemoveConstraint(model_name="membershiprequest", name="uniq_open_membership_request_user"),
        migrations.RemoveConstraint(model_name="membershiprequest", name="uniq_open_membership_request_email"),
        migrations.AlterField(model_name="membershiprequest", name="state",
                              field=models.CharField(choices=STATES, max_length=24)),
        migrations.AddField(model_name="membershiprequest", name="form_due_at",
                            field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name="membershiprequest", name="form_completed_at",
                            field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name="membershiprequest", name="form_reminded_at",
                            field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name="membershiprequest", name="hold_note",
                            field=models.TextField(blank=True, default="", db_default="")),
        migrations.AddField(model_name="membershiprequest", name="hold_until",
                            field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name="membershiprequest", name="held_at",
                            field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name="membershiprequest", name="held_from_state",
                            field=models.CharField(blank=True, default="", db_default="", max_length=24)),
        migrations.AddField(model_name="membershiprequest", name="via_invite",
                            field=models.BooleanField(default=False, db_default=False)),
        migrations.AddConstraint(model_name="membershiprequest", constraint=models.UniqueConstraint(
            condition=models.Q(("state__in", OPEN), ("user__isnull", False)), fields=("makerspace", "user"),
            name="uniq_open_membership_request_user")),
        migrations.AddConstraint(model_name="membershiprequest", constraint=models.UniqueConstraint(
            condition=models.Q(("state__in", OPEN), models.Q(("invite_email", ""), _negated=True)),
            fields=("makerspace", "invite_email"), name="uniq_open_membership_request_email")),
        migrations.AddField(model_name="makerspacemembershipsettings", name="join_order",
                            field=models.CharField(choices=ORDERS, default="form_first", db_default="form_first", max_length=16)),
        migrations.AddField(model_name="makerspacemembershipsettings", name="form_due_days",
                            field=models.PositiveSmallIntegerField(default=7, db_default=7)),
        migrations.AddField(model_name="makerspacemembershipsettings", name="auto_approve",
                            field=models.BooleanField(default=False, db_default=False)),
        migrations.AddField(model_name="makerspacemembershipsettings", name="auto_approval_conditions",
                            field=models.JSONField(blank=True, default=list, db_default=[])),
        migrations.AddConstraint(model_name="makerspacemembershipsettings", constraint=models.CheckConstraint(
            condition=models.Q(("form_due_days__gte", 1), ("form_due_days__lte", 90)),
            name="admission_form_due_range")),
        migrations.AddField(model_name="membershipplan", name="join_order",
                            field=models.CharField(blank=True, choices=ORDERS, max_length=16, null=True)),
        migrations.AddField(model_name="membershipinvitelink", name="grouping_values",
                            field=models.JSONField(blank=True, default=dict, db_default={})),
    ]
