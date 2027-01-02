// The combined front + back PNG sheet: the two print-ready faces (each with its bleed) side by side on one image, front on
// the left. The faces themselves come from the server (print_export.render_print_png); this only lays them out.
import { t } from "@lingui/core/macro";
export type Size = { width: number; height: number };
export type SheetLayout = { width: number; height: number; at: { x: number; y: number }[] };

/** Positions for faces left to right, tops aligned, `gap` apart. */
export function sheetLayout(sizes: Size[], gap: number): SheetLayout {
  let x = 0;
  const at = sizes.map((size) => { const place = { x, y: 0 }; x += size.width + gap; return place; });
  return { width: Math.max(0, x - gap), height: Math.max(0, ...sizes.map((size) => size.height)), at };
}

/** Draw the PNG faces onto one canvas (white behind and between them) and return it as a PNG blob. */
export async function combineFaces(faces: Blob[], gap = 60): Promise<Blob> {
  const images: ImageBitmap[] = [];
  try {
    for (const face of faces) images.push(await createImageBitmap(face));
    const layout = sheetLayout(images, gap);
    const canvas = Object.assign(window.document.createElement("canvas"), { width: layout.width, height: layout.height });
    const context = canvas.getContext("2d");
    if (!context) throw new Error(t`This browser cannot draw the sheet.`);
    context.fillStyle = "#FFFFFF";
    context.fillRect(0, 0, layout.width, layout.height);
    images.forEach((image, index) => context.drawImage(image, layout.at[index].x, layout.at[index].y));
    return await new Promise<Blob>((resolve, reject) => canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error(t`The sheet could not be made.`))), "image/png"));
  } finally {
    images.forEach((image) => image.close());
  }
}
