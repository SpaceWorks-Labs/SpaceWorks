"""Decision 960 (item 4): member groupings.

* `GroupingDimension` -- one way a space slices its members ("Region", "Skill level"); a flat `list` or a `tree`.
* `GroupingValue` -- one choice inside a dimension. A tree value carries a materialised `path` of SLUGS
  ("/south/kochi/"), so "this value and everything beneath it" is one `startswith` filter and the path travels in a
  tenant dump unchanged (an id path would need remapping). Archived, never deleted.
* `MembershipGroupingValue` / `RequestGroupingValue` -- the value a member holds / an applicant picked on the join
  form (copied to the member when the request activates). One value per dimension.
* `StaffGroupingScope` -- narrows one STAFF membership to members holding a value (or one beneath it).
* `SmartGroup` -- a saved condition tree (AND / OR / NOT) evaluated by `apps.groupings.smart`.

Every table carries a denormalised `makerspace` so tenant scoping is one predicate. None of them stores personal data;
the person is the data subject through `MakerspaceMembership`.
"""
from django.conf import settings
from django.db import models
from django.db.models import Q

KIND_LIST, KIND_TREE = "list", "tree"


class GroupingDimension(models.Model):
    class Kind(models.TextChoices):
        LIST = KIND_LIST, "List"
        TREE = KIND_TREE, "Tree"

    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.CASCADE, related_name="grouping_dimensions")
    name = models.CharField(max_length=80)
    slug = models.SlugField(max_length=60)
    kind = models.CharField(max_length=8, choices=Kind.choices, default=KIND_LIST)
    #: Ask the applicant on the join form. Off = staff assign it later.
    ask_on_join = models.BooleanField(default=False)
    required_on_join = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(default=0)
    archived_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "name", "pk"]
        constraints = [models.UniqueConstraint(fields=["makerspace", "slug"], name="uniq_grouping_dimension_slug")]

    def __str__(self):
        return self.name


class GroupingValue(models.Model):
    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.CASCADE, related_name="grouping_values")
    dimension = models.ForeignKey(GroupingDimension, on_delete=models.CASCADE, related_name="values")
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    name = models.CharField(max_length=80)
    slug = models.SlugField(max_length=60)
    #: "/south/kochi/": slugs of the value and every ancestor, starting and ending with "/".
    path = models.CharField(max_length=512, default="", blank=True, db_index=True)
    sort_order = models.PositiveIntegerField(default=0)
    archived_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "name", "pk"]
        constraints = [models.UniqueConstraint(fields=["dimension", "slug"], name="uniq_grouping_value_slug")]

    def __str__(self):
        return self.name


class MembershipGroupingValue(models.Model):
    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.CASCADE,
                                   related_name="membership_grouping_rows")
    membership = models.ForeignKey("makerspaces.MakerspaceMembership", on_delete=models.CASCADE,
                                   related_name="grouping_values")
    dimension = models.ForeignKey(GroupingDimension, on_delete=models.CASCADE, related_name="member_rows")
    value = models.ForeignKey(GroupingValue, on_delete=models.CASCADE, related_name="member_rows")
    assigned_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["membership", "dimension"], name="uniq_member_grouping_dim")]


class RequestGroupingValue(models.Model):
    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.CASCADE,
                                   related_name="request_grouping_rows")
    request = models.ForeignKey("makerspaces.MembershipRequest", on_delete=models.CASCADE,
                                related_name="grouping_values")
    dimension = models.ForeignKey(GroupingDimension, on_delete=models.CASCADE, related_name="request_rows")
    value = models.ForeignKey(GroupingValue, on_delete=models.CASCADE, related_name="request_rows")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["request", "dimension"], name="uniq_request_grouping_dim")]


class StaffGroupingScope(models.Model):
    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.CASCADE,
                                   related_name="staff_grouping_scope_rows")
    #: A STAFF-track membership (the row that holds the staff role), not the person's community row.
    membership = models.ForeignKey("makerspaces.MakerspaceMembership", on_delete=models.CASCADE,
                                   related_name="grouping_scope")
    value = models.ForeignKey(GroupingValue, on_delete=models.CASCADE, related_name="staff_scopes")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["membership", "value"], name="uniq_staff_grouping_value")]


class SmartGroup(models.Model):
    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.CASCADE, related_name="smart_groups")
    name = models.CharField(max_length=80)
    description = models.CharField(max_length=240, blank=True, default="")
    #: The condition tree, validated by `smart_schema.validate` on every write.
    definition = models.JSONField(default=dict)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    archived_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "pk"]
        constraints = [models.UniqueConstraint(fields=["makerspace", "name"], name="uniq_smart_group_name",
                                               condition=Q(archived_at__isnull=True))]


from apps.groupings.models_eligibility import EligibilityPolicy  # noqa: E402,F401  decision 977
