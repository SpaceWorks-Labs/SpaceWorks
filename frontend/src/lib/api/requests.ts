import { freezeBeforeAuthMutation } from "./authFreeze";
import { ph, t } from "@lingui/core/macro";
import { currentSessionContext, type SessionContext } from "./sessionContext";
import { API_URL, API_V1_URL, authHeaders, publicHeaders, staffFetch } from "./client";
import { AlreadySavedError, apiError, guardNetwork } from "./errors";
import { withOptionalSession } from "./optionalSession";
import { readSuccessBody } from "./responseBody";
import type { StaffAuthUser } from "./types";

export async function fetchJson<T>(url: string): Promise<T> {
  const response = await guardNetwork(fetch(url, {
    headers: await publicHeaders(),
  }));

  if (!response.ok) {
    throw apiError(response.status, await response.json().catch(() => ({})), response.headers);
  }

  return readSuccessBody<T>(response);
}

export async function apiGet<T>(path: string): Promise<T> {
  return fetchJson<T>(`${API_URL}${path}`);
}

export async function publicV1Request<T>(
  path: string,
  options: RequestInit = {},
  publishableKey?: string,
): Promise<T> {
  if ((options.method ?? "GET").toUpperCase() === "GET") {
    const headers = { ...(await publicHeaders(publishableKey)), ...(options.headers ?? {}) };
    return withOptionalSession(
      () => memberRequest<T>(path, { ...options, headers }),
      () => publicV1Json<T>(path, { ...options, headers: { ...headers, Authorization: "" } }, publishableKey),
    );
  }
  // Mutations keep their existing auth requirements and are never retried anonymously.
  return publicV1Json<T>(path, options, publishableKey);
}

/** Anonymous public GET for reads that never depend on identity (the tenant bootstrap).
 * Sending a member's bearer there only earns a staff-route 403 and an anonymous retry. */
export async function publicAnonymousRequest<T>(path: string, publishableKey?: string): Promise<T> {
  return publicV1Json<T>(path, { headers: { Authorization: "" } }, publishableKey);
}

async function publicV1Json<T>(path: string, options: RequestInit, publishableKey?: string): Promise<T> {
  await freezeBeforeAuthMutation(path, options.method ?? "GET");
  const response = await guardNetwork(fetch(`${API_V1_URL}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(await publicHeaders(publishableKey)),
      ...authHeaders("person"),
      ...(options.headers ?? {}),
    },
  }));

  if (!response.ok) {
    throw apiError(response.status, await response.json().catch(() => ({})), response.headers);
  }

  return readSuccessBody<T>(response, options.method);
}

export async function fetchMe(context = currentSessionContext()): Promise<StaffAuthUser> {
  return staffRequest<StaffAuthUser>("/auth/me", {}, context);
}

/** Fetch a binary/non-JSON authenticated resource as a Blob.
 *
 * `<img src>` cannot carry an Authorization header, so an authenticated image has to be
 * fetched and handed to the DOM as an object URL. Callers must revoke that URL.
 */
export async function staffRequestBlob(
  path: string,
  options: RequestInit = {},
): Promise<Blob> {
  return (await staffRequestBlobWithHeaders(path, options)).blob;
}

export async function staffRequestBlobWithHeaders(path: string, options: RequestInit = {}) {
  const response = await staffFetch(path, options);
  if (!response.ok) {
    throw apiError(response.status, await response.json().catch(() => ({})), response.headers);
  }
  return { blob: await response.blob(), headers: response.headers };
}

const EXTENSIONS: Record<string, string> = {
  "application/pdf": ".pdf",
  "application/zip": ".zip",
  "image/heic": ".heic",
  "image/jpeg": ".jpg",
  "image/png": ".png",
  "image/webp": ".webp",
  "video/mp4": ".mp4",
  "video/webm": ".webm",
};

function staffDownloadName(disposition: string, mime: string, fallback: string) {
  const encoded = /(?:^|;)\s*filename\*=UTF-8'[^']*'([^;]+)/i.exec(disposition);
  let name: string | undefined;
  if (encoded) {
    try { name = decodeURIComponent(encoded[1].trim()); } catch { /* Fall back to filename. */ }
  }
  const plain = /(?:^|;)\s*filename=(?:"([^"]+)"|([^;]+))/i.exec(disposition);
  const basename = (name ?? plain?.[1] ?? plain?.[2] ?? "").split(/[/\\]/).pop()
    ?.replace(/[\u0000-\u001f\u007f]/g, "").trim();
  const normalized = basename?.normalize("NFKC") ?? "";
  const filename = basename && normalized.replace(/[. ]/g, "") && normalized !== "stage-file"
    && !/[/\\:\p{C}]/u.test(basename + normalized) ? basename : fallback;
  return /\.[^.]+$/.test(filename) ? filename : filename + (EXTENSIONS[mime.split(";")[0]] ?? "");
}

export async function saveStaffDownload(path: string, fallback: string, options: RequestInit = {}) {
  const { blob, headers } = await staffRequestBlobWithHeaders(path, options);
  if (options.signal?.aborted) return;
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = staffDownloadName(headers.get("Content-Disposition") ?? "", blob.type, fallback);
  anchor.click();
  window.setTimeout(URL.revokeObjectURL.bind(URL, url), 1000);
}

type StaffWriteGuard = (path: string, method: string, body?: unknown) => boolean;
let staffWriteGuard: StaffWriteGuard | null = null;

/** #195: the superadmin console asks before writing in a paused or read-only space (null clears). */
export function setStaffWriteGuard(guard: StaffWriteGuard | null) {
  staffWriteGuard = guard;
}

/** `repeatIsError`: the answer to a repeated Idempotency-Key is thrown as `AlreadySavedError` instead of passing for a booking. */
export type StaffRequestInit = RequestInit & { repeatIsError?: boolean };

export async function staffRequest<T>(
  path: string,
  { repeatIsError, ...options }: StaffRequestInit = {},
  context: SessionContext = currentSessionContext(),
): Promise<T> {
  const method = (options.method ?? "GET").toUpperCase();
  if (staffWriteGuard && !["GET", "HEAD", "OPTIONS"].includes(method) && !staffWriteGuard(path, method, options.body)) {
    throw apiError(409, { detail: t`Cancelled. Nothing was changed.`, code: "superadmin_write_cancelled" });
  }
  const response = await staffFetch(path, options, false, context);

  if (!response.ok) {
    throw apiError(response.status, await response.json().catch(() => ({})), response.headers);
  }
  const savedAt = repeatIsError ? response.headers.get("Idempotency-Replayed") : null;
  if (savedAt) throw new AlreadySavedError(savedAt);
  return readSuccessBody<T>(response, method);
}

export async function memberRequest<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const response = await staffFetch(path, options, true, "person");
  if (!response.ok) {
    throw apiError(response.status, await response.json().catch(() => ({})), response.headers);
  }
  return readSuccessBody<T>(response, options.method);
}

export async function memberRequestBlob(path: string, options: RequestInit = {}): Promise<Blob> {
  return (await memberRequestBlobWithHeaders(path, options)).blob;
}

export async function memberRequestBlobWithHeaders(path: string, options: RequestInit = {}) {
  const response = await staffFetch(path, options, true, "person");
  if (!response.ok) throw apiError(response.status, await response.json().catch(() => ({})), response.headers);
  return { blob: await response.blob(), headers: response.headers };
}

export async function downloadStaffFile(path: string, filename: string) {
  const response = await staffFetch(path);
  if (!response.ok) {
    throw new Error(t`Download failed (${ph({ status: response.status })})`);
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}
