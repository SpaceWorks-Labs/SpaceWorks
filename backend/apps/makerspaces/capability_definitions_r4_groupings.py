"""Decision 960 (item 4): member groupings.

* `membership.groupings` -- per-space grouping dimensions (lists or trees), a value per member (asked on the join
  form, editable by staff) and saved smart groups used as filters. OFF by default; the data is kept when it is off.
* `membership.grouping_scoped_staff` -- limit a staff member to members holding chosen grouping values, ANDed with
  any unit scope. Needs `membership.groupings`. OFF by default; switching it off lifts every narrowing.
"""


def definitions(feature):
    return (
        feature("membership.groupings", "membership", "Member groupings",
                "Slice your members by dimensions you define (region, skill level, programme). Members choose a "
                "value when they join, staff can change it, and saved smart groups filter the member list, "
                "reports and exports."),
        feature("membership.grouping_scoped_staff", "membership", "Grouping-scoped staff",
                "Limit a staff member to the members holding chosen grouping values, on top of any unit scope.",
                requires_features=("membership.groupings",)),
    )
