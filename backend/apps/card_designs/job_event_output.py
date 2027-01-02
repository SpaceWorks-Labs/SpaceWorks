from .models import CardJob


def complete(job, result, finish):
    """Publish an event badge job's file and record its print receipts in one boundary."""
    from apps.events.badge_prints import receipt_admission, record_bulk
    from apps.events.id_cards import require_live_output
    from apps.events.models import Event
    from apps.events.services_write_boundary import write_boundary
    event = Event.objects.get(pk=job.scope_id, makerspace_id=job.makerspace_id)
    def revalidate(fresh):
        receipt_admission(fresh, actor=job.requested_by, method="bulk")
        require_live_output(fresh)
    with write_boundary(event, lock_only_tenants=(),
        pii_tenants=(event.makerspace_id,), write_tenants=(event.makerspace_id,),
        actor=job.requested_by, command="badge_prints.record_receipts",
        revalidate=revalidate, prepare_private=False) as actor:
        if finish(job, CardJob.State.SUCCEEDED, result=result):
            fresh = Event.objects.select_related("makerspace").get(pk=event.pk)
            record_bulk(fresh, actor, job=job)
            return True
    return False
