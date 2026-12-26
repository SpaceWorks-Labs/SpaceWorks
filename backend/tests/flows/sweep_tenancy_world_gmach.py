"""Two real machine-side tenants for the GAP-MACH2 tenancy sweeps: a HOME space with a manager, and a FOREIGN space.

build(slug) creates one of each machine-side object in a tenant; worlds() returns both sides, the token table
({"home:<kind>": id, "foreign:<kind>": id, "home_makerspace": id, "foreign_makerspace": id}) and the home staff client.
"""
from datetime import timedelta
from types import SimpleNamespace

from django.utils import timezone

from apps.machines.models import (
    CertificationType, Machine, MachineConsumablePool, MachineDocument, MachineJobBatch, MachineOperator, MachineSession,
    ServiceRequestFile,
)
from apps.machines.models_usage import MachineConsumable
from tests.machines import session_helpers
from tests.modules.switch_matrix_helpers import LIVE_FEATURES, MODULE_KEYS
from tests.machines.eta_helpers import job, world
from tests.modules.switch_matrix_object_helpers import client_for
from tests.rbac_f6_helpers import community_member
from tests.return_helpers import make_product


def build(slug):
    w = world(slug, machines=2, membership=True)
    session_helpers.features(w.space, session_helpers.FEATURES)
    w.space.enabled_modules = sorted(set(w.space.enabled_modules) | set(MODULE_KEYS))
    w.space.enabled_features = sorted(set(w.space.enabled_features) | set(LIVE_FEATURES))
    w.space.save(update_fields=["enabled_modules", "enabled_features"])
    member = community_member(w.space, "maker").user
    # Module-scoped worlds are built before conftest's `open_new_machines`, so open them here (decision 319).
    Machine.objects.filter(pk__in=[row.pk for row in w.machines]).update(open_to_all_members=True)
    for row in w.machines:
        row.open_to_all_members = True
    machine = w.machines[0]
    doc = MachineDocument.objects.create(machine=machine, doc_type="manual", object_key=f"docs/{slug}/m.pdf",
                                         original_filename="m.pdf", content_type="application/pdf", uploaded_by=w.staff)
    consumable = MachineConsumable.objects.create(machine=machine, measurement="count", product=make_product(w.space, "Filter"),
                                                  remaining=5, created_by=w.staff)
    operator = community_member(w.space, "operator").user
    MachineOperator.objects.create(machine=machine, user=operator, access_level="operate", assigned_by=w.staff)
    pool = MachineConsumablePool.objects.create(makerspace=w.space, machine_type=w.kind, material="PLA",
                                                initial_grams=1000, remaining_grams=1000)
    request = job(w, "Retained job", member=member)
    file = ServiceRequestFile.objects.create(service_request=request, makerspace=w.space, machine=machine,
                                             kind="attachment", object_key=f"files/{slug}/f.pdf", owner_user_id=member.pk)
    session = MachineSession.objects.create(makerspace=w.space, machine=w.machines[1], machine_type=w.kind, member=member,
                                            source="member_qr", started_at=timezone.now() - timedelta(minutes=3))
    batch = MachineJobBatch.objects.create(makerspace=w.space, machine=w.machines[1], started_by=w.staff)
    certtype = CertificationType.objects.create(makerspace=w.space, machine_type=w.kind, name="Retained induction")
    ids = extras(w, slug, machine, member)
    ids |= {"machine": machine.pk, "document": doc.pk, "consumable": consumable.pk, "operator_user": operator.pk,
           "pool": pool.pk, "job": request.pk, "file": file.pk, "session": session.pk, "batch": batch.pk,
           "mtype": w.kind.pk, "certtype": certtype.pk}
    return SimpleNamespace(w=w, ids=ids)


def extras(w, slug, machine, member):
    """Maintenance, warranty and presence objects of the same tenant (decision 1168 sweeps for those modules)."""
    from datetime import date
    from uuid import uuid4

    from apps.maintenance.incidents.models import Incident, IncidentAction
    from apps.maintenance.models import MaintenanceLog, MaintenanceLogDocument, MaintenanceSchedule
    from apps.maintenance.models_work_orders import WorkOrder
    from apps.maintenance.repairs.models_contacts import TechnicianContact
    from apps.maintenance.repairs.models_issues import IssueReport
    from apps.presence.models_anthias import AnthiasPlayer
    from apps.presence.models_display import DisplayScreen
    from apps.warranty.models import Warranty, WarrantyDocument

    when = timezone.now()
    schedule = MaintenanceSchedule.objects.create(machine=machine, description="Lubricate", interval_days=30,
                                                  next_due=date.today() + timedelta(days=5), created_by=w.staff)
    log = MaintenanceLog.objects.create(machine=machine, performed_by=w.staff, summary="Retained service")
    logdoc = MaintenanceLogDocument.objects.create(log=log, object_key=f"mlog/{slug}/d.pdf", size_bytes=10, uploaded_by=w.staff)
    order = WorkOrder.objects.create(makerspace=w.space, subject_type="machine", machine=machine, title="Fix")
    tech = TechnicianContact.objects.create(makerspace=w.space, kind="external", name="Tech", email=f"{slug}-t@example.test")
    incident = Incident.objects.create(makerspace=w.space, reporter=w.staff, title="Slip", area="other")
    action = IncidentAction.objects.create(incident=incident, description="Inspect")
    issue = IssueReport.objects.create(makerspace=w.space, area="machines", subject_type="machine", machine=machine,
                                       source="staff", title="Dead", description="No beam", state="assigned", work_order=order)
    warranty = Warranty.objects.create(makerspace=w.space, machine=machine)
    wdoc = WarrantyDocument.objects.create(warranty=warranty, object_key=f"warr/{slug}/d.pdf", original_filename="d.pdf",
                                           content_type="application/pdf", size_bytes=10, uploaded_by=w.staff)
    player = AnthiasPlayer.objects.create(makerspace=w.space, name="Lobby TV", host_url="http://192.168.1.20")
    screen = DisplayScreen.objects.create(makerspace=w.space, token_digest=uuid4().hex + uuid4().hex, code_expires_at=when,
                                          name="Screen", panels=["here_now"], layout="playlist",
                                          slide_seconds={"here_now": 20}, claimed_at=when)
    from apps.machines.consumable_profiles import Unit
    from apps.machines.models_consumable_profiles import MachineTypeConsumable
    from apps.machines.models_materials import MachineMaterial
    from apps.machines.models_type_setup import MachineTypeDocument

    material = MachineMaterial.objects.create(makerspace=w.space, machine_type=w.kind, name="Retained birch", colours=["Natural"])
    tconsumable = MachineTypeConsumable.objects.create(makerspace=w.space, machine_type=w.kind, key="sheet", name="Sheet",
                                                       unit=Unit.values[0])
    tdoc = MachineTypeDocument.objects.create(makerspace=w.space, machine_type=w.kind, title="Manual",
                                              object_key=f"tdocs/{slug}/m.pdf", original_filename="m.pdf",
                                              content_type="application/pdf")
    return {"material": material.pk, "tconsumable": tconsumable.pk, "tdoc": tdoc.pk, "schedule": schedule.pk, "log": log.pk, "logdoc": logdoc.pk, "order": order.pk, "tech": tech.pk,
            "incident": incident.pk, "incident_action": action.pk, "issue": issue.pk, "warranty_machine": machine.pk,
            "warranty_doc": wdoc.pk, "warranty": warranty.pk, "player": player.pk, "screen": screen.pk}


def worlds():
    home, foreign = build("sweep-mach-home"), build("sweep-mach-foreign")
    tokens = {"home_makerspace": home.w.space.pk, "foreign_makerspace": foreign.w.space.pk}
    for prefix, side in (("home", home), ("foreign", foreign)):
        tokens.update({f"{prefix}:{k}": v for k, v in side.ids.items()})
    return home, foreign, tokens, client_for(home.w.staff, home.w.space, False)
