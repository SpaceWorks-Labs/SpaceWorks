"""GAP-MACH3 (decisions 1150/1169): the closed states of the machine warranty PUT.

A retired machine and an already-expired warranty are the two closed states of `admin-machine-warranty`.
Neither blocks a correction: the warranty is a record about the machine, not a live service on it.
"""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.machines.models import Machine
from apps.warranty.models import Warranty
from tests.return_helpers import authenticated_client, make_member, make_space
from tests.test_warranty import attach_machine_warranty, make_machine, warranty_payload

pytestmark = pytest.mark.django_db


def _world(slug):
    space = make_space(slug)
    manager = make_member(f"{slug}-mgr", space)
    machine = make_machine(space, name="Laser")
    return authenticated_client(manager), machine, reverse("admin-machine-warranty", kwargs={"pk": machine.id})


def test_put_on_a_retired_machine_still_records_the_warranty_and_audits_it():
    client, machine, url = _world("gmach3-war-retired")
    Machine.objects.filter(pk=machine.pk).update(is_active=False)
    response = client.put(url, warranty_payload(vendor_name="Retired Vendor"), format="json")
    assert response.status_code == 200
    assert response.data["vendor_name"] == "Retired Vendor"
    assert Warranty.objects.get(machine=machine).vendor_name == "Retired Vendor"
    assert AuditLog.objects.filter(action="warranty.created", makerspace=machine.makerspace).count() == 1


def test_put_on_an_expired_warranty_updates_it_in_place_and_reports_expired():
    client, machine, url = _world("gmach3-war-expired")
    today = timezone.localdate()
    attach_machine_warranty(
        machine, purchased_on=today - timedelta(days=400), warranty_expires_on=today - timedelta(days=5),
    )
    response = client.put(url, warranty_payload(
        purchased_on=str(today - timedelta(days=400)),
        warranty_expires_on=str(today - timedelta(days=2)),
        vendor_name="Expired Vendor",
    ), format="json")
    assert response.status_code == 200
    assert response.data["status"] == "expired"
    assert Warranty.objects.filter(machine=machine).count() == 1
    assert Warranty.objects.get(machine=machine).vendor_name == "Expired Vendor"
    assert AuditLog.objects.filter(action="warranty.updated", makerspace=machine.makerspace).count() == 1
