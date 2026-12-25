"""The answer to the question of decision 2200: agreed, and to whom (screens-04-r3 F3)."""
from rest_framework import serializers


def _names():
    return serializers.ListField(child=serializers.CharField(max_length=500, allow_blank=True, trim_whitespace=False),
                                 required=False, max_length=5000)


class StaffLimitsShownSerializer(serializers.Serializer):
    units = _names()
    groupings = _names()


def confirm_field():
    return serializers.BooleanField(
        required=False, write_only=True,
        help_text="Set true once a person agreed that the staff limited to a unit or grouping will see every member "
                  "(decision 2200). Send the names they were shown in `staff_limits_shown`.")


def shown_field():
    return StaffLimitsShownSerializer(
        required=False, write_only=True,
        help_text="The names the person agreed to, per kind of limit, as `limited_staff` or `staff_limits` gave them. "
                  "When others gain access than these, the answer is a 409 with the names of now.")


def agreed(values):
    """What `staff_limits_confirmed` takes: False, or the names the person saw. No names means they saw nobody."""
    shown = values.pop("staff_limits_shown", None)
    return dict(shown or {}) if values.pop("confirm_staff_limits", False) else False
