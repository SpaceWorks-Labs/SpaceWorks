import { guardNetwork } from "../../lib/api/errors";
import { ph, t } from "@lingui/core/macro";
import { uploadToStorage } from "../../lib/storageUpload";
/**
 * Shared presign upload for gallery photos. The server answers a presign with an upload
 * target (`{ object_key, upload: { url, method, fields, headers } }`) -- a staging key for
 * PUT, a size- and type-bound POST policy otherwise; the browser sends the bytes straight
 * to object storage, then the caller asks the API to finalize (size + image sniff) and
 * attach the object. Nothing is shown publicly until that attach succeeds.
 */
export type GalleryPresign = {
  object_key: string;
  upload: { url: string; method?: string; fields?: Record<string, string>; headers?: Record<string, string> };
};

const IMAGE_MIME_TYPES = ["image/jpeg", "image/png", "image/webp"];
const IMAGE_MIME_ALIASES = new Map([
  ["image/jpg", "image/jpeg"], ["image/pjpeg", "image/jpeg"], ["image/x-png", "image/png"],
]);
const IMAGE_MIME_BY_EXTENSION = new Map([
  ["jpg", "image/jpeg"], ["jpeg", "image/jpeg"], ["jfif", "image/jpeg"], ["jpe", "image/jpeg"],
  ["png", "image/png"], ["webp", "image/webp"],
]);
export const GALLERY_ACCEPT = [
  ...IMAGE_MIME_TYPES, ...IMAGE_MIME_ALIASES.keys(), ...Array.from(IMAGE_MIME_BY_EXTENSION.keys(), ext => `.${ext}`),
].join(",");

export function imageUploadMime(file: { type: string; name?: string }): string {
  const declared = file.type.trim().toLowerCase();
  if (declared) return IMAGE_MIME_ALIASES.get(declared) ?? declared;
  const extension = /\.([a-z]+)$/i.exec(file.name ?? "")?.[1].toLowerCase();
  return extension ? IMAGE_MIME_BY_EXTENSION.get(extension) ?? "" : "";
}

export function isPublicImageMime(mime: string): boolean {
  return IMAGE_MIME_TYPES.includes(mime);
}

type StorageTransport = (url: string, init: RequestInit) => Promise<Response>;

export async function sendToStorage(presigned: GalleryPresign, file: File, transport: StorageTransport = uploadToStorage) {
  const { upload } = presigned;
  let response: Response;
  if (upload.method === "PUT") {
    response = await guardNetwork(transport(upload.url, { method: "PUT", body: file, headers: upload.headers }));
  } else {
    const form = new FormData();
    Object.entries(upload.fields ?? {}).forEach(([key, value]) => form.append(key, value));
    form.append("file", file);
    response = await guardNetwork(transport(upload.url, { method: "POST", body: form }));
  }
  if (!response.ok) throw new Error(t`Photo upload failed (${ph({ status: response.status })}). Try again.`);
}

/** presign -> storage -> attach, as one awaited step so the UI shows a single pending state. */
export async function uploadGalleryPhoto(file: File, steps: {
  presign: (input: { filename: string; content_type: string; size: number }) => Promise<GalleryPresign>;
  attach: (objectKey: string) => Promise<unknown>;
  transport?: StorageTransport;
}) {
  const contentType = imageUploadMime(file);
  if (!isPublicImageMime(contentType)) {
    throw new Error(t`Use a JPEG, PNG or WebP photo.`);
  }
  const presigned = await steps.presign({ filename: file.name, content_type: contentType, size: file.size });
  await sendToStorage(presigned, file, steps.transport);
  return steps.attach(presigned.object_key);
}
