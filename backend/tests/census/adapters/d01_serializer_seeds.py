"""D01 round 8: complete entries for nested serializers whose own ``validate()`` refuses the required-only sample.

A required-only D07 sample of a nested child (``BroadcastCtaSerializer`` needs a url or a target, ``DecisionSubjectInput``
exactly one subject ...) fails that child's cross-field rule before the boundary under test is reached. Each entry is a
hand-written valid entry for one class, pinned by the source fingerprint of the rule it satisfies.
"""
import json

from tests.census.adapters.d01_domain_fields import fingerprint

SEEDS = {
    ("apps.admin_api.serializers_membership_plans", "ResolveRenewalCreditReviewSerializer"): ("apps.admin_api.serializers_membership_plans:ResolveRenewalCreditReviewSerializer.validate", "834e0ba3f8cd6b49", '{"credit_ids": [1], "currency": "usd"}'),
    ("apps.events.serializers_broadcasts", "BroadcastCtaSerializer"): ("apps.events.serializers_broadcasts:BroadcastCtaSerializer.validate", "c029a9ab339bef79", '{"kind": "navigation", "label": "Open", "target": "event"}'),
    ("apps.events.hackathons.serializers_commands", "DecisionSubjectInput"): ("apps.events.hackathons.serializers_commands:DecisionSubjectInput.validate", "4aaff9fe535b7483", '{"application_id": 1, "expected_version": 1, "outcome": "reject", "reason_code": "census_reason"}'),
    ("apps.events.judging.serializers", "CriterionInput"): ("apps.events.judging.serializers:CriterionInput.validate_anchors", "fec9c95ff8002cb7", '{"key": "clarity", "label": "Clarity", "weight": "1.0000", "anchors": {"1": "a", "2": "b", "3": "c", "4": "d", "5": "e"}}'),
    ("apps.operations.serializers", "StockTransferLineInputSerializer"): ("apps.operations.serializers:StockTransferLineInputSerializer.validate", "1fce2b322c4c9c4b", '{"product_id": 1, "quantity": 1}'),
    ("apps.hardware_requests.serializers_handover", "IssueRejectSerializer"): ("apps.hardware_requests.serializers_handover:IssueRejectSerializer.validate", "c9d6ebd48a7b7d22", '{"item_id": 1, "broken": 0, "disposition": "needs_fix"}'),
    ("apps.hardware_requests.kiosk_serializers", "KioskEvidencePrepareSerializer"): ("apps.hardware_requests.kiosk_serializers:KioskEvidencePrepareSerializer.validate_content_type", "899b641b84192bd8", '{"evidence_type": "issue", "content_type": "image/jpeg"}'),
    ("apps.integrations.notification_api_serializers", "TemplateSerializer"): ("apps.integrations.notification_api_serializers:TemplateSerializer.validate", "bb8c9e805da20227", '{"event": "notification_test", "audience": "staff", "template_name": "census_template", "variables": [], "locale": "en"}'),
    ("apps.events.views_event_with_room", "RoomStepSerializer"): ("apps.events.views_event_with_room:RoomStepSerializer.validate", "e6266b6ab0522fe1", '{"mode": "request", "space_id": 1}'),
}


def serializer_seed(serializer):
    """The audited complete entry for this nested serializer class, or None."""
    found = SEEDS.get((type(serializer).__module__, type(serializer).__qualname__))
    if found is None:
        return None
    ref, pin, text = found
    assert fingerprint(ref) == pin, (ref, "audited cross-field rule changed; re-review its D01 seed")
    return json.loads(text)
