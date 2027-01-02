from django.apps import AppConfig


class GroupingsConfig(AppConfig):
    """Member groupings (decision 960): per-space dimensions, member values, staff scope by value, smart groups.

    Switched by the `membership.groupings` / `membership.grouping_scoped_staff` capabilities and has no module key
    of its own. It is a CORE app, never separable: a staff scope row narrows authority, so tombstoning the app
    would silently widen what a scoped lead can see.
    """
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.groupings"
    verbose_name = "Member groupings"
