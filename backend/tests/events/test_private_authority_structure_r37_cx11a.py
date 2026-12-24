"""Mutation proofs: decryption and present-but-incomplete policies cannot escape."""
import pytest

from tests.events.preparation_inventory_r16 import EVENTS, inventory, preparation_admission_failures
from tests.events.test_authority_structure_r35_cx11a import authority_admission_failures
from tests.events.test_key_preparation_structure_r16_cx11a import _declared_capabilities

pytestmark = pytest.mark.area_events


@pytest.mark.parametrize("command", ["services_checkin.mark_attended_with_event", "services_checkin_roster.issue_roster",
                                     "orders_claims._claim", "transfers._accept"])
def test_each_private_source_requires_its_shared_table_entry(command):
    declared = _declared_capabilities()
    declared.pop(command)
    failures = authority_admission_failures(declared)
    assert any(row[-1] == "unregistered command" for row in failures)


@pytest.mark.parametrize("relative,original,replacement,reason", [
    ("services_preflight.py", "        attendance_admission(target,", "        unreviewed(target,", "missing addressed source admission"),
    ("services_preflight.py", "        roster_admission(target,", "        unreviewed(target,", "missing addressed source admission"),
    ("services_checkin.py", "    attendance_admission(event,", "    unreviewed(event,", "missing locked source admission"),
    ("services_checkin_sync.py", "                lease=lease,\n                source_revalidate=source_revalidate,\n                intent_sha256=intent,",
     "                lease=None,\n                source_revalidate=source_revalidate,\n                intent_sha256=intent,", "missing verified sync lease"),
    ("badge_prints.py", "if not sync_is_open(lease):", "if False:", "incomplete lease policy"),
    ("services_checkin.py", "        source_revalidate(event)", "        None", "incomplete addressed source policy"),
    ("services_checkin.py", "station_version=station_version, lease=lease, source_revalidate=source_revalidate, intent_sha256=intent_sha256)",
     "station_version=station_version, lease=None, source_revalidate=source_revalidate, intent_sha256=intent_sha256)", "missing locked lease forwarding"),
    ("views_checkin_station.py", "station_version=credential.version,\n                source_revalidate=source_revalidate,",
     "station_version=credential.version,", "missing authenticated roster source"),
    ("views_checkin_station.py", 'badge_receipts=serializer.validated_data.get("badge_receipts"),\n                source_revalidate=source_revalidate,',
     'badge_receipts=serializer.validated_data.get("badge_receipts"),', "missing authenticated sync source"),
    ("services_checkin_roster.py", 'event_authority.require(fresh_actor(actor), event, "check_in")', "None", "incomplete addressed source policy"),
    ("orders_claims.py", "    require_claim_standing(seat, actor,", "    unreviewed(seat, actor,", "incomplete locked claimant policy"),
    ("transfers.py", "    require_recipient(transfer, actor)", "    None", "incomplete locked transfer policy"),
])
def test_complete_private_source_policies_are_inspected(relative, original, replacement, reason):
    text = (EVENTS / relative).read_text(encoding="utf-8-sig")
    assert text.count(original) == 1
    changed = text.replace(original, replacement, 1)
    failures = authority_admission_failures(_declared_capabilities(), {relative: changed})
    assert any(row[-1] == reason for row in failures), failures


@pytest.mark.parametrize("relative,original,replacement", [
    ("services_preflight.py", '    require_module(target.makerspace, "events")',
     '    private = transfer.to_email\n    require_module(target.makerspace, "events")'),
    ("orders_claims.py", '    seat = open_claim(token, user)', '    seat = open_claim(token, user)\n    private = seat.attendee_email'),
    ("orders_claims.py", '    require_feature(event, "events.orders")',
     '    private = seat.attendee_email\n    require_feature(event, "events.orders")'),
    ("transfers.py", "    require_transfers(row)\n    event = row.event",
     "    private = transfer.to_email\n    require_transfers(row)\n    event = row.event"),
    ("services_checkin_roster.py", "    locked = services._locked_event(event.pk)",
     "    private = minimum_roster(event)\n    locked = services._locked_event(event.pk)"),
])
def test_decryption_before_admission_fails_even_without_a_key_preparation_call(relative, original, replacement):
    text = (EVENTS / relative).read_text(encoding="utf-8-sig")
    assert text.count(original) == 1
    changed = text.replace(original, replacement, 1)
    failures = preparation_admission_failures(_declared_capabilities(), {relative: changed})
    assert any(row[-1] == "private read before complete admission" for row in failures), failures


def test_inventory_includes_implicit_roster_name_and_recipient_address_reads():
    found = inventory()
    read = "apps.encryption.mappers.ScopedPiiModelMixin.__getattribute__"
    for name in ("checkin_roster.minimum_roster", "badge_desk.rows", "transfers.require_recipient", "orders_claims.require_claimant"):
        assert read in found[name]
    assert "checkin_roster.minimum_roster" in found["services_checkin_roster.issue_roster"]
