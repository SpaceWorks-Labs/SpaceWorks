import { t } from "@lingui/core/macro";
import { StructuredApiError } from "../../../../../lib/api/errors";
import type { BindingState, Capability, ControlCommand, TargetType } from "./adaptersApi";

/** Plain-language copy for the typed refusals of the adapter routes (ADAPTER-CONSOLE contract). */
export function adapterErrorMessage(error: unknown, startButton?: string): string {
  if (!(error instanceof StructuredApiError)) return error instanceof Error ? error.message : t`Something went wrong. Try again.`;
  const limit = typeof error.body.limit === "number" || typeof error.body.limit === "string" ? String(error.body.limit) : "";
  switch (error.code) {
    case "devices_quota_reached": return t`This space has reached its device limit. Revoke an unused device or ask the platform operator to raise the limit.`;
    case "adapter_bridges_quota_reached": return limit ? t`This space already has the ${limit} bridges its plan allows. Revoke one you no longer use, or ask the platform operator to raise the limit.`
      : t`This space has reached the number of bridges its plan allows. Revoke one you no longer use, or ask the platform operator to raise the limit.`;
    case "adapter_watch_streams_quota_reached": return t`Too many camera watches are open at once. End one, or wait for it to expire, then try again.`;
    case "adapter_snapshots_quota_reached": return t`This space has used all the camera snapshots its plan allows this month.`;
    case "machine_tagged_out": return t`This machine is tagged out for safety. Nothing was started. Somebody who manages the machine can release it on the machine's page.`;
    case "machine_stopped": return startButton ? machineStopped(error, startButton) : error.message;
    case "binding_exists": return t`That target is already bound to this adapter.`;
    case "adapter_revoked": return t`This adapter has been revoked and can no longer be used.`;
    case "capability_missing": return t`This target does not offer that action.`;
    case "capability_not_declared": return t`The adapter has not said it can do that yet. Let it connect once, then try again.`;
    case "capability_target_mismatch": return t`That capability cannot work with this kind of target.`;
    case "command_unknown": return t`The adapter does not know that command.`;
    case "pose_not_calibrated": return t`No position is saved for that place yet. Calibrate it first.`;
    case "invalid_pose": return t`That position is not valid. Use numbers only.`;
    case "watch_ended": return t`That camera watch has already ended. Start a new one.`;
    case "credential_in_use": return t`That credential is already in use by someone else.`;
    case "invalid_pin": return t`A PIN is 6 to 12 digits.`;
    case "weak_pin": return t`That PIN is too easy to guess. Choose another.`;
    case "adapter_unavailable": return t`The adapter is offline right now, so the command was not sent.`;
    default: return error.message;
  }
}

/** A start that arrived after a stop the screen did not know (decision 2411). The server names who only to those who may read it. */
function machineStopped(error: StructuredApiError, button: string): string {
  const who = typeof error.body.stopped_by === "string" ? error.body.stopped_by : "";
  if (who) return t`${who} stopped this machine in the meantime. Look at the machine. If it is safe, press “${button}” again.`;
  if (error.body.automatic === "true") return t`This machine was switched off automatically in the meantime. Look at the machine. If it is safe, press “${button}” again.`;
  return t`This machine was stopped in the meantime. Look at the machine. If it is safe, press “${button}” again.`;
}

/** The same plain words as an Error, for the shared dialogs and lists that take one. */
export const adapterError = (error: unknown, startButton?: string): Error | undefined => error ? new Error(adapterErrorMessage(error, startButton)) : undefined;

/** What a bridge says it is (`adapter_kind` in the hello message). */
export function adapterKindLabel(kind: string): string {
  switch (kind) {
    case "fdm_printer": return t`Filament 3D printer`;
    case "resin_printer": return t`Resin 3D printer`;
    case "laser": return t`Laser cutter`;
    case "cnc": return t`CNC machine`;
    case "generic": return t`Other device`;
    case "shelf_pointer": return t`Shelf pointer`;
    case "label_printer": return t`Label printer`;
    case "scanner": return t`Scanner`;
    case "door": return t`Door`;
    case "sensor": return t`Sensor`;
    case "kiosk": return t`Kiosk`;
    default: return kind.replace(/_/g, " ");
  }
}

/** Every reason an access decision can carry (`REASONS` in `caps/access_authorize.py`), in the words staff use. */
export const accessReasons = (): Record<string, string> => ({
  ok: t`Allowed by the rules`, unknown_credential: t`Card, tag or PIN not recognised`, credential_locked: t`Credential locked`, credential_disabled: t`Credential disabled`,
  pin_required: t`PIN needed with the card`, too_many_attempts: t`Too many wrong tries`, member_restricted: t`Member is restricted`, membership_required: t`Not an active member`,
  waiver_acceptance_required: t`Current waiver not accepted yet`, presence_required: t`Not checked in`, no_machine_access: t`No access to this machine`, machine_access_expired: t`Machine access expired`,
  machine_quiz_required: t`Machine quiz not passed`, machine_unavailable: t`Machine not available`, machine_in_use: t`Machine in use`, session_already_live: t`A session is already running`,
  session_closed: t`Session already closed`, sessions_off: t`Sessions are turned off`, locked_out: t`Machine locked out`, maintenance_lockout: t`Locked for overdue maintenance`, out_of_order: t`Out of order`,
  booking_required: t`Booking needed`, booked_by_other: t`Booked by someone else`, booking_conflict: t`Clashes with a booking`, outside_opening_hours: t`Outside opening hours`,
  supervision_required: t`Supervision needed`, area_not_clear: t`Work area not confirmed clear`, clear_confirmation_pending: t`Waiting for the area to be confirmed clear`,
  interlock_open: t`Safety interlock open`, filter_alert: t`Filter needs attention`, capability_missing: t`Not offered by this target`, unsupported_target: t`Not possible at this target`,
  internal_error_fail_closed: t`Refused because of an internal error`,
});
export const accessReasonLabel = (code: string) => accessReasons()[code] ?? code.replace(/_/g, " ");

export const usageOutcomes = (): Record<string, string> => ({ completed: t`Completed`, failed: t`Failed`, stopped: t`Stopped`, timeout: t`Timed out` });

export function credentialTypeLabel(type: string): string {
  switch (type) {
    case "card_qr": return t`Member card`;
    case "nfc": return t`NFC tag`;
    case "pin": return t`PIN`;
    default: return type;
  }
}

export function stateLabel(state: BindingState | undefined): string {
  switch (state) {
    case "idle": return t`Idle`;
    case "preparing": return t`Preparing`;
    case "running": return t`Running`;
    case "paused": return t`Paused`;
    case "finished": return t`Finished`;
    case "failed": return t`Failed`;
    case "error": return t`Error`;
    case "offline": return t`Offline`;
    case "maintenance": return t`Maintenance`;
    default: return t`No report yet`;
  }
}
export const stateTone = (state: BindingState | undefined) =>
  state === "running" || state === "finished" ? "success" as const
    : state === "failed" || state === "error" ? "danger" as const
      : state === "paused" || state === "preparing" || state === "maintenance" || state === "offline" ? "warn" as const : "neutral" as const;

export function targetTypeLabel(type: TargetType | string): string {
  switch (type) {
    case "machine": return t`Machine`;
    case "machine_type": return t`Machine type`;
    case "storage_location": return t`Storage location`;
    case "item": return t`Item`;
    case "box": return t`Box`;
    case "door": return t`Door`;
    case "space": return t`Space`;
    default: return type;
  }
}

export function controlLabel(command: ControlCommand | string): string {
  switch (command) {
    case "pause": return t`Pause`;
    case "resume": return t`Resume`;
    case "cancel": return t`Cancel job`;
    case "power": return t`Power`;
    default: return command;
  }
}

/** Every capability in `backend/apps/devices/adapters/caps/`, as what the device can do. An unknown one keeps its code, readable. */
export const capabilityNames = (): Record<string, string> => ({
  "access.authorize": t`Check who may use it`, "access.cache": t`Keep working offline`, "artifact.upload": t`Send timelapses and files`, "checkout.kiosk": t`Self-checkout kiosk`,
  "config.push": t`Receive settings`, consumables: t`Report material levels`, control: t`Pause, cancel and power`, "detection.report": t`Report problems seen by the camera`,
  diagnostics: t`Health reports`, "door.access": t`Open doors`, events: t`Notes and errors`, "file.fetch": t`Fetch job files`, "job.dispatch": t`Run jobs`, "label.print": t`Print labels`,
  "locate.calibrate": t`Save pointer positions`, "locate.indicate": t`Point at a shelf`, "maintenance.report": t`Report faults`, "media.audio": t`Camera sound`, "media.snapshot": t`Camera pictures`,
  "media.stream": t`Live camera`, "media.talk": t`Talk through the camera`, safety: t`Safety checks`, "scan.report": t`Scan codes and tags`, "sensor.report": t`Sensor readings`,
  "session.start": t`Start machine sessions`, status: t`Live status`, telemetry: t`Live measurements`, "telemetry.history": t`Measurement history`, "time.sync": t`Clock sync`, "usage.log": t`Record machine use`,
});
export const capabilityLabel = (cap: Capability | string) => {
  const name = typeof cap === "string" ? cap : cap.name;
  return capabilityNames()[name] ?? name.replace(/[._]/g, " ");
};

/** Commands and events in the adapter log, by their wire names. */
export const logNames = (): Record<string, string> => ({
  pause: t`Pause`, resume: t`Resume`, cancel: t`Cancel job`, cancel_job: t`Cancel job`, power: t`Power`, unlock: t`Unlock door`, print: t`Print labels`, aim: t`Aim the pointer`, jog: t`Move the pointer`,
  indicate: t`Point at a shelf`, snapshot: t`Take a picture`, log_bundle: t`Collect logs`,
  "adapter.note": t`Note`, "adapter.error": t`Error`, "calibration.position": t`Pointer position`, "consumable.level": t`Material level`, "consumable.runout": t`Material ran out`,
  "detection.reported": t`Problem seen by the camera`, "door.opened": t`Door opened`, "door.closed": t`Door closed`, "door.forced": t`Door forced open`, "job.needs_attention": t`Job needs attention`,
  "maintenance.fault": t`Fault reported`, "media.audio_state": t`Camera sound changed`, "media.stream_state": t`Live camera changed`, "media.talk_state": t`Talk through the camera changed`,
  "safety.area_cleared": t`Work area confirmed clear`, "scan.reported": t`Code scanned`, "sensor.reading": t`Sensor reading`, "sensor.alarm": t`Sensor alarm`, "session.ending_soon": t`Session ending soon`,
});
export const logLabel = (code: string) => logNames()[code] ?? code.replace(/[._]/g, " ");

/** What people call a pointer: the name of its target, "" when it has none. */
export const pointerName = (binding: { external_ref: string; target_id: string }) => binding.external_ref || binding.target_id;
