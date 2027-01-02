/** A photo from a phone is several megabytes; a public page never paints it that large. */
export const MAX_PUBLIC_IMAGE_EDGE = 2048;
const QUALITY = 0.85;
const RESIZABLE = new Set(["image/jpeg", "image/png", "image/webp", "image/heic", "image/heif"]);

/** An animated WebP or PNG: a canvas would keep only its first frame. */
async function isAnimated(file: File, mime: string) {
  if (mime !== "image/webp" && mime !== "image/png") return false;
  const bytes = new Uint8Array(await file.slice(0, 65_536).arrayBuffer());
  const text = new TextDecoder("latin1").decode(bytes);
  if (mime === "image/webp") return text.slice(12, 16) === "VP8X" && (bytes[20] & 2) !== 0;
  return text.split("IDAT")[0].includes("acTL");
}

/**
 * The file to upload for `file`: turned upright by its camera tag, scaled so its longest side fits, in the same format (HEIC becomes
 * JPEG). The original goes up untouched when the browser cannot decode it, when it is animated, when it
 * already fits, or when the copy would not be smaller. For public images only: evidence photos never come here.
 */
export async function shrinkImage(file: File, mime: string): Promise<File> {
  if (!RESIZABLE.has(mime) || typeof createImageBitmap !== "function") return file;
  const heic = mime === "image/heic" || mime === "image/heif";
  let bitmap: ImageBitmap;
  try {
    bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
  } catch {
    return file;
  }
  try {
    const scale = Math.min(1, MAX_PUBLIC_IMAGE_EDGE / Math.max(bitmap.width, bitmap.height));
    if ((scale === 1 && !heic) || await isAnimated(file, mime)) return file;
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(bitmap.width * scale));
    canvas.height = Math.max(1, Math.round(bitmap.height * scale));
    const context = canvas.getContext("2d");
    if (!context) return file;
    context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    const type = heic ? "image/jpeg" : mime;
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, type, QUALITY));
    if (!blob || (!heic && blob.size >= file.size)) return file;
    // A browser that cannot write the asked format answers with PNG; name the file for what it is.
    const extension = ({ "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp" } as Record<string, string>)[blob.type];
    const name = blob.type === mime ? file.name : `${file.name.replace(/\.[^.]*$/, "")}.${extension ?? "jpg"}`;
    return new File([blob], name, { type: blob.type });
  } finally {
    bitmap.close();
  }
}
