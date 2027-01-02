"""MACH-FINISH-2 helpers shared by the `*_mf2.py` machine-cell tests."""
from apps.machines.models import Machine
from tests.modules.switch_matrix_object_helpers import client_for


def retire(machine):
    """A retired machine: inactive and offline (decision 1136(a))."""
    Machine.objects.filter(pk=machine.pk).update(is_active=False, status="offline")


def staff_client(w):
    return client_for(w.actor, w.space, False)
