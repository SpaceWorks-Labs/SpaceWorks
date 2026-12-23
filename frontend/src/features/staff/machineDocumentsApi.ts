import { ph, t } from "@lingui/core/macro";
import { staffRequest } from '../../lib/api';
import type { MachineCollection, MachineDocument } from './machinesApi';
import { requireUrl, safeStorageUrl } from "../../lib/urlSafety";
import { uploadToStorage } from "../../lib/storageUpload";

type MachineUpload =
  | { url: string; fields: Record<string, string>; method?: string; headers?: Record<string, string> }
  | { url: string; method: 'PUT'; headers?: Record<string, string>; fields?: Record<string, string> };
type MachinePresignResponse = { object_key: string; upload: MachineUpload };

export const machineDocumentAccept = ".pdf,.jpg,.jpeg,.png,.webp,.stl,.3mf,.step,.stp,.obj,.amf,.ply,.gcode,.gco,.iges,.igs,.dxf";

export function isMachineDocumentType(value: string): value is "manual" | "sop" {
  return value === "manual" || value === "sop";
}

/** Open the blank tab in the click handler, then load the site's scoped, signed URL. */
export async function loadDocumentInWindow(tab: Window | null, load: () => Promise<{ url: string }>) {
  if (!tab) throw new Error(t`Allow pop-ups for this site to open the document.`);
  try {
    tab.opener = null;
    const referrer = tab.document.createElement("meta");
    referrer.name = "referrer";
    referrer.content = "no-referrer";
    tab.document.head.append(referrer);
    const { url } = await load();
    const target = requireUrl(safeStorageUrl(url), t`The download address is invalid.`);
    if (!tab.closed) tab.location.replace(target);
  } catch (error) {
    tab.close();
    throw error;
  }
}

export async function uploadMachineDocument(machineId: number, file: File, docType: string) {
  if (!isMachineDocumentType(docType)) throw new Error(t`Choose Manual or SOP.`);
  const presigned = await staffRequest<MachinePresignResponse>(
    `/admin/machines/${machineId}/documents/presign`,
    {
      method: 'POST',
      body: JSON.stringify({
        filename: file.name,
        doc_type: docType,
        size: file.size,
        content_type: file.type || 'application/octet-stream',
      }),
    },
  );

  if (presigned.upload.method === 'PUT') {
    const response = await uploadToStorage(presigned.upload.url, {
      method: 'PUT', body: file, headers: presigned.upload.headers,
    });
    if (!response.ok) throw new Error(t`Storage upload failed (${ph({ status: response.status })})`);
  } else {
    const formData = new FormData();
    Object.entries(presigned.upload.fields ?? {}).forEach(([key, value]) =>
      formData.append(key, value),
    );
    formData.append('file', file);
    const response = await uploadToStorage(presigned.upload.url, { method: 'POST', body: formData });
    if (!response.ok) throw new Error(t`Storage upload failed (${ph({ status: response.status })})`);
  }

  return staffRequest<MachineDocument>(`/admin/machines/${machineId}/documents`, {
    method: 'POST',
    body: JSON.stringify({
      object_key: presigned.object_key,
      doc_type: docType,
      original_filename: file.name,
    }),
  });
}

export function getMachineDocuments(machineId: number) {
  return staffRequest<MachineCollection<MachineDocument>>(
    `/admin/machines/${machineId}/documents`,
  );
}

export function getMachineDocumentUrl(documentId: number) {
  return staffRequest<{ url: string }>(`/admin/machines/documents/${documentId}/url`);
}

export function deleteMachineDocument(documentId: number) {
  return staffRequest<void>(`/admin/machines/documents/${documentId}`, { method: 'DELETE' });
}
