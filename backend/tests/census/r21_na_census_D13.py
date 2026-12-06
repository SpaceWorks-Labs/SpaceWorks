"""Round 17: channel keys the chat-destination create view can never reach (reviewed N/A with a checked premise).

`NotificationDestinationListView.post` reads `require_module(makerspace, CHANNEL_MODULE_KEYS.get(data["channel"]))` twice
(the typed 404 and the locked re-check). `data["channel"]` is validated by a `ChoiceField` over `ChatNotificationChannel`,
which holds only room channels. The module keys of the addressed/in-app channels (`sms`, `whatsapp`, `notifications`)
are therefore values of the map that no validated payload can select. `premise_holds()` re-derives that from source on
every run: if the serializer's choices change, or the view stops taking the key from the validated payload through that
map, the premise is false and the guard test turns red, which re-opens the obligation.
"""
import ast

from tests.census.reader_keys_census_D13 import BACKEND

VIEW = 'apps/admin_api/views_notification_destinations.py'
SERIALIZER = 'apps/admin_api/serializers_notification_destinations.py'
FUNCTION = 'NotificationDestinationListView.post'
NA_KEYS = ('sms', 'whatsapp', 'notifications')
REASON = ('NA: the key is the module of an addressed or in-app channel; the destination payload channel is a ChoiceField over '
          'ChatNotificationChannel (room channels only), so no valid request can select it (checked by premise_holds)')


def _text(path):
    return (BACKEND / path).read_text(encoding='utf-8')


def premise_holds():
    from apps.integrations.notification_enums import CHANNEL_MODULE_KEYS, ChatNotificationChannel
    reachable = {CHANNEL_MODULE_KEYS.get(channel) for channel in ChatNotificationChannel.values}
    if reachable & set(NA_KEYS):
        return False
    serializer = ast.parse(_text(SERIALIZER))
    cls = next((n for n in serializer.body if isinstance(n, ast.ClassDef) and n.name == 'NotificationDestinationWriteSerializer'), None)
    field = next((ast.unparse(n.value) for n in (cls.body if cls else ()) if isinstance(n, ast.Assign)
                  and any(getattr(t, 'id', None) == 'channel' for t in n.targets)), None)
    view = _text(VIEW)
    return (field == 'serializers.ChoiceField(choices=ChatNotificationChannel.choices)'
            and 'channel_key = CHANNEL_MODULE_KEYS.get(data["channel"])' in view
            and 'data = payload.validated_data' in view)


def na_proofs():
    return {(VIEW, FUNCTION, key): REASON for key in NA_KEYS}


def lane_na_modules():
    """Per-lane reviewed N/A files `r25_na_<lane>_census_D13.py`; each defines `na_proofs()` and `premise_holds()`."""
    from importlib import import_module
    from pathlib import Path
    return [import_module('tests.census.' + path.stem) for path in sorted(Path(__file__).parent.glob('r25_na_*_census_D13.py'))]


def lane_na_proofs():
    merged = {}
    for module in lane_na_modules():
        proofs = module.na_proofs()
        assert not set(merged) & set(proofs), 'a lane N/A row is claimed twice'
        assert all(reason.startswith('NA:') for reason in proofs.values())
        merged.update(proofs)
    return merged
