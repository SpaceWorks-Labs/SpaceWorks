"""Frozen adapter route contracts; expanded constants have no runtime imports."""
import re

from django.utils.translation import gettext
from rest_framework.exceptions import APIException
from .schema import CODE, EPOCH, UUID, errors as schema_errors, obj, text

# 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/services_adapter_core.py
MAX_ITEMS = 50


class AdapterError(APIException):
    """A typed refusal: ``{"detail", "code"}`` with a stable, documented code (docs/device-adapters/errors.md)."""

    status_code = 400
    default_code = "adapter_error"

    def __init__(self, code, detail, *, status_code=None, **extra):
        super().__init__({"detail": detail, "code": code, **extra}, code)
        self.default_code = code
        if status_code:
            self.status_code = status_code


def check(schema, value, *, label="body"):
    """Validate against the SAME schema dict that is published under docs/device-adapters/schemas."""
    problems = schema_errors(schema, value)
    if problems:
        raise AdapterError("invalid_payload", gettext("The %(what)s does not match the contract.") % {"what": label},
                           errors=problems[:10])
    return value


TIME_NONCE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


# 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/services_adapter_commands.py
ACK = obj({"lease_token": text(128, minLength=32), "outcome": {"type": "string", "enum": ["succeeded", "failed"]},
           "result_code": CODE}, ["lease_token", "outcome"])


# 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/services_adapter_status.py
STATUS_BODY = obj({"items": {"type": "array", "maxItems": MAX_ITEMS, "items": {"type": "object"}}}, ["items"])


EVENT_VALUE = {"type": ["string", "number", "boolean", "object"], "maxLength": 512, "minimum": -1000000000,
               "maximum": 1000000000, "maxProperties": 20}


EVENT_ITEM = obj({"operation_id": UUID, "binding_id": UUID, "type": {"type": "string", "maxLength": 48},
                  "observed_at": EPOCH,
                  "data": {"type": "object", "maxProperties": 20, "additionalProperties": EVENT_VALUE}},
                 ["operation_id", "type", "observed_at", "data"])


EVENTS_BODY = obj({"events": {"type": "array", "maxItems": MAX_ITEMS, "items": {"type": "object"}}}, ["events"])


# 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/adapters/caps/access_cache.py
OFFLINE_DECISION = obj({
    "operation_id": UUID, "binding_id": UUID, "digest": text(64, minLength=64), "allowed": {"type": "boolean"},
    "reason": text(48), "decided_at": EPOCH}, ["operation_id", "binding_id", "allowed", "decided_at"])


OFFLINE_BODY = obj({"decisions": {"type": "array", "maxItems": 100, "items": {"type": "object"}}}, ["decisions"])


SCHEMAS = {
    'command-ack': ACK,
    # 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/adapters/hello.py (HELLO)
    'hello': {'type': 'object',
     'properties': {'protocol_version': {'type': 'integer', 'minimum': 1, 'maximum': 1},
                    'adapter_kind': {'type': 'string',
                                     'enum': ['fdm_printer',
                                              'resin_printer',
                                              'laser',
                                              'cnc',
                                              'generic',
                                              'shelf_pointer',
                                              'label_printer',
                                              'scanner',
                                              'door',
                                              'sensor',
                                              'kiosk']},
                    'vendor': {'type': 'string', 'maxLength': 80},
                    'software_version': {'type': 'string', 'maxLength': 40},
                    'firmware': {'type': 'string', 'maxLength': 40},
                    'health': {'type': 'string', 'enum': ['ok', 'degraded', 'failing']},
                    'capabilities': {'type': 'array',
                                     'items': {'type': 'object',
                                               'properties': {'name': {'type': 'string',
                                                                       'maxLength': 32,
                                                                       'minLength': 1},
                                                              'version': {'type': 'integer',
                                                                          'minimum': 1,
                                                                          'maximum': 99}},
                                               'required': ['name'],
                                               'additionalProperties': False},
                                     'maxItems': 32},
                    'config_version_seen': {'type': 'integer', 'minimum': 0, 'maximum': 1000000000}},
     'required': ['protocol_version', 'adapter_kind', 'capabilities'],
     'additionalProperties': False},
    # 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/adapters/caps/access_authorize.py (REQUEST)
    'access': {'type': 'object',
     'properties': {'binding_id': {'type': 'string', 'format': 'uuid', 'maxLength': 36, 'minLength': 36},
                    'credential': {'type': 'object',
                                   'properties': {'type': {'type': 'string', 'enum': ['card_qr', 'nfc', 'pin']},
                                                  'value': {'type': 'string', 'maxLength': 256, 'minLength': 1},
                                                  'member_number': {'type': 'string', 'maxLength': 40},
                                                  'pin': {'type': 'string', 'maxLength': 12, 'minLength': 1}},
                                   'required': ['type', 'value'],
                                   'additionalProperties': False}},
     'required': ['binding_id', 'credential'],
     'additionalProperties': False},
    # 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/adapters/caps/session.py (START)
    'session-start': {'type': 'object',
     'properties': {'binding_id': {'type': 'string', 'format': 'uuid', 'maxLength': 36, 'minLength': 36},
                    'credential': {'type': 'object',
                                   'properties': {'type': {'type': 'string', 'enum': ['card_qr', 'nfc', 'pin']},
                                                  'value': {'type': 'string', 'maxLength': 256, 'minLength': 1},
                                                  'member_number': {'type': 'string', 'maxLength': 40},
                                                  'pin': {'type': 'string', 'maxLength': 12, 'minLength': 1}},
                                   'required': ['type', 'value'],
                                   'additionalProperties': False},
                    'event_id': {'type': 'integer', 'minimum': 1, 'maximum': 9007199254740992}},
     'required': ['binding_id', 'credential'],
     'additionalProperties': False},
    # 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/adapters/caps/session.py (STOP)
    'session-stop': {'type': 'object',
     'properties': {'reason': {'type': 'string', 'enum': ['member', 'device', 'idle']},
                    'active_minutes': {'type': 'integer', 'minimum': 0, 'maximum': 100000},
                    'idle_minutes': {'type': 'integer', 'minimum': 0, 'maximum': 100000}},
     'required': [],
     'additionalProperties': False},
    # 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/adapters/caps/usage_log.py (LOG)
    'usage': {'type': 'object',
     'properties': {'operation_id': {'type': 'string', 'format': 'uuid', 'maxLength': 36, 'minLength': 36},
                    'binding_id': {'type': 'string', 'format': 'uuid', 'maxLength': 36, 'minLength': 36},
                    'session_id': {'type': 'integer', 'minimum': 1, 'maximum': 4611686018427387904},
                    'started_at': {'type': 'integer', 'minimum': 0, 'maximum': 4102444800},
                    'ended_at': {'type': 'integer', 'minimum': 0, 'maximum': 4102444800},
                    'active_minutes': {'type': 'integer', 'minimum': 0, 'maximum': 100000},
                    'idle_minutes': {'type': 'integer', 'minimum': 0, 'maximum': 100000},
                    'outcome': {'type': 'string', 'enum': ['completed', 'failed', 'stopped', 'timeout']},
                    'error_code': {'type': 'string', 'format': 'code', 'maxLength': 48},
                    'stop_reason': {'type': 'string',
                                    'enum': ['member',
                                             'staff',
                                             'device',
                                             'max_length',
                                             'idle_timeout',
                                             'deadman',
                                             'offline',
                                             'interlock',
                                             'closing']},
                    'consumptions': {'type': 'array',
                                     'items': {'type': 'object',
                                               'properties': {'machine_consumable_id': {'type': 'integer',
                                                                                        'minimum': 1,
                                                                                        'maximum': 2147483648},
                                                              'quantity': {'type': 'number',
                                                                           'minimum': 0.01,
                                                                           'maximum': 1000000000}},
                                               'required': ['machine_consumable_id', 'quantity'],
                                               'additionalProperties': False},
                                     'maxItems': 32}},
     'required': ['operation_id',
                  'binding_id',
                  'started_at',
                  'ended_at',
                  'active_minutes',
                  'idle_minutes',
                  'outcome'],
     'additionalProperties': False},
    # 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/adapters/caps/job_dispatch.py (ACK)
    'job-ack': {'type': 'object',
     'properties': {'lease_token': {'type': 'string', 'maxLength': 128, 'minLength': 32},
                    'external_job_id': {'type': 'string', 'maxLength': 120, 'minLength': 1}},
     'required': ['lease_token', 'external_job_id'],
     'additionalProperties': False},
    # 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/adapters/caps/job_dispatch.py (PROGRESS)
    'job-progress': {'type': 'object',
     'properties': {'progress_percent': {'type': 'integer', 'minimum': 0, 'maximum': 100},
                    'eta_seconds': {'type': 'integer', 'minimum': 0, 'maximum': 31536000},
                    'observed_at': {'type': 'integer', 'minimum': 0, 'maximum': 4102444800}},
     'required': [],
     'additionalProperties': False},
    # 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/adapters/caps/job_dispatch.py (REPORT)
    'job-report': {'type': 'object',
     'properties': {'operation_id': {'type': 'string', 'format': 'uuid', 'maxLength': 36, 'minLength': 36},
                    'outcome': {'type': 'string', 'enum': ['completed', 'failed']},
                    'actual_minutes': {'type': 'integer', 'minimum': 0, 'maximum': 1000000},
                    'consumptions': {'type': 'array',
                                     'items': {'type': 'object',
                                               'properties': {'machine_consumable_id': {'type': 'integer',
                                                                                        'minimum': 1,
                                                                                        'maximum': 2147483648},
                                                              'quantity': {'type': 'number',
                                                                           'minimum': 0.01,
                                                                           'maximum': 1000000000}},
                                               'required': ['machine_consumable_id', 'quantity'],
                                               'additionalProperties': False},
                                     'maxItems': 32},
                    'profile_consumptions': {'type': 'array',
                                             'items': {'type': 'object',
                                                       'properties': {'key': {'type': 'string',
                                                                              'format': 'code',
                                                                              'maxLength': 48},
                                                                      'quantity': {'type': 'number',
                                                                                   'minimum': 0.001,
                                                                                   'maximum': 1000000000},
                                                                      'attributes': {'type': 'object',
                                                                                     'properties': {'material': {'type': 'string',
                                                                                                                 'maxLength': 100,
                                                                                                                 'minLength': 1},
                                                                                                    'colour': {'type': 'string',
                                                                                                               'maxLength': 100,
                                                                                                               'minLength': 1},
                                                                                                    'thickness': {'type': 'string',
                                                                                                                  'maxLength': 100,
                                                                                                                  'minLength': 1},
                                                                                                    'size': {'type': 'string',
                                                                                                             'maxLength': 100,
                                                                                                             'minLength': 1}},
                                                                                     'required': [],
                                                                                     'additionalProperties': False}},
                                                       'required': ['key', 'quantity'],
                                                       'additionalProperties': False},
                                             'maxItems': 32},
                    'actual_grams': {'type': 'number', 'minimum': 0, 'maximum': 1000000000},
                    'actual_quantity': {'type': 'number', 'minimum': 0, 'maximum': 1000000000},
                    'error_code': {'type': 'string', 'format': 'code', 'maxLength': 48},
                    'failure_reason': {'type': 'string', 'maxLength': 500},
                    'percent_complete': {'type': 'integer', 'minimum': 0, 'maximum': 100}},
     'required': ['operation_id', 'outcome', 'actual_minutes', 'consumptions'],
     'additionalProperties': False},
    # 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/adapters/caps/checkout_kiosk.py (SESSION_START)
    'kiosk-start': {'type': 'object',
     'properties': {'binding_id': {'type': 'string', 'format': 'uuid', 'maxLength': 36, 'minLength': 36},
                    'credential': {'type': 'object',
                                   'properties': {'type': {'type': 'string', 'enum': ['card_qr', 'nfc', 'pin']},
                                                  'value': {'type': 'string', 'maxLength': 256, 'minLength': 1},
                                                  'member_number': {'type': 'string', 'maxLength': 40},
                                                  'pin': {'type': 'string', 'maxLength': 12, 'minLength': 1}},
                                   'required': ['type', 'value'],
                                   'additionalProperties': False}},
     'required': ['binding_id', 'credential'],
     'additionalProperties': False},
    # 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/adapters/caps/checkout_kiosk.py (SCAN)
    'kiosk-scan': {'type': 'object',
     'properties': {'qr_payload': {'type': 'string', 'maxLength': 256, 'minLength': 1}},
     'required': ['qr_payload'],
     'additionalProperties': False},
    # 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/adapters/caps/checkout_kiosk.py (EVIDENCE)
    'kiosk-evidence': {'type': 'object',
     'properties': {'evidence_type': {'type': 'string', 'enum': ['issue', 'return']},
                    'content_type': {'type': 'string', 'maxLength': 64, 'minLength': 3},
                    'size_bytes': {'type': 'integer', 'minimum': 1, 'maximum': 10485760}},
     'required': ['evidence_type', 'content_type'],
     'additionalProperties': False},
    # 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/adapters/caps/checkout_kiosk.py (ISSUE)
    'kiosk-issue': {'type': 'object',
     'properties': {'qr_payload': {'type': 'string', 'maxLength': 256, 'minLength': 1},
                    'evidence_id': {'type': 'integer', 'minimum': 1, 'maximum': 4611686018427387904}},
     'required': ['qr_payload', 'evidence_id'],
     'additionalProperties': False},
    # 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/adapters/caps/checkout_kiosk.py (RETURN)
    'kiosk-return': {'type': 'object',
     'properties': {'qr_payload': {'type': 'string', 'maxLength': 256, 'minLength': 1},
                    'evidence_id': {'type': 'integer', 'minimum': 1, 'maximum': 4611686018427387904},
                    'remark': {'type': 'string', 'maxLength': 1000, 'minLength': 1}},
     'required': ['qr_payload', 'evidence_id', 'remark'],
     'additionalProperties': False},
    # 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/adapters/caps/media_stream.py (SIGNAL)
    'media-signal': {'type': 'object',
     'properties': {'kind': {'type': 'string',
                             'enum': ['offer', 'answer', 'candidate', 'bye', 'ptt_on', 'ptt_off']},
                    'sdp': {'type': 'string', 'maxLength': 16000},
                    'candidate': {'type': 'string', 'maxLength': 2000}},
     'required': ['kind'],
     'additionalProperties': False},
    # 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/adapters/caps/media_snapshot.py (FRAME)
    'media-snapshot': {'type': 'object',
     'properties': {'content_type': {'type': 'string', 'enum': ['image/jpeg']},
                    'data': {'type': 'string', 'maxLength': 700000, 'minLength': 4}},
     'required': ['content_type', 'data'],
     'additionalProperties': False},
    # 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/adapters/caps/media_stream.py (RECORDING)
    'media-recording': {'type': 'object',
     'properties': {'content_type': {'type': 'string', 'maxLength': 64, 'minLength': 3},
                    'size_bytes': {'type': 'integer', 'minimum': 1, 'maximum': 536870912}},
     'required': ['content_type', 'size_bytes'],
     'additionalProperties': False},
    # 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/adapters/caps/artifact_upload.py (REQUEST)
    'artifact-request': {'type': 'object',
     'properties': {'operation_id': {'type': 'string', 'format': 'uuid', 'maxLength': 36, 'minLength': 36},
                    'binding_id': {'type': 'string', 'format': 'uuid', 'maxLength': 36, 'minLength': 36},
                    'kind': {'type': 'string',
                             'enum': ['timelapse',
                                      'thumbnail',
                                      'preview',
                                      'failure_snapshot',
                                      'log_bundle',
                                      'audio_recording']},
                    'content_type': {'type': 'string', 'maxLength': 64, 'minLength': 3},
                    'size_bytes': {'type': 'integer', 'minimum': 1, 'maximum': 268435456},
                    'service_request_id': {'type': 'integer', 'minimum': 1, 'maximum': 1000000000000},
                    'session_id': {'type': 'integer', 'minimum': 1, 'maximum': 1000000000000},
                    'command_id': {'type': 'string', 'format': 'uuid', 'maxLength': 36, 'minLength': 36},
                    'captured_at': {'type': 'integer', 'minimum': 0, 'maximum': 4102444800}},
     'required': ['operation_id', 'binding_id', 'kind', 'content_type', 'size_bytes'],
     'additionalProperties': False},
    # 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/adapters/caps/config_push.py (ACK)
    'config-ack': {'type': 'object',
     'properties': {'version': {'type': 'integer', 'minimum': 1, 'maximum': 1000000000},
                    'outcome': {'type': 'string', 'enum': ['applied', 'rejected']},
                    'detail': {'type': 'string', 'maxLength': 200}},
     'required': ['version', 'outcome'],
     'additionalProperties': False},
}

# 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/adapters/registry.py (capability compositions)
STATUS_PROPS = {
    'status': {'state': {'type': 'string',
               'enum': ['idle',
                        'preparing',
                        'running',
                        'paused',
                        'finished',
                        'failed',
                        'error',
                        'offline',
                        'maintenance']},
     'progress_percent': {'type': 'integer', 'minimum': 0, 'maximum': 100},
     'eta_seconds': {'type': 'integer', 'minimum': 0, 'maximum': 31536000},
     'error_code': {'type': 'string', 'format': 'code', 'maxLength': 48},
     'error_detail': {'type': 'string', 'maxLength': 200},
     'area_clear': {'type': 'boolean'},
     'busy': {'type': 'boolean'},
     'power': {'type': 'string', 'enum': ['on', 'off', 'unknown']},
     'error_codes': {'type': 'array',
                     'maxItems': 8,
                     'items': {'type': 'string',
                               'enum': ['thermal_runaway',
                                        'filament_runout',
                                        'door_open',
                                        'emergency_stop',
                                        'filter_alert',
                                        'comms_lost',
                                        'hardware_fault',
                                        'unknown']}},
     'interlocks': {'type': 'object',
                    'properties': {'enclosure_closed': {'type': ['boolean', 'null']},
                                   'filter_ok': {'type': ['boolean', 'null']},
                                   'estop_ok': {'type': ['boolean', 'null']}},
                    'required': [],
                    'additionalProperties': False},
     'session_ref': {'type': 'string', 'maxLength': 64},
     'clear_token': {'type': 'string', 'maxLength': 64}},
    'telemetry': {'telemetry': {'type': 'object',
                   'properties': {'temperatures': {'type': 'object',
                                                   'maxProperties': 100,
                                                   'additionalProperties': {'type': 'number',
                                                                            'minimum': -100000,
                                                                            'maximum': 100000}},
                                  'metrics': {'type': 'object',
                                              'maxProperties': 100,
                                              'additionalProperties': {'type': 'number',
                                                                       'minimum': -100000,
                                                                       'maximum': 100000}}},
                   'required': [],
                   'additionalProperties': False}},
    'diagnostics': {'diagnostics': {'type': 'object',
                     'properties': {'health': {'type': 'string', 'enum': ['ok', 'degraded', 'failing']},
                                    'firmware': {'type': 'string', 'maxLength': 40},
                                    'uptime_seconds': {'type': 'integer', 'minimum': 0, 'maximum': 1000000000},
                                    'last_error': {'type': 'string', 'format': 'code', 'maxLength': 48}},
                     'required': [],
                     'additionalProperties': False}},
}

EVENT_SCHEMAS = {
    'adapter.note': {'type': 'object',
     'properties': {'message': {'type': 'string', 'maxLength': 200}},
     'required': ['message'],
     'additionalProperties': False},
    'adapter.error': {'type': 'object',
     'properties': {'code': {'type': 'string', 'format': 'code', 'maxLength': 48},
                    'detail': {'type': 'string', 'maxLength': 200}},
     'required': ['code'],
     'additionalProperties': False},
    'job.needs_attention': {'type': 'object',
     'properties': {'job_id': {'type': 'string', 'format': 'uuid', 'maxLength': 36, 'minLength': 36},
                    'reason': {'type': 'string', 'format': 'code', 'maxLength': 48}},
     'required': ['job_id', 'reason'],
     'additionalProperties': False},
    'consumable.level': {'type': 'object',
     'properties': {'slot': {'type': 'string', 'maxLength': 32},
                    'material': {'type': 'string', 'maxLength': 60},
                    'remaining_percent': {'type': 'integer', 'minimum': 0, 'maximum': 100}},
     'required': ['slot', 'remaining_percent'],
     'additionalProperties': False},
    'consumable.runout': {'type': 'object',
     'properties': {'slot': {'type': 'string', 'maxLength': 32},
                    'material': {'type': 'string', 'maxLength': 60}},
     'required': ['slot'],
     'additionalProperties': False},
    'safety.area_cleared': {'type': 'object',
     'properties': {'confirmed': {'type': 'boolean'}},
     'required': ['confirmed'],
     'additionalProperties': False},
    'maintenance.fault': {'type': 'object',
     'properties': {'code': {'type': 'string', 'format': 'code', 'maxLength': 48},
                    'detail': {'type': 'string', 'maxLength': 300},
                    'severity': {'type': 'string', 'enum': ['info', 'warning', 'fault']}},
     'required': ['code', 'severity'],
     'additionalProperties': False},
    'calibration.position': {'type': 'object',
     'properties': {'session_id': {'type': 'string', 'format': 'uuid', 'maxLength': 36, 'minLength': 36},
                    'pose': {'type': 'object',
                             'maxProperties': 20,
                             'additionalProperties': {'type': ['string', 'number', 'boolean', 'null'],
                                                      'maxLength': 512,
                                                      'minimum': -1000000000,
                                                      'maximum': 1000000000}}},
     'required': ['session_id', 'pose'],
     'additionalProperties': False},
    'scan.reported': {'type': 'object',
     'properties': {'code_type': {'type': 'string', 'enum': ['qr', 'barcode', 'rfid', 'nfc']},
                    'value': {'type': 'string', 'maxLength': 256, 'minLength': 1}},
     'required': ['code_type', 'value'],
     'additionalProperties': False},
    'sensor.reading': {'type': 'object',
     'properties': {'sensor': {'type': 'string', 'maxLength': 60, 'minLength': 1},
                    'value': {'type': 'number', 'minimum': -1000000000, 'maximum': 1000000000},
                    'unit': {'type': 'string', 'maxLength': 16}},
     'required': ['sensor', 'value'],
     'additionalProperties': False},
    'sensor.alarm': {'type': 'object',
     'properties': {'sensor': {'type': 'string', 'maxLength': 60, 'minLength': 1},
                    'code': {'type': 'string', 'format': 'code', 'maxLength': 48}},
     'required': ['sensor', 'code'],
     'additionalProperties': False},
    'door.opened': {'type': 'object', 'properties': {}, 'required': [], 'additionalProperties': False},
    'door.closed': {'type': 'object', 'properties': {}, 'required': [], 'additionalProperties': False},
    'door.forced': {'type': 'object', 'properties': {}, 'required': [], 'additionalProperties': False},
    'media.stream_state': {'type': 'object',
     'properties': {'watch_id': {'type': 'string', 'format': 'uuid', 'maxLength': 36, 'minLength': 36},
                    'state': {'type': 'string', 'enum': ['connecting', 'live', 'ended', 'fallback']}},
     'required': ['watch_id', 'state'],
     'additionalProperties': False},
    'media.audio_state': {'type': 'object',
     'properties': {'watch_id': {'type': 'string', 'format': 'uuid', 'maxLength': 36, 'minLength': 36},
                    'state': {'type': 'string', 'enum': ['muted', 'live', 'unavailable']}},
     'required': ['watch_id', 'state'],
     'additionalProperties': False},
    'media.talk_state': {'type': 'object',
     'properties': {'watch_id': {'type': 'string', 'format': 'uuid', 'maxLength': 36, 'minLength': 36},
                    'state': {'type': 'string', 'enum': ['open', 'closed', 'unavailable']}},
     'required': ['watch_id', 'state'],
     'additionalProperties': False},
    'detection.reported': {'type': 'object',
     'properties': {'kind': {'type': 'string',
                             'enum': ['failure', 'spaghetti', 'fire', 'smoke', 'person', 'other']},
                    'confidence': {'type': 'number', 'minimum': 0, 'maximum': 1},
                    'artifact_id': {'type': 'string', 'format': 'uuid', 'maxLength': 36, 'minLength': 36},
                    'note': {'type': 'string', 'maxLength': 200}},
     'required': ['kind', 'confidence'],
     'additionalProperties': False},
}


# 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/services_adapter_status.py
# The loops are taken at the wire-validation boundary, assuming live declared capabilities.
def status_schema(capabilities):
    props = {"binding_id": UUID, "observed_at": EPOCH}
    for name in ("status", *capabilities):
        props.update(STATUS_PROPS.get(name, {}))
    return obj(props, ["binding_id", "observed_at", "state"])


def status_report(body, capabilities):
    check(STATUS_BODY, body, label="status report")
    for item in body["items"]:
        if not schema_errors(UUID, item.get("binding_id")):
            check(status_schema(capabilities), item, label="status item")


def events(body):
    check(EVENTS_BODY, body, label="events body")
    for item in body["events"]:
        check(EVENT_ITEM, item, label="event")
        schema = EVENT_SCHEMAS.get(item["type"])
        if schema is None:
            raise AdapterError("event_not_declared", "This event type is not served by a declared capability.",
                               event_type=item["type"][:48])
        check(schema, item["data"], label="event data")


# 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/services_adapter_offline.py
def offline_decisions(body):
    check(OFFLINE_BODY, body, label="offline decisions")
    for item in body["decisions"]:
        check(OFFLINE_DECISION, item, label="offline decision")


# 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/services_adapter_config.py
def time_nonce(nonce):
    if not TIME_NONCE.match(nonce or ""):
        raise AdapterError("invalid_nonce", "Send a fresh nonce of 16 to 64 letters, digits, '_' or '-'.")


# 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/views_adapter_media.py
def access_cache(binding_id):
    if schema_errors(UUID, binding_id):
        raise AdapterError("invalid_payload", "binding_id must be a uuid.")


# 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/views_adapter_more.py
def media_after(after):
    return int(after) if after.isdigit() else 0



# Labels are from the check() calls in the services_adapter_* modules at 4b226822e.
LABELS = {
    "hello": "hello", "command-ack": "command ack", "access": "access request", "session-start": "session start",
    "session-stop": "session stop", "usage": "usage log", "job-ack": "job ack", "job-progress": "job progress",
    "job-report": "job report", "kiosk-start": "kiosk session", "kiosk-scan": "kiosk scan",
    "kiosk-evidence": "kiosk evidence", "kiosk-issue": "kiosk issue", "kiosk-return": "kiosk return",
    "media-signal": "signal", "media-snapshot": "frame", "media-recording": "recording",
    "artifact-request": "artifact request", "config-ack": "config ack",
}
