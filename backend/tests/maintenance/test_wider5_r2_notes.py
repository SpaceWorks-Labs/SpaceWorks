"""wider-5 round 2 F2 without a database: the notes are blanked with the contact details."""
from rest_framework import serializers

from apps.maintenance.repairs.serializers_contacts import TechnicianContactSerializer


def test_notes_are_blank_for_a_person_outside_the_unit(monkeypatch):
    row = {"outside_my_unit": True, "email": "far@example.test", "phone": "", "telegram_handle": "", "notes": "555-0100"}
    monkeypatch.setattr(serializers.ModelSerializer, "to_representation", lambda self, instance: dict(instance))
    assert TechnicianContactSerializer().to_representation(row)["notes"] == ""
