import { ph, t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";

import { uploadToPresigned } from "../events/programme/uploadPolicy";
import { memberRequest, staffRequest } from "../../lib/api";
import type { UploadFormFiles } from "../forms/FileInput";
import type { FileReference, Question } from "../forms/types";

/**
 * Decision 989: application-form FILE questions. Presign (the browser may only write the staging key), put the bytes
 * straight to storage, then `complete` (the server decodes, hashes and promotes them once). The answer carries only
 * `{asset_id, generation, sha256}`; the bytes never ride in the application itself.
 */
export type ApplicationFileScope = {
  /** A new request: the plan whose form is being filled in (the space default when absent). */
  planId?: number | null;
  /** A request that is open for edits (sent back, or its form is due): its pinned form decides the question. */
  requestId?: number | null;
};
type Presigned = {
  file_key: string; question_id: string; expected_bytes: number; content_type: string;
  url: string; method?: string; headers?: Record<string, string>; fields?: Record<string, string>;
};
export type FileLink = { url: string; expires_in: number; content_type: string; size_bytes: number };

const base = (makerspaceId: number) => `/member/makerspaces/${makerspaceId}/admission/files`;
/** Decision 990: a front-desk member staging the file of a walk-in whose form asks for one (the person has no account yet). */
const deskBase = (makerspaceId: number) => `/admin/makerspaces/${makerspaceId}/walk-in-files`;
export type ApplicationFileMode = "applicant" | "desk";

async function putToStorage(presigned: Presigned, file: File, signal: AbortSignal) {
  const response = presigned.method === "PUT"
    ? await uploadToPresigned(presigned.url, { method: "PUT", body: file, headers: presigned.headers, signal })
    : await uploadToPresigned(presigned.url, { method: "POST", signal, body: (() => {
      const form = new FormData();
      Object.entries(presigned.fields ?? {}).forEach(([key, value]) => form.append(key, value));
      form.append("file", file);
      return form;
    })() });
  if (!response.ok) throw new Error(t`The file did not upload (storage answered ${ph({ status: response.status })}). Try again.`);
}

export async function uploadApplicationFile(makerspaceId: number, question: Pick<Question, "id">, file: File, scope: ApplicationFileScope, signal: AbortSignal, mode: ApplicationFileMode = "applicant"): Promise<FileReference> {
  const send = <T,>(path: string, body: unknown) => mode === "desk"
    ? staffRequest<T>(path, { method: "POST", signal, cache: "no-store", body: JSON.stringify(body) })
    : memberRequest<T>(path, { method: "POST", signal, cache: "no-store", body: JSON.stringify(body) });
  const root = mode === "desk" ? deskBase(makerspaceId) : base(makerspaceId);
  const where = scope.requestId ? { request_id: scope.requestId } : scope.planId ? { plan_id: scope.planId } : {};
  const declared = { question_id: question.id, size: file.size, content_type: file.type || "application/octet-stream" };
  const presigned = await send<Presigned>(root, { ...declared, ...where });
  await putToStorage(presigned, file, signal);
  const done = await send<FileReference & { state: string }>(`${root}/complete`, { ...declared, file_key: presigned.file_key, ...where });
  if (!Number.isSafeInteger(done.asset_id) || done.asset_id < 1 || !Number.isSafeInteger(done.generation) || done.generation < 1 || !/^[a-f0-9]{64}$/.test(done.sha256)) {
    throw new Error(t`Invalid upload reference`);
  }
  return { asset_id: done.asset_id, generation: done.generation, sha256: done.sha256 };
}

/** The `uploadFiles` implementation a form passes to its file questions. Aborts in-flight uploads on unmount. */
export function useApplicationFileUploads(makerspaceId: number | undefined, scope: ApplicationFileScope, mode: ApplicationFileMode = "applicant") {
  const controllers = useRef(new Set<AbortController>());
  const [busy, setBusy] = useState(false);
  useEffect(() => () => { controllers.current.forEach((controller) => controller.abort()); }, []);
  const upload: UploadFormFiles | undefined = makerspaceId === undefined ? undefined : async (question, files) => {
    const controller = new AbortController();
    controllers.current.add(controller);
    setBusy(true);
    try {
      const references: FileReference[] = [];
      for (const file of files) references.push(await uploadApplicationFile(makerspaceId, question, file, scope, controller.signal, mode));
      return references;
    } finally {
      controllers.current.delete(controller);
      if (!controller.signal.aborted) setBusy(controllers.current.size > 0);
    }
  };
  return { upload, busy };
}

/** A short-lived link to one of your own files (the response forces a download). */
export const ownApplicationFileLink = (makerspaceId: number, assetId: number) =>
  memberRequest<FileLink>(`${base(makerspaceId)}/${assetId}/link`, { cache: "no-store" });
/** A reviewer's short-lived link to a file on a join request in their scope. */
export const reviewApplicationFileLink = (requestId: number, assetId: number) =>
  staffRequest<FileLink>(`/admin/membership-requests/${requestId}/files/${assetId}`, { cache: "no-store" });

/** Start the download of a signed link. Signed links answer with `Content-Disposition: attachment`, so the page stays put. */
export function openFileLink(link: FileLink) {
  const anchor = document.createElement("a");
  anchor.href = link.url;
  anchor.rel = "noopener noreferrer";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
}
