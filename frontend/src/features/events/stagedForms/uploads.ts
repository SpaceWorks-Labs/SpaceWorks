import { t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";
import { memberRequest, memberRequestBlob } from "../../../lib/api";
import type { ReceiptUploadCommand, StageFileCreateCommand } from "../../../generated/api";
import type { FileReference } from "../../forms/types";
import { PresignedDestinationError, uploadToPresigned } from "../programme/uploadPolicy";
import { FormUploadError, type UploadFormFiles } from "../../forms/FileInput";

export type UploadAsset = { asset_id: number; version?: number; generation: number; sha256?: string;
  filename?: string; error_code?: string;
  state: "initiated" | "uploaded" | "validating" | "ready" | "attached" | "failed" | "expired" | "deleting" | "deleted" | "rejected" | "quarantined";
  upload?: { method: "POST" | "PUT"; url: string; fields: Record<string, string>; expires_at: string } };
type StageBinding = { expected_version: number; expected_response_version: number };
type Binding = (StageBinding & { question_id: string }) | { claim_uuid: string };

const MIME_BY_EXTENSION = new Map([
  ["pdf", "application/pdf"], ["jpg", "image/jpeg"], ["jpeg", "image/jpeg"], ["png", "image/png"],
  ["heic", "image/heic"], ["heif", "image/heic"],
]);

function uploadFields(file: File, binding: Binding) {
  const extension = file.name.match(/\.([^.]+)$/)?.[1].toLowerCase() ?? "";
  const mime = file.type === "image/heif" ? "image/heic" : file.type === "image/jpg" ? "image/jpeg"
    : file.type && file.type !== "application/octet-stream" ? file.type : MIME_BY_EXTENSION.get(extension);
  if (mime !== "application/pdf" && mime !== "image/jpeg" && mime !== "image/png"
      && mime !== "image/heic") throw new FormUploadError(t`Choose a PDF, JPEG, PNG or HEIC document.`);
  const filename = file.name;
  if ("claim_uuid" in binding) return {
    expected_version: 0, claim_uuid: binding.claim_uuid, question_id: "receipt", filename, bytes: file.size, mime,
  } satisfies Omit<ReceiptUploadCommand, "operation_id">;
  return {
    ...binding, filename, size_bytes: file.size, mime,
  } satisfies Omit<StageFileCreateCommand, "operation_id">;
}

function scanError(code?: string) {
  switch (code) {
    case "stage_file_type_unsupported": return t`This file type is unsupported. Choose a different file.`;
    case "stage_file_size_mismatch": return t`The uploaded file size did not match. Choose the original file.`;
    case "stage_decoder_unavailable":
    case "scanner_unavailable":
    case "scanner_incomplete":
    case "storage_unavailable": return t`File checks are unavailable. Try again later.`;
    default: return t`This file did not pass validation. Choose a different file.`;
  }
}
export async function uploadPrivateFile(path: string, file: File, binding: Binding, signal: AbortSignal): Promise<FileReference> {
  if (!file.size) throw new FormUploadError(t`This file is empty.`);
  if (file.size > 10485760) throw new FormUploadError(t`Choose a file of at most 10 MiB.`);
  const create = crypto.randomUUID();
  const metadata = uploadFields(file, binding);
  const asset = await memberRequest<UploadAsset>(path, { method: "POST", cache: "no-store", signal,
    headers: { "Idempotency-Key": create }, body: JSON.stringify({ operation_id: create, ...metadata }) });
  if (!asset.upload || !["POST", "PUT"].includes(asset.upload.method) || !(Date.parse(asset.upload.expires_at) > Date.now())) {
    throw new FormUploadError(t`Upload unavailable`);
  }
  const { method, url, fields } = asset.upload;
  const { mime } = metadata;
  const stored = await uploadToPresigned(url, { method, signal,
    ...(method === "PUT" ? { body: file, headers: { "Content-Type": mime } } : {
      body: storageForm(fields, file, mime),
    }) }).catch(error => {
      if (error instanceof PresignedDestinationError) throw new FormUploadError(t`Upload unavailable`);
      throw error;
    });
  if (!stored.ok) throw new FormUploadError(t`Upload unavailable`);
  const assetPath = `${path}${asset.asset_id}/`;
  const read = () => memberRequest<UploadAsset>(assetPath, { cache: "no-store", signal });
  const version = asset.version ?? (await read()).version;
  if (version === undefined || !Number.isSafeInteger(version) || version < 1) throw new FormUploadError(t`Upload unavailable`);
  const operation = crypto.randomUUID();
  await memberRequest(`${assetPath}complete/`, {
    method: "POST", cache: "no-store", signal, headers: { "Idempotency-Key": operation },
    body: JSON.stringify({ operation_id: operation, expected_version: version, generation: asset.generation }) });
  for (let attempt = 0; attempt < 30; attempt++) {
    const current = await read();
    if (["ready", "attached"].includes(current.state)) {
      if (!Number.isSafeInteger(current.asset_id) || current.asset_id < 1 || !Number.isSafeInteger(current.generation) || current.generation < 1 || !current.sha256 || !/^[a-f0-9]{64}$/.test(current.sha256)) throw new FormUploadError(t`Invalid upload reference`);
      return { asset_id: current.asset_id, generation: current.generation, sha256: current.sha256,
        filename: current.filename || file.name };
    }
    if (["failed", "expired", "deleting", "deleted", "rejected", "quarantined"].includes(current.state)) {
      throw new FormUploadError(scanError(current.error_code));
    }
    await new Promise<void>((resolve, reject) => {
      const abort = () => { clearTimeout(timer); reject(new FormUploadError(t`Upload cancelled`)); };
      const timer = setTimeout(() => { signal.removeEventListener("abort", abort); resolve(); }, 1000);
      if (signal.aborted) abort(); else signal.addEventListener("abort", abort, { once: true });
    });
  }
  throw new FormUploadError(t`File checks are still pending. Retry later.`);
}

export async function openStageFile(path: string, file: FileReference) {
  const blob = await memberRequestBlob(`${path}${file.asset_id}/download/`, { cache: "no-store" });
  const url = URL.createObjectURL(blob);
  try {
    Object.assign(document.createElement("a"), { href: url, download: file.filename || "stage-file" }).click();
  } finally {
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}
function storageForm(fields: Record<string, string>, file: File, mime: string) {
  const body = new FormData();
  Object.entries(fields).forEach(([key, value]) => body.append(key, value));
  body.append("file", file.type === mime ? file : file.slice(0, file.size, mime), file.name);
  return body;
}

type InlineBinding = { creation_operation_id: string };
type InlineContext = { assignment: { version: number }; version: number } |
  { response_id: null; stage_form_version: number };

export async function prepareInlineUpload(path: string, binding: InlineBinding, signal: AbortSignal): Promise<StageBinding> {
  const stagePath = path.slice(0, -"files/".length);
  const options = { cache: "no-store", signal } as const;
  const context = await memberRequest<InlineContext>(
    `${stagePath}context/?creation_operation_id=${encodeURIComponent(binding.creation_operation_id)}`, options);
  if ("assignment" in context) return { expected_version: context.assignment.version, expected_response_version: context.version };
  const key = crypto.randomUUID();
  const draft = await memberRequest<{ version: number; response_version: number }>(`${stagePath}draft/`, {
    ...options, method: "POST", headers: { "Idempotency-Key": key },
    body: JSON.stringify({ operation_id: key, expected_version: context.stage_form_version, ...binding }),
  });
  return { expected_version: draft.version, expected_response_version: draft.response_version };
}

export function useFormUploads(path: string, binding: StageBinding | { claim_uuid: string } | InlineBinding) {
  const controllers = useRef(new Set<AbortController>());
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const active = controllers.current;
    return () => { active.forEach(controller => controller.abort()); active.clear(); };
  }, [path]);
  const upload: UploadFormFiles = async (question, files) => {
    const controller = new AbortController(); controllers.current.add(controller); setBusy(true);
    try {
      const current = "creation_operation_id" in binding ? await prepareInlineUpload(path, binding, controller.signal) : binding;
      const refs = [];
      for (const file of files) refs.push(await uploadPrivateFile(path, file,
        "claim_uuid" in current ? current : { ...current, question_id: question.id }, controller.signal));
      return refs;
    } finally { controllers.current.delete(controller); setBusy(controllers.current.size > 0); }
  };
  return { upload, busy };
}
