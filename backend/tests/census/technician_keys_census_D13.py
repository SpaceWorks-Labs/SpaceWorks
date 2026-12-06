"""Round 10: the repair-dispatch channel vocabulary of `repairs/channels._messaging` (decision 670).

`send` hands every channel that is neither email nor telegram to `_messaging`. The only caller of `send` is the
dispatch loop over `_plan`, and `_plan` evaluates `channels.consented(contact, channel)` for EVERY channel it plans
(a missing one raises `no_consent`). `consented` reads `getattr(contact, f"{channel}_opted_in_at")` for any
channel that is not email or telegram, so a channel with no such column on the contact row raises before a send.
The vocabulary is therefore the `<name>_opted_in_at` columns of `TechnicianContact`, minus telegram (routed
earlier). Each link of that chain is pinned by exact source text, so an edit turns the reader unresolved again.
"""
import re

from tests.census.reader_keys_census_D13 import BACKEND

SEND = 'apps/maintenance/repairs/channels.py'
DISPATCH = 'apps/maintenance/repairs/dispatch.py'
MODEL = 'apps/maintenance/repairs/models_contacts.py'
ROUTING = ('        if channel == "email":\n            return _email(space, contact, subject, text)\n'
           '        if channel == "telegram":\n            return _telegram(space, contact, text)\n'
           '        return _messaging(space, contact, channel, text, reference)\n')
CONSENT = '    return bool(getattr(contact, f"{channel}_opted_in_at") and contact.phone)\n'
PLAN = ('        missing = [channel for channel in wanted if not channels.consented(contact, channel)]\n'
        '        if missing or not wanted:\n            raise errors.no_consent(')
LOOP = '            for channel in wanted:\n                with transaction.atomic():\n                    outcome = channels.send('


def technician_channels():
    send = (BACKEND / SEND).read_text(encoding='utf-8')
    dispatch = (BACKEND / DISPATCH).read_text(encoding='utf-8')
    if ROUTING not in send or CONSENT not in send or PLAN not in dispatch or LOOP not in dispatch:
        return None
    for path in (BACKEND / 'apps').rglob('*.py'):
        if path.as_posix().endswith(DISPATCH) or path.as_posix().endswith(SEND):
            continue
        if 'channels.send(' in path.read_text(encoding='utf-8') and 'repairs' in path.read_text(encoding='utf-8'):
            return None  # another caller of the repairs transport: its channel vocabulary is unknown
    columns = set(re.findall(r'^    (\w+)_opted_in_at = models\.DateTimeField', (BACKEND / MODEL).read_text(encoding='utf-8'),
                             re.MULTILINE))
    return (columns - {'telegram'}) or None
