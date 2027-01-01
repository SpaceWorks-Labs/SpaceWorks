"""Resolve dependencies then delegate to the same validated online dispatcher."""

from apps.audit import services as audit
from apps.hardware_requests import kiosk_online_commands as online
from apps.hardware_requests.models import HardwareRequest, ReturnEvent
from apps.hardware_requests.notification_outcomes import replay_unmet
from apps.hardware_requests.replay_failures import ReplayFailure
from apps.hardware_requests.replay_meanwhile import refuse_double
from apps.hardware_requests.replayed_issue import replayed_issue


def dispatch(command, station, user, envelope):
    payload = dict(envelope["payload"])
    if command.evidence_id is not None:
        payload["evidence_id"] = command.evidence_id
    if command.operation_kind == "direct_return" and "loan_id" not in payload:
        previous = command.predecessor
        while previous is not None:
            if previous.result_loan_id is not None:
                payload["loan_id"] = previous.result_loan_id
                break
            previous = previous.predecessor
        if "loan_id" not in payload:
            raise ReplayFailure("predecessor_missing")
    if command.operation_kind == "reviewed_issue":
        with replayed_issue() as unmet:
            _result, refs = online.dispatch_validated(station=station, user=user,
                                                     kind=command.operation_kind, payload=payload)
        if unmet:
            loan = HardwareRequest.objects.get(pk=refs["request_id"])
            receipt = audit.record(user, "kiosk.replay_unmet_rules", makerspace=station.makerspace,
                                   target=loan, meta={"unmet_rules": sorted(unmet)})
            replay_unmet(loan, receipt)
    else:
        _result, refs = online.dispatch_validated(station=station, user=user,
                                                 kind=command.operation_kind, payload=payload)
    command.result_request_id = refs.get("request_id")
    command.result_loan_id = refs.get("loan_id")
    if command.operation_kind.endswith("return"):
        command.result_return_event = ReturnEvent.objects.get(
            evidence_id=command.evidence_id, makerspace_id=station.makerspace_id,
        )
    refuse_double(command, refs.get("loan_id"), numbers_checked="seen_outstanding" in payload)
    if command.operation_kind == "direct_return" and command.subject_loan_id is None:
        command.subject_loan_id = payload["loan_id"]
