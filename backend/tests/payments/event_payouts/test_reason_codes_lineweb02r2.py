"""Line-web-02-r2 F13 (decision 2092, P6-F8): the payout screens offer reason codes the server sends."""
import re

from apps.payments.event_payouts import serializers_finance as f
from apps.payments.event_payouts.reason_codes import REASON_CODES, ReasonCodesSerializer, reason_codes
from apps.payments.event_payouts.serializers_responses import FinancePayoutDetail, MemberPayoutDetail


def test_every_offered_code_is_accepted_by_the_commands_and_unique_per_command():
    shape = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
    field = f.CancelUnpaidObligationCommand().fields["reason_code"]
    for command, codes in REASON_CODES.items():
        assert codes and len(set(codes)) == len(codes), command
        for code in codes:
            assert shape.fullmatch(code), (command, code)
            assert field.run_validation(code) == code


def test_both_detail_schemas_carry_the_reason_codes_payload():
    assert ReasonCodesSerializer(reason_codes()).data == reason_codes()
    assert set(ReasonCodesSerializer().fields) == set(REASON_CODES)
    for schema in (MemberPayoutDetail, FinancePayoutDetail):
        assert isinstance(schema().fields["reason_codes"], ReasonCodesSerializer)
