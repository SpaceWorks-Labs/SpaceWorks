"""unit-scope-wider-3 r4 guard: every write route under `api/v1/integrations/` asks for the whole space, or says why not.

These routes are guarded by `IsAuthenticated`, so the table of the staff routes does not see them. Static walk, no
database. It proves that a handler reaches the question, not that it asks it before every write: that is what
`test_unit_scope_channel_writes.py` and `test_unit_scope_channel_tests.py` check.
"""
from django.urls import get_resolver

from tests.admin_api import member_scope_walk as walk

PREFIX = "api/v1/integrations/"
WRITES = {"post", "put", "patch", "delete"}
SCOPE = "apps.makerspaces.member_unit_scope"
#: Definitions that refuse staff limited to one unit. The last one is the gate of every setting key.
STEPS = {(SCOPE, "require_space_wide"), (SCOPE, "require_space_wide_any"),
         ("apps.makerspaces.settings_authority", "assert_setting_write")}
PROVIDER = "called by the provider and checked by its signature or secret, no person is signed in"
OWN = "changes only the signed-in person's own addresses, devices and choices"
OPEN = {
    "integrations.views.TelegramWebhookView.post": "acknowledges and discards every call from Telegram",
    "integrations.views_bounce.BounceWebhookView.post": PROVIDER,
    "integrations.notification_wa_meta_views.MetaWebhookView.post": PROVIDER,
    "integrations.notification_wa_twilio_views.TwilioWhatsAppWebhookView.post": PROVIDER,
    "integrations.notification_slack_views.ChatInboundView.post": PROVIDER,
    "integrations.views_messaging_webhooks.TwilioMessagingWebhookView.post": PROVIDER,
    "integrations.views_messaging_webhooks.MetaMessagingWebhookView.post": PROVIDER,
    "integrations.views_push.PushDeviceListCreateView.post": OWN,
    "integrations.views_push.PushDeviceDetailView.delete": OWN,
    "integrations.notification_api_personal.EndpointStartView.post": OWN,
    "integrations.notification_api_personal.EndpointVerifyView.post": OWN,
    "integrations.notification_api_personal.EndpointRevokeView.delete": OWN,
    "integrations.notification_api_personal.PersonalSelectionView.put": OWN,
}


def _views(resolver, prefix=""):
    for pattern in resolver.url_patterns:
        path = prefix + str(pattern.pattern)
        if hasattr(pattern, "url_patterns"):
            yield from _views(pattern, path)
        elif path.startswith(PREFIX):
            yield getattr(pattern.callback, "view_class", None) or getattr(pattern.callback, "cls", None) or pattern.callback


def _asks(view):
    """write handler -> does it reach a step?"""
    found = {}
    for key, parts, hooks in walk._handlers(view):
        method = key.rsplit(".", 1)[-1]
        if method in walk.METHODS and method not in WRITES:
            continue
        found[key] = bool(STEPS & walk._walk([*parts, *hooks])[0])
    return found


def test_every_write_route_asks_for_the_whole_space_or_says_why_not():
    asks = {}
    for view in set(_views(get_resolver())):
        asks.update(_asks(view))
    open_now = {key for key, asked in asks.items() if not asked}
    assert "integrations.notification_api_channels.ChannelSettingsView.patch" in asks  # the walk sees the routes
    assert open_now - OPEN.keys() == set(), "call require_space_wide, or write the reason in OPEN"
    assert OPEN.keys() - open_now == set(), "closed, renamed or gone: remove the row"


class _Unguarded:
    def get(self, request):
        return None

    def post(self, request):
        return None


def test_a_write_handler_without_the_question_is_reported():
    assert _asks(_Unguarded) == {"tests.integrations.test_unit_scope_write_routes._Unguarded.post": False}
