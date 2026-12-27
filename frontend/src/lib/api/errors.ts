import { i18n as core, type MessageDescriptor } from "@lingui/core";

// Phase 8 i18n: this module is also bundled into the service worker, which has neither the
// Lingui macro transform nor an active catalogue. Its copy is therefore written as explicit
// `i18n._({ id, message })` descriptors (the extractor reads them) and rendered through this
// guard, which falls back to the English source wherever no catalogue is active.
const i18n = {
  _(descriptor: MessageDescriptor & { values?: Record<string, unknown> }): string {
    if (core.locale) return core._(descriptor);
    return (descriptor.message ?? descriptor.id).replace(/\{(\w+)\}/g, (_match, key) => String(descriptor.values?.[key] ?? ""));
  },
};

export type ApiErrorBody = Record<string, unknown> & {
  detail?: unknown;
  code?: unknown;
};

/** Plain-language copy for refusals any write can hit (r2-superadmin-controls), shown wherever an API error renders. */
export const SPACE_READ_ONLY_MESSAGE = i18n._({ id: "api.error.space_read_only", message: "This space is read-only: you can view and export, but nothing new can be created." });
export const SPACE_SUSPENDED_MESSAGE = i18n._({ id: "api.error.space_suspended", message: "This space is paused by the platform operator. Nothing can be changed until it reopens." });
export const PLAN_LIMIT_MESSAGE = i18n._({ id: "api.error.plan_limit", message: "This space has reached a limit of its hosting plan. A Space Manager can review the plan under Usage & limits." });

/**
 * Decisions 281/284: a monthly limit the platform operator set refuses only something NEW. Every
 * message says what stopped and what still works (existing charges can always be paid).
 */
export function quotaMessage(code: string): string {
  switch (code) {
    case "event_quota_reached": return i18n._({ id: "api.error.event_quota", message: "This space has created as many events this month as the platform operator allows. Existing events are not affected; new ones can be created again next month, or once the limit is raised." });
    case "booking_quota_reached": return i18n._({ id: "api.error.booking_quota", message: "This space has taken as many bookings this month as the platform operator allows. Existing bookings are not affected; new ones open again next month, or once the limit is raised." });
    case "payment_quota_reached": return i18n._({ id: "api.error.payment_quota", message: "This space has reached its monthly limit for new paid transactions. Charges that already exist can still be paid, online or at the desk." });
    case "notification_quota_exceeded": return i18n._({ id: "api.error.notification_quota", message: "The daily notification limit has been reached. Try again after the allowance resets." });
    case "platform_rail_limit_reached": return i18n._({ id: "api.error.platform_rail_limit", message: "Online payment through the platform is paused for this space until next month. This charge can still be paid at the desk, or online if the space uses its own payment account." });
    case "platform_wallet_limit_reached": return i18n._({ id: "api.error.platform_wallet_limit", message: "This space has added as many wallet passes through the platform this month as it may. Your card still works in the app; try adding it to your wallet again next month." });
    default: return code.endsWith("_quota_reached") || (code.startsWith("platform_") && code.endsWith("_limit_reached"))
      ? i18n._({ id: "api.error.quota_generic", message: "This space has reached a monthly limit set by the platform operator. Nothing that already exists is affected, and existing charges can still be paid." })
      : "";
  }
}

/**
 * DEFECTS-UXA B6: a kit-count refusal (inventory/kit_checklists `KitCountError`) is a 400 whose English detail is the
 * same for every case; its `code` says which. Every kit path (self-checkout, return, kiosk, staff handover) reads it here.
 */
export function kitCountMessage(code?: string): string {
  switch (code) {
    case "kit_checklist_required": return i18n._({ id: "api.error.kit_checklist_required", message: "Count each kit component before you continue." });
    case "kit_count_mismatch": return i18n._({ id: "api.error.kit_count_mismatch", message: "The counts don't match this kit's component list. Count each listed component once and try again." });
    case "kit_count_out_of_range": return i18n._({ id: "api.error.kit_count_out_of_range", message: "A count is more than this kit holds. Check each count against the kit list." });
    case "kit_component_keys_conflict": return i18n._({ id: "api.error.kit_component_keys_conflict", message: "This kit's component list changed. Scan the tool again to load the current list." });
    default: return "";
  }
}

/** The quota/limit refusal code of an error body, list-wrapped or not (DRF ValidationError wraps it). */
export function quotaCode(body: ApiErrorBody, code?: string): string {
  const value = code ?? (Array.isArray(body.code) ? body.code[0] : undefined);
  return typeof value === "string" && quotaMessage(value) ? value : "";
}

// Django's get_object_or_404 names the model ("No MakerspaceMembership matches the given query."): a record
// the person cannot see, for instance an organisation owner opening the account page of a space they have
// not joined. The class name means nothing to them, so say it in plain words.
export const NOT_FOUND_MESSAGE = i18n._({ id: "api.error.not_found", message: "We could not find that. It may have been removed, or it belongs to a space you have not joined." });
const DJANGO_NOT_FOUND = /^No [A-Za-z ]+ matches the given query\.?$/;
/** Built when the error is (not at import), so it follows the active language. */
const CONCEALED_NOT_FOUND_MESSAGE = () => i18n._({ id: "api.error.not_found_concealed", message: "This item doesn't exist or you can't access it." });

function isConcealedNotFound(status: number, body: ApiErrorBody, code?: string) {
  return status === 404 && (code === "not_found" || (!code && typeof body.detail === "string" && /^Not found\.?$/i.test(body.detail.trim())));
}

/**
 * UI-EDIT-B (decision 1121): someone saved the same record first. The server refuses a write sent with an old
 * `expected_version` (`stale_version`, `stale_payee_version`, `revision_changed` ...) with a 409. The query client
 * reloads the screen's data on this refusal (`lib/queryClient.ts`), so the copy says the latest version is loaded.
 */
export function isVersionConflict(error: unknown): boolean {
  return error instanceof StructuredApiError && error.status === 409 && isVersionConflictCode(error.code);
}
const isVersionConflictCode = (code?: string) => Boolean(code && (/^stale_[a-z_]*version$/.test(code) || code === "stale_claim_revision"
  || code === "stale_due_revision" || code === "revision_changed" || code === "answers_changed"));
const VERSION_CONFLICT_MESSAGE = () => i18n._({ id: "api.error.version_conflict", message: "Someone changed this while you were editing, so it was not saved. The latest version is loaded now: check it, then save again." });

/** The questions or the date of an event changed after its form was loaded (api-contract-r2 F5). `operation_required`
 *  is what a version 2 event answers to the request of the version 1 form it replaced. The query client reloads. */
export const isFormChanged = (error: unknown) => error instanceof StructuredApiError && isFormChangedCode(error.status, error.code);
const isFormChangedCode = (status: number, code?: string) => status === 409 && (code === "form_revision_changed" || code === "event_date_changed")
  || status === 400 && code === "operation_required";
const FORM_CHANGED_MESSAGE = () => i18n._({ id: "api.error.form_changed", message: "The questions or the event date changed, so nothing was saved. The latest form is loaded now: check your answers, then send them again." });

/** The same refusal code as a move, with its own reason: a one-space backup is being copied (aud-security r3 R2). */
const BACKUP_RUNNING_MESSAGE = () => i18n._({ id: "api.error.space_backup_running", message: "A backup of this space is being made. You can save changes again in a few minutes." });

function friendlyMessage(status: number, body: ApiErrorBody, code?: string) {
  if (status === 409 && isVersionConflictCode(code)) return VERSION_CONFLICT_MESSAGE();
  if (isFormChangedCode(status, code)) return FORM_CHANGED_MESSAGE();
  if (status === 409 && code === "token_limit_reached") return i18n._({ id: "api.error.token_limit", message: "You have reached the limit for active tokens. Revoke an existing token before creating another." });
  if (status === 409 && code === "organization_not_approved") return i18n._({ id: "api.error.organization_not_approved", message: "This organization cannot currently grant access. Contact the organization for help." });
  if (status === 400 && code === "notification_channel_configuration_disabled") return i18n._({ id: "api.error.notification_channel_disabled", message: "Room notifications are switched off for this channel." });
  if (status === 404 && typeof body.detail === "string" && DJANGO_NOT_FOUND.test(body.detail.trim())) return NOT_FOUND_MESSAGE;
  // F-12 (decision 1103): a concealed or canonical 404 (`not_found`, or DRF's bare "Not found." with no code) says
  // what it means in plain words. A typed module/feature-off 404 keeps its own code and copy (isSurfaceOff).
  if (isConcealedNotFound(status, body, code)) return CONCEALED_NOT_FOUND_MESSAGE();
  if (status === 400 && kitCountMessage(code)) return kitCountMessage(code);
  if (status === 423 && code === "tenant_migration_quiesced" && body.purpose === "backup") return BACKUP_RUNNING_MESSAGE();
  if (status === 423 && code === "space_read_only") return SPACE_READ_ONLY_MESSAGE;
  if (status === 423 && code === "space_suspended") return SPACE_SUSPENDED_MESSAGE;
  // DRF may wrap the code in a list when the refusal is raised as a ValidationError.
  const planCode = code ?? (Array.isArray(body.code) ? body.code[0] : undefined);
  if (typeof planCode === "string" && (status === 409 || status === 400)) {
    const quota = quotaMessage(planCode);
    if (quota) return quota;
  }
  if (planCode !== "plan_limit_reached") return "";
  const limit = Array.isArray(body.limit) ? body.limit[0] : body.limit;
  return typeof limit === "string" && limit.trim() ? `${limit.trim()} ${PLAN_LIMIT_MESSAGE}` : PLAN_LIMIT_MESSAGE;
}

/**
 * UX-D (1.0.0 audit): a request that got no answer at all. The browser's own TypeError reads "Failed to fetch"
 * (or "Load failed", "NetworkError when attempting to fetch resource.") in English whatever the app's language, and
 * every screen that prints `error.message` showed that raw text. It stays a TypeError, so `isRetryable` and any
 * `instanceof TypeError` check are unchanged; only the words are now ours, and they say whether the device is offline.
 */
export class NetworkError extends TypeError {
  /** The browser's own error, kept for logging (`cause` is not in this build's ES2020 lib). */
  readonly original: unknown;
  constructor(original?: unknown) {
    const offline = typeof navigator !== "undefined" && navigator.onLine === false;
    super(offline
      ? i18n._({ id: "api.error.offline", message: "You're offline. Reconnect, then try again." })
      : i18n._({ id: "api.error.network", message: "We couldn't reach the server. Check your connection, then try again." }));
    this.name = "NetworkError";
    this.original = original;
  }
}

/** A fetch that rejected without a response becomes a NetworkError; anything else (an abort, a refusal) passes through. */
export async function guardNetwork<T>(request: Promise<T>): Promise<T> {
  try {
    return await request;
  } catch (error) {
    if (error instanceof TypeError && !(error instanceof NetworkError)) throw new NetworkError(error);
    throw error;
  }
}

/** The fallback when an error response carries no readable message. */
export function requestFailedMessage(status: number): string {
  // Decision 2402: a proxy refuses a large request with its own page, which carries no message of ours.
  if (status === 413) return i18n._({ id: "api.error.too_large", message: "That is too large to send. Choose a smaller file, or send fewer files at once." });
  return i18n._({ id: "api.error.request_failed", message: "Request failed ({status})", values: { status } });
}

function withReference(message: string, requestId: string): string {
  return i18n._({ id: "api.error.reference", message: "{message} (Reference: {requestId})", values: { message, requestId } });
}

/** The refusal of a whole-space page or action to staff limited to a unit (decision 2240). */
export const isUnitLimited = (error: unknown) => error instanceof StructuredApiError && error.code === "unit_scope_forbids";

export class StructuredApiError extends Error {
  readonly status: number;
  readonly detail?: string;
  readonly code?: string;
  readonly body: ApiErrorBody;
  /** Seconds from a `Retry-After` header (429 `ip_blocked`), when the response sent one. */
  readonly retryAfterSeconds?: number;

  constructor(status: number, body: ApiErrorBody, headers?: Headers) {
    const flattenMessages = (value: unknown): string[] => {
      if (typeof value === "string") return value.trim() ? [value.trim()] : [];
      if (Array.isArray(value)) return value.flatMap(flattenMessages);
      if (value && typeof value === "object") return Object.values(value).flatMap(flattenMessages);
      return [];
    };
    // A DRF ValidationError wraps both in lists (`{"detail": ["..."], "code": ["stage_conflict"]}`); read the one value.
    const one = (value: unknown) => Array.isArray(value) && value.length === 1 && typeof value[0] === "string" ? value[0] : value;
    const detail = typeof one(body.detail) === "string" ? (one(body.detail) as string).trim() : "";
    const code = typeof one(body.code) === "string" ? one(body.code) as string : undefined;
    // The code is for screens, never for people: it is not part of the joined fallback sentence.
    super(friendlyMessage(status, body, code) || detail
      || Object.entries(body).filter(([key]) => key !== "code" && key !== "request_id").flatMap(([, value]) => flattenMessages(value)).join(" ") || requestFailedMessage(status));
    this.name = "StructuredApiError";
    this.status = status;
    // A quota or kit-count refusal reads the same wherever it surfaces: screens that prefer `detail` get the friendly copy too.
    const quota = ((status === 409 || status === 400) && quotaCode(body, code) ? quotaMessage(quotaCode(body, code)) : "")
      || (status === 400 ? kitCountMessage(code) : "");
    // Screens that prefer `detail` get the plain not-found sentence too (F-12), never the bare server word.
    this.detail = quota || (isConcealedNotFound(status, body, code) ? CONCEALED_NOT_FOUND_MESSAGE()
      : status === 409 && isVersionConflictCode(code) ? VERSION_CONFLICT_MESSAGE()
      : isFormChangedCode(status, code) ? FORM_CHANGED_MESSAGE() : detail) || undefined;
    this.code = code;
    this.body = body;
    const retryAfter = Number(headers?.get("Retry-After") ?? Number.NaN);
    this.retryAfterSeconds = Number.isFinite(retryAfter) && retryAfter > 0 ? retryAfter : undefined;
    // A server failure says which request it was, so support can find it in the logs.
    const requestId = status >= 500 ? body.request_id || headers?.get("X-Request-ID") : "";
    if (typeof requestId === "string" && requestId) {
      this.message = withReference(this.message, requestId);
      if (this.detail) this.detail = withReference(this.detail, requestId);
    }
  }
}

/** The server could not say whether this browser is still signed in (screens-08-r2 F1). Retryable, never a refusal. */
export const SESSION_UNKNOWN = "session_unknown";
export const sessionUnknownMessage = () => i18n._({ id: "api.error.session_unknown", message: "We couldn't check your sign-in. You may still be signed in. Try again." });
export const sessionUnknownError = () => new StructuredApiError(503, { code: SESSION_UNKNOWN, detail: sessionUnknownMessage() });

/** The server's answer to a repeated Idempotency-Key: nothing was booked now, it was booked at `savedAt` (stock-once-r2 F1). */
export class AlreadySavedError extends Error {
  constructor(readonly savedAt: string) { super(); this.name = "AlreadySavedError"; }
}

/** The answer was lost: the server may or may not have recorded what was sent. */
export const outcomeUnknown = (error: unknown) => error instanceof NetworkError || error instanceof StructuredApiError && error.status >= 500;

// Keys of a DRF error body that describe the refusal rather than name a field.
const NON_FIELD_KEYS = new Set(["detail", "code", "request_id", "limit", "module", "feature", "capability"]);

/** UX-8.3/8.4: a DRF validation body (`{field: ["msg"], nested: {qty: ["msg"]}}`) keyed by
 *  field, each value the field's messages joined into one sentence. `non_field_errors` is kept
 *  under its own key. Anything that is not a 400 validation body answers `{}`, so a screen can
 *  show its usual single error line when this is empty. */
export function fieldErrors(error: unknown): Record<string, string> {
  if (!(error instanceof StructuredApiError) || error.status !== 400) return {};
  const flatten = (value: unknown): string[] => {
    if (typeof value === "string") return value.trim() ? [value.trim()] : [];
    if (Array.isArray(value)) return value.flatMap(flatten);
    if (value && typeof value === "object") return Object.values(value).flatMap(flatten);
    return [];
  };
  const result: Record<string, string> = {};
  for (const [key, value] of Object.entries(error.body)) {
    if (NON_FIELD_KEYS.has(key)) continue;
    const message = flatten(value).join(" ");
    if (message) result[key] = message;
  }
  return result;
}

/**
 * UX-D (decision 1100): one way for a form to place a 400 on its fields. `on(name)` is the message for a field the
 * form shows; `general` is everything else (non-field errors, messages for fields the form does not show, or `fallback`
 * (else the error's message) when the answer is not a validation 400), so nothing the server said is dropped or said twice.
 */
export function placeFieldErrors(error: unknown, shown: readonly string[], fallback = "") {
  const fields = fieldErrors(error);
  const placed = Object.fromEntries(Object.entries(fields).filter(([key]) => shown.includes(key)));
  const rest = Object.entries(fields).filter(([key]) => !shown.includes(key)).map(([, message]) => message);
  const general = !error ? "" : Object.keys(fields).length ? rest.join(" ")
    : fallback || (error instanceof Error ? error.message : "");
  return { on: (name: string): string | undefined => placed[name], general, any: Boolean(error) };
}

const SURFACE_OFF_CODES = new Set(["module_disabled", "feature_disabled", "capability_disabled"]);

/** A module or capability switched off for this space: the API answers a typed 404 (#183B),
 *  `{ detail, code: "module_disabled" | "feature_disabled", module | feature }`. Tell it
 *  apart from a plain "not found" by the code, never by the status. */
export function isSurfaceOff(error: unknown): error is StructuredApiError {
  return error instanceof StructuredApiError && SURFACE_OFF_CODES.has(error.code ?? "");
}

/** Decision 588: a Retry can only help a server-side failure - a 5xx, a 429 or no response at all (a network
 *  error never becomes a StructuredApiError). A refusal (400/401/403/404, typed module/feature 404, 409, 410,
 *  423) answers the same way again, so the screen shows its explanation and a way out instead of Retry. */
export function isRetryable(error: unknown): boolean {
  if (error instanceof StructuredApiError && error.code === "saved_follow_up_delayed") return false; // saved: a repeat could do it twice
  return !(error instanceof StructuredApiError) || error.status >= 500 || error.status === 429;
}

/** Decision 355: the typed 401 of a signed-in account that staff restricted or suspended (not an expired session). */
export function accountStatusRefusal(error: unknown): "restricted" | "suspended" | null {
  if (!(error instanceof StructuredApiError) || error.status !== 401) return null;
  return error.code === "account_restricted" ? "restricted" : error.code === "account_suspended" ? "suspended" : null;
}

export function apiError(status: number, value: unknown, headers?: Headers) {
  const body = value && typeof value === "object" && !Array.isArray(value)
    ? value as ApiErrorBody
    : {};
  return new StructuredApiError(status, body, headers);
}

export function messageForStatus(status: number): string {
  if (status === 401) {
    return i18n._({ id: "api.error.inventory_unauthorized", message: "Inventory client is not authorized" });
  }

  if (status === 404) {
    return i18n._({ id: "api.error.makerspace_not_found", message: "Makerspace not found" });
  }

  if (status >= 500) {
    return i18n._({ id: "api.error.inventory_unavailable", message: "Inventory service is unavailable" });
  }

  return i18n._({ id: "api.error.inventory_load_failed", message: "Unable to load inventory" });
}
