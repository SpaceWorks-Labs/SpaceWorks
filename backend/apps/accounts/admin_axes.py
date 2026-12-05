"""The /control/ sign-in lockouts screen: its "Clean up expired attempts" action must not 500.

django-axes' own action reads ``request.axes_attempt_time`` to compute the cool-off cut-off. Only a sign-in request is
stamped with it, so on a changelist POST the action raised ``AttributeError`` (HTTP 500) every time. ``None`` is the
library's documented "no attempt time" value: the cut-off is then simply ``now() - AXES_COOLOFF_TIME``.
"""
import axes.admin  # noqa: F401 -- registers the stock admin so it can be replaced below
from axes.admin import AccessAttemptAdmin
from axes.models import AccessAttempt
from django.contrib import admin
from django.utils.translation import gettext_lazy as _


class SpaceWorksAccessAttemptAdmin(AccessAttemptAdmin):
    @admin.action(description=_("Clean up expired attempts"))
    def cleanup_expired_attempts(self, request, queryset):
        request.axes_attempt_time = None
        return super().cleanup_expired_attempts(request, queryset)


admin.site.unregister(AccessAttempt)
admin.site.register(AccessAttempt, SpaceWorksAccessAttemptAdmin)
