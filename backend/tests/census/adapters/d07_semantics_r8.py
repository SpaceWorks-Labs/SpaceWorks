"""D07 close round 8: wire-grammar facts the serializers declare as free text but the service refuses.

Every value is a fact the real writer requires (an enum member, an allowed upload MIME, a member id of the
local space). They are inputs only: the serializer and the service still validate them, and no permission or
error oracle is derived from them. Each entry names the writer that refuses the free-text sample.
"""


def r8_values(serializer, world):
    from apps.machines.models_catalog import Machine
    from apps.machines.models_usage import MachineErrorLog
    from apps.machines.serializers_actions import DocumentPresignSerializer, LogErrorSerializer, SetStatusSerializer
    from apps.machines.serializers_sessions import SessionAssignSerializer
    from apps.bookings.serializers_admin_actions import SpaceImagePresignRequestSerializer

    if isinstance(serializer, LogErrorSerializer):  # services.log_error: MachineErrorLog.Severity.values
        return {"severity": MachineErrorLog.Severity.INFO}
    if isinstance(serializer, SetStatusSerializer):  # services.set_status: Machine.Status.values
        return {"status": Machine.Status.MAINTENANCE}
    if isinstance(serializer, SessionAssignSerializer):  # views._member(active=True): the actor's own active membership
        return {"member_id": world.actor.pk, "reason": "D07 census assignment"}
    if isinstance(serializer, SpaceImagePresignRequestSerializer):  # shared.ext_for: an allowed image MIME
        return {"content_type": "image/png", "filename": "census.png", "size": 128}
    if isinstance(serializer, DocumentPresignSerializer):  # shared.ext_for: a document MIME
        return {"content_type": "application/pdf", "filename": "census.pdf", "size": 128}
    return {}
