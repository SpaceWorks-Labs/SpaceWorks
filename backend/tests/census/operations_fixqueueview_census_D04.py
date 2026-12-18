"""Reviewed operation fingerprint moved by the FIX-QUEUE-VIEW product fix (decisions 1017, 1049).

``EventRegistrationQueueView.get`` now publishes the per-event read admission (``event_authority.require``) before serialising the page, so the
queue route no longer answers 500 ``events_admission_required``. The time rule (``ends_at >= now``) is unchanged and still proved by
``round11_r28_03``. Re-pinned by the orchestrator after the lane was stopped; the change was reviewed and accepted in decision 1049.
"""
OPERATIONS = {
    'apps/events/views_registration_queue.py::EventRegistrationQueueView.get': '41b965ca15e36f1796f6cc82b3ddf554ef835719247686c2afca3a6db3e56bf7',
}
