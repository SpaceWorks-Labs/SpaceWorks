"""Local stand-ins for the browser journeys J19 and J28 (decision 2263g). Never for a real server.

Each names ONE address on the developer's own machine: a fake payment provider and one receiver for
signed webhooks. Outside DEBUG, or with any other address, the settings refuse to load, so neither a
web process nor a worker starts. How to use them: "End-to-end tests" in docs/DEV-WORKFLOW.md.
"""
import re

from config.settings_runtime import DEBUG, ImproperlyConfigured, env

_LOCAL = r"http://(?:host\.docker\.internal|localhost|127\.0\.0\.1|172\.17\.0\.1):[0-9]{2,5}"
_SHAPES = {"RAZORPAY_API_ROOT": re.compile(_LOCAL + "/v1"), "WEBHOOK_TEST_RECEIVER": re.compile(_LOCAL)}


def standin_problem(name, value, debug):
    """Why this stand-in may not be used, or "" when it is unset or fine."""
    if not value:
        return ""
    if not debug:
        return f"{name} is a test-only setting and DEBUG is off. Remove it: it must never be set on a real server."
    if not _SHAPES[name].fullmatch(value):
        return f"{name} may only name a local stand-in, such as http://host.docker.internal:5199/v1 or http://localhost:5198."
    return ""


RAZORPAY_API_ROOT = env("RAZORPAY_API_ROOT", default="")
WEBHOOK_TEST_RECEIVER = env("WEBHOOK_TEST_RECEIVER", default="")
for _name, _value in (("RAZORPAY_API_ROOT", RAZORPAY_API_ROOT), ("WEBHOOK_TEST_RECEIVER", WEBHOOK_TEST_RECEIVER)):
    if _problem := standin_problem(_name, _value, DEBUG):
        raise ImproperlyConfigured(_problem)
