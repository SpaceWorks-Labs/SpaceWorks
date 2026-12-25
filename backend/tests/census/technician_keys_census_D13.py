"""Round 10: the repair-dispatch channel vocabulary of `repairs/channels._messaging` (decision 670).

`send` hands every channel that is neither email nor telegram to `_messaging`. `_plan` evaluates
`channels.consented(contact, channel)` for EVERY channel it plans (a missing one raises `no_consent`), and the dispatch
loop writes one waiting `TechnicianDispatch` row per planned channel. The only caller of `send` is `send_rows`, which
sends a row only after `_claim` re-checked `consented(row.contact, row.channel)` and set it "sending" (backend-B21 F3
F4 moved the send out of the lock). For messaging, `consented` allows only WhatsApp and SMS and requires a
matching opt-in timestamp and phone number. The vocabulary is the messaging allowlist, cross-checked against
the `<name>_opted_in_at` columns of `TechnicianContact` after excluding Telegram. Each link of that chain is
pinned by exact source text, so an edit turns the reader unresolved again.
"""
import re

from tests.census.reader_keys_census_D13 import BACKEND

SEND = 'apps/maintenance/repairs/channels.py'
DISPATCH = 'apps/maintenance/repairs/dispatch.py'
MODEL = 'apps/maintenance/repairs/models_contacts.py'
ROUTING = ('        if channel == "email":\n            return _email(space, contact, subject, text, dispatch_id)\n'
           '        if channel == "telegram":\n            return _telegram(space, contact, text)\n'
           '        return _messaging(space, contact, channel, text, reference)\n')
CONSENT = ('    return channel in ("whatsapp", "sms") and '
           'bool(getattr(contact, f"{channel}_opted_in_at") and contact.phone)\n')
PLAN = ('        missing = [channel for channel in wanted if not channels.consented(contact, channel)]\n'
        '        if missing or not wanted:\n            raise errors.no_consent(')
LOOP = ('            for channel in wanted:\n                ids.append(TechnicianDispatch.objects.create(\n'
        '                    issue=issue, contact=contact, channel=channel,')
CLAIM = ('        elif row.contact.is_archived or not channels.consented(row.contact, row.channel):\n'
         '            blocked = "consent_withdrawn"\n')
SENDING = '        row.status, row.failure_code = ("failed", blocked) if blocked else ("sending", "")\n'
SEND_ROW = ('        if row.status == "sending":\n'
            '            outcome = channels.send(row.issue.makerspace, row.contact, row.channel,')


def technician_channels():
    send = (BACKEND / SEND).read_text(encoding='utf-8')
    dispatch = (BACKEND / DISPATCH).read_text(encoding='utf-8')
    if ROUTING not in send or CONSENT not in send or any(
            dispatch.count(pin) != 1 for pin in (PLAN, LOOP, CLAIM, SENDING, SEND_ROW)):
        return None
    for path in (BACKEND / 'apps').rglob('*.py'):
        if path.as_posix().endswith(DISPATCH) or path.as_posix().endswith(SEND):
            continue
        if 'channels.send(' in path.read_text(encoding='utf-8') and 'repairs' in path.read_text(encoding='utf-8'):
            return None  # another caller of the repairs transport: its channel vocabulary is unknown
    columns = set(re.findall(r'^    (\w+)_opted_in_at = models\.DateTimeField', (BACKEND / MODEL).read_text(encoding='utf-8'),
                             re.MULTILINE))
    messaging = columns - {'telegram'}
    return messaging if messaging == {'sms', 'whatsapp'} else None
