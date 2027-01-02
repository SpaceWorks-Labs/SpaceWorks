"""GAP-MACH2B: member-side actors for the GAP-MACH2 machine worlds (decision 1168 foreign == missing).

``member_worlds()`` extends ``sweep_tenancy_world_gmach.worlds()``: both tenants also get supervised-session objects and a
machine-type template, and the acting client is the HOME job owner (a plain member), so a control call on a home object
is a real, ungated call while the same call on a foreign object must be the concealed refusal.
"""
from datetime import timedelta

from django.utils import timezone

from apps.machines.models import (
    MachineAccessGrant, MachineServiceRequest, MachineTypeTemplate, SupervisedParticipant, SupervisedSession, SupervisedUse,
)
from tests.flows.sweep_tenancy_world_gmach import worlds
from tests.modules.switch_matrix_object_helpers import client_for


def _extend(side, prefix, tokens):
    w = side.w
    w.space.enabled_features = sorted(set(w.space.enabled_features) | {"machines.supervised_sessions"})
    w.space.save(update_fields=["enabled_features"])
    owner = MachineServiceRequest.objects.get(pk=side.ids["job"]).member
    # Only a person with access to the machine may keep supervising on it.
    MachineAccessGrant.objects.create(makerspace=w.space, member=owner, machine=w.machines[0], granted_by=w.staff)
    instructor = SupervisedSession.objects.create(makerspace=w.space, machine=w.machines[0], instructor=owner,
                                                  opened_at=timezone.now() - timedelta(minutes=10))
    SupervisedParticipant.objects.create(session=instructor, user=owner, added_by=owner, added_at=timezone.now())
    use = SupervisedUse.objects.create(session=instructor, user=owner, instructor=owner,
                                       started_at=timezone.now() - timedelta(minutes=2))
    from apps.payments.models import Payment
    from tests.return_helpers import make_accepted_request, make_product
    w.space.enabled_features = sorted(set(w.space.enabled_features) | {"inventory.repairs"})
    w.space.save(update_fields=["enabled_features"])
    payment = Payment.objects.create(makerspace=w.space, member=owner, created_by=owner, amount="5.00", currency="usd",
                                     subject_type=Payment.SubjectType.MACHINE_SERVICE_REQUEST,
                                     subject_id=side.ids["job"], status="pending")
    loan = make_accepted_request(w.space, make_product(w.space, f"{prefix} loan tool"), 1)
    tokens.update({f"{prefix}:payment": payment.pk, f"{prefix}:request": loan.pk, f"{prefix}:slug": w.space.slug})
    MachineTypeTemplate.objects.create(makerspace=w.space, key=f"{prefix}-only-template", name=f"{prefix} template", spec={"version": 1})
    tokens.update({f"{prefix}:supsession": instructor.pk, f"{prefix}:supuse": use.pk, f"{prefix}:supuser": owner.pk,
                   f"{prefix}:tkey": f"{prefix}-only-template", f"{prefix}:owner": owner.pk})
    return owner


def member_worlds():
    home, foreign, tokens, staff_client = worlds()
    owner = _extend(home, "home", tokens)
    _extend(foreign, "foreign", tokens)
    from apps.integrations.email_templates_registry import REGISTRY
    tokens.update({"stream": "maintenance", "audience": "staff",
                   "key": sorted(k for (st, a, k) in REGISTRY if st == "maintenance" and a == "staff")[0]})
    return home, foreign, tokens, client_for(owner, home.w.space, False), staff_client
