"""Decision 960 (groupings): ids, kinds and counts only: never a dimension or value name, a member's name or a smart
group's conditions."""

from django.utils.translation import gettext_noop
from .presentation_catalog_types import P

ENTRIES = (
    P("eligibility.policy_updated", gettext_noop("Who-can-use rule changed"),
      ("area", "item_key", "from_audience", "to_audience")),
    P("grouping.dimension_created", gettext_noop("Grouping dimension created"), ("dimension_id", "kind")),
    P("grouping.dimension_updated", gettext_noop("Grouping dimension changed"), ("dimension_id", "fields")),
    P("grouping.dimension_archived", gettext_noop("Grouping dimension archived"), ("dimension_id",)),
    P("grouping.dimension_restored", gettext_noop("Grouping dimension restored"), ("dimension_id",)),
    P("grouping.value_created", gettext_noop("Grouping value added"), ("value_id", "dimension_id", "parent_id")),
    P("grouping.value_updated", gettext_noop("Grouping value changed"), ("value_id", "fields")),
    P("grouping.value_archived", gettext_noop("Grouping value archived"), ("value_id",)),
    P("grouping.value_restored", gettext_noop("Grouping value restored"), ("value_id",)),
    P("grouping.smart_group_created", gettext_noop("Smart group created"), ("smart_group_id",)),
    P("grouping.smart_group_updated", gettext_noop("Smart group changed"), ("smart_group_id", "fields")),
    P("grouping.smart_group_archived", gettext_noop("Smart group archived"), ("smart_group_id",)),
    P("grouping.smart_group_restored", gettext_noop("Smart group restored"), ("smart_group_id",)),
    P("membership.grouping_changed", gettext_noop("Member's grouping value changed"),
      ("membership_id", "dimension_id", "from_value_id", "to_value_id", "source")),
    P("staff.grouping_scope_changed", gettext_noop("Staff member's grouping scope changed"),
      ("membership_id", "value_ids", "from_value_ids")),
)
