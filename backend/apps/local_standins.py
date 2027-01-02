"""Readers of the DEBUG-only stand-in addresses (decision 2263g); see `config/settings_standins.py`.

The settings already refuse to load outside DEBUG. These readers and the system check look again, so an
overridden settings module cannot send a payment call or a webhook to a stand-in on a real server.
"""
from django.conf import settings
from django.core.checks import Error, Tags, register

from config.settings_standins import standin_problem

NAMES = ("RAZORPAY_API_ROOT", "WEBHOOK_TEST_RECEIVER")


def standin(name):
    """The configured stand-in, or "" whenever it may not be used."""
    value = getattr(settings, name, "") or ""
    return "" if standin_problem(name, value, settings.DEBUG) else value


@register(Tags.security)
def check_local_standins(app_configs=None, **kwargs):
    problems = [standin_problem(name, getattr(settings, name, "") or "", settings.DEBUG) for name in NAMES]
    return [Error(problem, id="integrations.E003") for problem in problems if problem]
