"""Round 8: the three channel vocabularies resolved from product source (split out of dynamic_keys_census_D13)."""
import ast
import re

from tests.census.caller_keys_census_D13 import _sources
from tests.census.discovery_census_D13 import literal_constant
from tests.census.reader_keys_census_D13 import BACKEND

NOTIFICATION_IMPORT = r'notification_addressed import[^\n]*\beligible\b'


def messaging_channels():
    """`row.channel` is a CharField(choices=CHANNELS) on both messaging row models; CHANNELS is a literal."""
    from tests.census.discovery_census_D13 import literal_constant
    source = (BACKEND / 'apps/integrations/models_messaging_delivery.py').read_text(encoding='utf-8')
    fields = [line for line in source.splitlines() if line.strip().startswith('channel = models.CharField')]
    if not fields or any('choices=CHANNELS' not in line for line in fields):
        return None
    rows = literal_constant(BACKEND / 'apps/integrations/models_messaging_consent.py', 'CHANNELS')
    return {row[0] for row in rows} if rows else None


def addressed_channels():
    """Every importer of the addressed-channel eligibility calls it only inside `channel in {sms, whatsapp}`."""
    marker = 'if channel in {"sms", "whatsapp"}:' + chr(10) + '        from .notification_addressed import eligible'
    importers = [(path, source) for path, source in _sources() if re.search(NOTIFICATION_IMPORT, source)]
    if not importers or any(marker not in source for _, source in importers):
        return None
    return {'sms', 'whatsapp'}


def chat_view_channels():
    """`configuration(space, channel)` is called with the literal slack or a chat view's class `channel`."""
    keys = {'slack'}
    for path, source in _sources():
        if path.parent.name == 'integrations' and re.match(r'notification_(slack|discord|mattermost)', path.name):
            for node in ast.walk(ast.parse(source)):
                if (isinstance(node, ast.Assign) and any(getattr(t, 'id', None) == 'channel' for t in node.targets)
                        and isinstance(node.value, ast.Constant) and node.value.value):
                    keys.add(node.value.value)
    return keys


NO_MATCH = object()
FREEZE_FILE = 'apps/makerspaces/membership_freeze_services.py'


def freeze_require_keys():
    """`_require(space, key)` is called with the imported FEATURE / SELF_SERVICE_FEATURE constants, directly or through
    `_authorise(..., own_feature=<constant>)`; any other argument, or an outside importer of `_require`, returns None."""
    from tests.census.discovery_census_D13 import literal_constant
    tree = ast.parse((BACKEND / FREEZE_FILE).read_text(encoding='utf-8'))
    imported = {a.name for n in tree.body if isinstance(n, ast.ImportFrom) and n.module == 'apps.makerspaces.membership_freeze'
                for a in n.names}
    if any(re.search(r'membership_freeze_services import[^' + chr(10) + r']*_require', source) for _, source in _sources()):
        return None
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, 'id', None) == '_require':
            names.add(node.args[1].id if isinstance(node.args[1], ast.Name) else None)
        if isinstance(node, ast.Call) and getattr(node.func, 'id', None) == '_authorise':
            names.update(k.value.id if isinstance(k.value, ast.Name) else None for k in node.keywords if k.arg == 'own_feature')
    names.discard('own_feature')
    if not names or not names <= imported:
        return None
    return {literal_constant(BACKEND / 'apps/makerspaces/membership_freeze.py', name) for name in names}


def channel_family(path, function, kind, expression):
    """Keys for the channel vocabularies and the freeze service; NO_MATCH when the site belongs to neither."""
    if (path, function, expression) == ('apps/integrations/messaging/eligibility.py', 'eligibility', 'row.channel'):
        return messaging_channels()
    if (path, function, expression) == ('apps/integrations/notification_addressed.py', 'eligible', 'channel'):
        return addressed_channels()
    if (path, function, expression) == ('apps/integrations/notification_slack_views.py', 'configuration', 'channel'):
        return chat_view_channels()
    if (path, function, kind, expression) == (FREEZE_FILE, '_require', 'feature', 'key'):
        return freeze_require_keys()
    return NO_MATCH
