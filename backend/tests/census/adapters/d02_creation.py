"""Semantic facts absent from the shared create/update input DTOs.

All construction/validation stays in D07. These three DTOs declare creation's
mandatory fields optional because PATCH uses the same class; no field sampler
can infer that distinction. Sources: contributions/management_workflow.py.
"""
from datetime import timedelta


def creation_values(operation, serializer, world, bindings):
    from apps.events.contributions.serializers_management import (
        AdminRoleSerializer, PostingWriteSerializer, ShiftWriteSerializer)
    from apps.events.contributions.models_roles import EventRolePosting
    from tests.census.adapters.d07_models import local_row

    if operation.method != "POST":
        return {}
    event = world.objects["event"]
    if isinstance(serializer, AdminRoleSerializer) and "assignment_id" not in bindings:
        # save_role requires member_id/role before entering commands.run.
        return {"member_id": world.actor.pk, "role": "volunteer"}
    if isinstance(serializer, PostingWriteSerializer) and "posting_id" not in bindings:
        # save_posting requires role/title/open/close; closing may not exceed Event.
        return {"role": "volunteer", "title": "D02 posting",
                "opens_at": event.starts_at.isoformat(), "closes_at": event.ends_at.isoformat()}
    if isinstance(serializer, ShiftWriteSerializer) and "shift_id" not in bindings:
        # save_shift requires posting, task, interval and signup deadline.
        posting = local_row(EventRolePosting, world)
        return {"posting_id": posting.pk, "task": "D02 shift",
                "starts_at": event.starts_at.isoformat(), "ends_at": event.ends_at.isoformat(),
                "signup_deadline": (event.starts_at - timedelta(minutes=1)).isoformat()}
    return {}
