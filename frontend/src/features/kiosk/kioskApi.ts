// Typed calls for the phase 9b kiosk Station. The Station cookie is HttpOnly and
// path-bound, so the browser sends it with `credentials: "include"`; the operator lease
// is sent as a header. The offline adapter encrypts a loaded lease/package; this
// transport never persists cookies, normal login credentials or responses.
import { API_V1_URL, staffRequest } from "../../lib/api";
import { ph, plural, t } from "@lingui/core/macro";
import { apiError, guardNetwork, outcomeUnknown, StructuredApiError } from "../../lib/api/errors";
import type { UploadResponse } from "../staff/panels/EvidenceUpload";
import type { KitExpectation } from "../inventory/KitChecklist";
import { currentSessionContext } from "../../lib/api/sessionContext";

export type KioskBootstrap = {
  station: { id: number; name: string; kind: "scanner" | "handover" };
  makerspace: { id: number; slug: string; name: string };
  session_expires_at: string;
  permitted_operations: string[];
};

export type KioskLease = {
  lease_token: string;
  lease_id: string;
  session_id?: string;
  actor_id?: number;
  expires_at: string;
  allowed_actions: string[];
  permitted_operations: string[];
};

export type KioskWorkPackage = {
  kind: "reviewed_request" | "direct_loan" | "direct_handout";
  id: number;
  status: string;
  display_label: string;
  person_display: string;
  box: string | null;
  /** Why the borrower cannot be handed this request now; "" when nothing stops it, absent in a package saved by an older version. */
  issue_blocked_reason?: string;
  /** `requires_asset_qr` is absent in a package saved on the device by an older version. */
  lines: { item_id: number; label: string; quantity: number; returned: number; requires_asset_qr?: boolean }[];
  kit_components?: KitExpectation[];
  return_resolutions: string[];
  expires_at: string;
  command_age_limit_seconds: number;
  evidence_max_bytes: number;
};

const STATION_HEADERS = { "Content-Type": "application/json", "X-Station-CSRF": "1" };

function operatorRequest<T>(path: string, options: RequestInit) {
  // One account per person: the operator's own session; the server checks the station
  // cookie and the operator's staff role in the station's makerspace.
  return staffRequest<T>(path, { ...options, credentials: "include", cache: "no-store" }, currentSessionContext());
}

function stationPath(token: string, suffix: string) {
  return `/kiosk-stations/${encodeURIComponent(token)}/${suffix}`;
}

export async function startKioskSession(token: string, pin: string, makerspaceSlug?: string) {
  const response = await guardNetwork(fetch(`${API_V1_URL}${stationPath(token, "session/")}`, {
    method: "POST",
    credentials: "include",
    cache: "no-store",
    headers: STATION_HEADERS,
    body: JSON.stringify(makerspaceSlug ? { pin, makerspace_slug: makerspaceSlug } : { pin }),
  }));
  if (!response.ok) throw apiError(response.status, await response.json().catch(() => ({})), response.headers);
  return (await response.json()) as KioskBootstrap;
}

export { outcomeUnknown };

export function kioskConnectionError(error: unknown) {
  if (error instanceof StructuredApiError && error.status === 429) {
    return error.retryAfterSeconds
      ? plural(ph({ retryAfterSeconds: error.retryAfterSeconds }), { one: "Wait # second before trying again.", other: "Wait # seconds before trying again." })
      : t`Too many attempts. Wait a moment before trying again.`;
  }
  if (outcomeUnknown(error)) {
    return t`Can't reach the server. Check the connection and try again.`;
  }
  return undefined;
}

export function kioskOperationError(error: unknown, fallback: string) {
  const connection = kioskConnectionError(error);
  if (connection) return connection;
  if (!(error instanceof StructuredApiError)) return fallback;
  if (error.code === "lease_expired") {
    return t`Unlock the station again to continue.`;
  }
  // `reason` names what the workflow refused, beside its broader code (screens-09 F1).
  if (error.body.reason === "qr_mismatch") return t`A scanned label is not one of the tools on this request, or that tool is not free to lend. Check the tool labels and scan them again.`;
  if (error.body.reason === "qr_revoked") return t`A scanned label is no longer in use. Ask a manager for the current label.`;
  if (error.body.reason === "evidence_invalid") return t`The photo can't be used. Take a new photo.`;
  if (["box_mismatch", "box_validation_error", "box_unavailable"].includes(error.code ?? "")) {
    return t`Check that the box belongs to this request and is available.`;
  }
  // The server's sentence says what was returned, by whom and when (decision 2434).
  if (error.code === "return_numbers_changed") return error.message;
  if (error.code === "invalid_transition") return t`The request changed. Load it again before continuing.`;
  if (error.code === "space_read_only" || error.code === "space_suspended") return error.message;
  if (error.status === 403) return t`Lock the station and enter the PIN again. If the problem continues, ask a space manager to check your access.`;
  return fallback;
}

export async function endKioskSession(token: string) {
  await fetch(`${API_V1_URL}${stationPath(token, "session/")}`, {
    method: "DELETE", credentials: "include", cache: "no-store", headers: STATION_HEADERS,
  });
}

export function takeOperatorLease(token: string) {
  return operatorRequest<KioskLease>(stationPath(token, "operator-lease/"), {
    method: "POST", headers: STATION_HEADERS,
  });
}

/** `key` names one return: sent again under the same key, the server records it once (decision 2243). */
export function runOnlineCommand<T>(token: string, lease: string, kind: string, payload: object, key?: string) {
  return operatorRequest<{ kind: string; result: T }>(stationPath(token, "commands/online/"), {
    method: "POST",
    headers: { ...leaseHeaders(lease), ...(key ? { "Idempotency-Key": key } : {}) },
    body: JSON.stringify({ version: 1, kind, payload }),
  });
}

function leaseHeaders(lease: string) {
  return { ...STATION_HEADERS, "X-Kiosk-Operator-Lease": lease };
}

export function loadWorkPackage(token: string, lease: string, kind: KioskWorkPackage["kind"], id: number) {
  return operatorRequest<KioskWorkPackage>(stationPath(token, "work-package/"), {
    method: "POST", headers: leaseHeaders(lease), body: JSON.stringify({ kind, id }),
  });
}

export function prepareEvidence(token: string, lease: string, body: object) {
  return operatorRequest<UploadResponse>(stationPath(token, "evidence/prepare/"), {
    method: "POST", headers: leaseHeaders(lease), body: JSON.stringify(body),
  });
}
