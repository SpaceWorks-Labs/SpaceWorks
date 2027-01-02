"""DB-free tests for classifying HEAD recording differences."""

from unittest import TestCase

from .compare import compare


CASE_IDS = tuple(f"command-ack-POST-printer/on/{target}/16"
                 for target in ("unknown", "hidden", "addressed", "other-binding"))
VALIDATION_BODY = b'{"non_field_errors":["An object is required."]}'


def _records():
    head = {case_id: {"case_id": case_id, "exception": {"class": "ValueError", "message": "invalid input"}}
            for case_id in CASE_IDS}
    current = {case_id: {"case_id": case_id, "status": 400, "body_bytes": VALIDATION_BODY, "side_effects": {}}
               for case_id in CASE_IDS}
    return head, current


class TestHeadCrash(TestCase):
    def test_identical_validation_responses_are_counted(self):
        head, current = _records()
        # A different input can still report an independent R4 difference.
        unknown = "command-ack-POST-printer/on/unknown/17"
        other_binding = "command-ack-POST-printer/on/other-binding/17"
        current[unknown] = {"case_id": unknown, "status": 404, "body_bytes": b"{}", "side_effects": {}}
        current[other_binding] = {**current[unknown], "case_id": other_binding}
        head[unknown] = current[unknown]
        head[other_binding] = {**current[other_binding], "status": 409}
        messages = []

        self.assertEqual(compare(head, current, report=messages.append), 0)
        self.assertEqual({line.split()[1].removesuffix(":") for line in messages if line.startswith("HEAD_CRASH ")},
                         set(CASE_IDS))
        self.assertEqual(messages[-1], "6 paired cases, 1 R4 differences, 4 HEAD_CRASH, 0 MODULE_OFF, "
                                       "0 AUDIT_ADDED, 0 failures")

    def test_unchanged_target_with_different_response_blocks_the_entire_input(self):
        for outcome in ({"body_bytes": b'{"non_field_errors": ["An object is required."]}'}, {"status": 500}):
            with self.subTest(outcome=outcome):
                head, current = _records()
                other_binding = CASE_IDS[-1]
                current[other_binding].update(outcome)
                head[other_binding] = current[other_binding]
                messages = []

                self.assertEqual(compare(head, current, report=messages.append), 1)
                self.assertEqual({line for line in messages if line.startswith("DIFF ")},
                                 {f"DIFF {case_id}" for case_id in CASE_IDS[:-1]})
                self.assertEqual(messages[-1], "4 paired cases, 0 R4 differences, 0 HEAD_CRASH, 0 MODULE_OFF, "
                                               "0 AUDIT_ADDED, 3 failures")

    def test_uniform_responses_outside_the_accepted_outcome_stay_diffs(self):
        for outcome in (
            {"status": 500},
            {"body_bytes": b'{"code":"invalid_input"}'},
            {"side_effects": {"audit.AuditLog": {"created": [{"action": "request.updated"}]}}},
        ):
            with self.subTest(outcome=outcome):
                head, current = _records()
                for row in current.values():
                    row.update(outcome)
                messages = []

                self.assertEqual(compare(head, current, report=messages.append), 1)
                self.assertEqual({line for line in messages if line.startswith("DIFF ")},
                                 {f"DIFF {case_id}" for case_id in CASE_IDS})
                self.assertEqual(messages[-1], "4 paired cases, 0 R4 differences, 0 HEAD_CRASH, 0 MODULE_OFF, "
                                               "0 AUDIT_ADDED, 4 failures")

    def test_missing_case_still_fails_when_other_cases_are_accepted(self):
        head, current = _records()
        missing = "command-ack-POST-printer/on/unknown/17"
        head[missing] = {**head[CASE_IDS[0]], "case_id": missing}
        messages = []

        self.assertEqual(compare(head, current, report=messages.append), 1)
        self.assertIn(f"MISSING {missing}: absent from current", messages)
        self.assertEqual(messages[-1], "4 paired cases, 0 R4 differences, 4 HEAD_CRASH, 0 MODULE_OFF, "
                                       "0 AUDIT_ADDED, 1 failures")


class TestIntegrationRefusal(TestCase):
    def test_r4_requires_the_same_single_refusal_audit_as_the_unknown_target(self):
        prefix = "integration-job-report-POST-printer/on/"
        unknown, hidden = f"{prefix}unknown/start", f"{prefix}other-binding/start"
        outcome = {
            "status": 409,
            "body_bytes": b'{"detail":"This job is not in the device\'s queue.","code":"job_unknown"}',
            "side_effects": {
                "audit.AuditLog": {"added": [{"action": "machine_service.agent_report_refused"}], "removed": []},
            },
        }
        current = {cid: {"case_id": cid, **outcome} for cid in (unknown, hidden)}
        head = {**current, hidden: {"case_id": hidden, "status": 200, "body_bytes": b"{}", "side_effects": {}}}
        messages = []
        self.assertEqual(compare(head, current, report=messages.append), 0)
        self.assertEqual(messages[-1], "2 paired cases, 1 R4 differences, 0 HEAD_CRASH, 0 MODULE_OFF, "
                                       "0 AUDIT_ADDED, 0 failures")

        current[hidden]["side_effects"] = {}
        messages = []
        self.assertEqual(compare(head, current, report=messages.append), 1)
        self.assertIn(f"DIFF {hidden}", messages)


class TestModuleOff(TestCase):
    def test_closed_session_gate_must_match_every_target_without_effects(self):
        prefix = "adapter-session-start-POST-adapter/machines.sessions/"
        missing, hidden, addressed = (f"{prefix}{kind}/0" for kind in ("unknown", "hidden", "addressed"))
        body = b'{"detail":"Not found.","code":"not_found"}'
        current = {cid: {"case_id": cid, "status": 404, "body_bytes": body, "side_effects": {}}
                   for cid in (missing, hidden, addressed)}
        head = {**current, addressed: {**current[addressed], "status": 200, "body_bytes": b"{}"}}
        messages = []
        self.assertEqual(compare(head, current, report=messages.append), 0)
        self.assertEqual(messages[-1], "3 paired cases, 0 R4 differences, 0 HEAD_CRASH, 1 MODULE_OFF, "
                                       "0 AUDIT_ADDED, 0 failures")

        for change in ({"body_bytes": b"{}"}, {"side_effects": {"audit.AuditLog": {"added": [{}]}}}):
            with self.subTest(change=change):
                candidate = {**current, hidden: {**current[hidden], **change}}
                # Include an agreeing target with different wire bytes or unexpected effects.
                baseline = {**head, hidden: candidate[hidden]}
                messages = []
                self.assertEqual(compare(baseline, candidate, report=messages.append), 1)
                self.assertIn(f"DIFF {addressed}", messages)


class TestAuditAdded(TestCase):
    def setUp(self):
        prefix = "adapter-command-lease-POST-adapter/machines.integrations.diagnostics/"
        self.addressed, self.empty = f"{prefix}addressed/0", f"{prefix}empty/0"
        self.audit_model = "audit.AuditLog"
        self.command_model = "devices.AdapterCommand"
        self.audit = {"action": "devices.adapter_command_delivery_failed"}
        command_change = {
            "added": [{"id": 1, "status": "failed", "result_code": "capability_switched_off"}],
            "removed": [{"id": 1, "status": "queued", "result_code": ""}],
        }
        response = {"status": 200, "body_bytes": b'{"command":null}'}
        effects = {self.command_model: command_change}
        self.head = {
            self.empty: {"case_id": self.empty, **response, "side_effects": {}},
            self.addressed: {"case_id": self.addressed, **response, "side_effects": effects},
        }
        self.current = {**self.head, self.addressed: {**self.head[self.addressed], "side_effects": {
            **effects, self.audit_model: {"added": [self.audit], "removed": []},
        }}}

    def assert_diff(self, *cases):
        messages = []
        self.assertEqual(compare(self.head, self.current, report=messages.append), 1)
        self.assertEqual({line for line in messages if line.startswith("DIFF ")},
                         {f"DIFF {case_id}" for case_id in cases})
        self.assertEqual(messages[-1], "2 paired cases, 0 R4 differences, 0 HEAD_CRASH, 0 MODULE_OFF, "
                                       f"0 AUDIT_ADDED, {len(cases)} failures")

    def test_append_only_audit_on_addressed_target_is_counted(self):
        messages = []
        self.assertEqual(compare(self.head, self.current, report=messages.append), 0)
        self.assertEqual(messages, [
            f"AUDIT_ADDED {self.addressed}: appended audit on the addressed target [decision 1975]",
            "2 paired cases, 0 R4 differences, 0 HEAD_CRASH, 0 MODULE_OFF, 1 AUDIT_ADDED, 0 failures",
        ])

    def test_missing_head_effect_stays_diff(self):
        del self.current[self.addressed]["side_effects"][self.command_model]
        self.assert_diff(self.addressed)

    def test_missing_copy_of_a_head_audit_stays_diff(self):
        queued = {"action": "devices.adapter_command_queued"}
        self.head[self.addressed]["side_effects"][self.audit_model] = {"added": [queued, queued], "removed": []}
        self.current[self.addressed]["side_effects"][self.audit_model]["added"].append(queued)
        self.assert_diff(self.addressed)

    def test_non_allowlisted_extra_table_stays_diff(self):
        self.current[self.addressed]["side_effects"]["devices.AdapterEvent"] = {
            "added": [{"event_type": "diagnostics"}], "removed": [],
        }
        self.assert_diff(self.addressed)

    def test_audit_removal_stays_diff(self):
        self.current[self.addressed]["side_effects"][self.audit_model]["removed"].append({
            "action": "devices.adapter_command_queued",
        })
        self.assert_diff(self.addressed)

    def test_wire_changes_stay_diffs(self):
        outcome = self.current[self.addressed]
        for change in ({"body_bytes": b'{"command": null}'}, {"status": 201}):
            with self.subTest(change=change):
                self.current[self.addressed] = {**outcome, **change}
                self.assert_diff(self.addressed)

    def test_extra_audit_on_peer_target_stays_diff(self):
        self.current[self.empty] = {**self.current[self.empty], "side_effects": {
            self.audit_model: {"added": [self.audit], "removed": []},
        }}
        self.assert_diff(self.addressed, self.empty)

    def test_kiosk_receipt_is_counted_when_a_peer_loses_head_effects(self):
        prefix = "adapter-kiosk-issue-POST-adapter/on/"
        addressed, disabled = f"{prefix}addressed/kiosk-proof", f"{prefix}disabled-binding/kiosk-proof"
        response = {"status": 201, "body_bytes": b'{"status":"checked_out"}'}
        checked_out = {"action": "public_tool.checked_out"}
        receipt = {"action": "devices.adapter_kiosk_handover"}
        effects = {self.audit_model: {"added": [checked_out], "removed": []}}
        head = {case_id: {"case_id": case_id, **response, "side_effects": effects} for case_id in (addressed, disabled)}
        current = {
            addressed: {**head[addressed], "side_effects": {
                self.audit_model: {"added": [receipt, checked_out], "removed": []},
            }},
            disabled: {"case_id": disabled, "status": 404,
                       "body_bytes": b'{"detail":"Not found.","code":"not_found"}', "side_effects": {}},
        }
        messages = []

        self.assertEqual(compare(head, current, report=messages.append), 1)
        self.assertIn(f"AUDIT_ADDED {addressed}: appended audit on the addressed target [decision 1975]", messages)
        self.assertIn(f"DIFF {disabled}", messages)
        self.assertEqual(messages[-1], "2 paired cases, 0 R4 differences, 0 HEAD_CRASH, 0 MODULE_OFF, "
                                       "1 AUDIT_ADDED, 1 failures")
