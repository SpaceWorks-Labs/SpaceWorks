"""Organization review adapters. The transition receipt owns retryable private mail."""


def notify_submitted(org):
    from apps.integrations.governance_notice_delivery import queue
    queue(org, "organization_review_submitted")


def notify_decision(org, action, reason):
    from apps.integrations.governance_notice_delivery import queue, REVIEW_ACTIONS
    event = "organization_review_" + action
    if event in REVIEW_ACTIONS:
        queue(org, event)
