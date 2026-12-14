import { staffFetch } from "../../../lib/api/client";
import { apiError } from "../../../lib/api/errors";
import { saveStaffDownload } from "../../../lib/api/requests";

type ExportFileWindow = Window & {
  showSaveFilePicker?: (options: { suggestedName: string }) => Promise<{
    createWritable: () => Promise<WritableStream<Uint8Array>>;
  }>;
};

/** Stream into the chosen file on browsers that expose a native file writer. */
export async function savePreparedReport(path: string, filename: string) {
  const browser = window as ExportFileWindow;
  if (!browser.showSaveFilePicker) return saveStaffDownload(path, filename);
  let file;
  try {
    file = await browser.showSaveFilePicker({ suggestedName: filename });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") return;
    if (error instanceof DOMException && ["SecurityError", "NotAllowedError"].includes(error.name)) {
      return saveStaffDownload(path, filename);
    }
    throw error;
  }
  if (typeof file.createWritable !== "function") return saveStaffDownload(path, filename);
  let writer;
  try {
    writer = await file.createWritable();
  } catch (error) {
    if (error instanceof DOMException && ["SecurityError", "NotAllowedError"].includes(error.name)) {
      return saveStaffDownload(path, filename);
    }
    throw error;
  }
  let response;
  try {
    response = await staffFetch(path);
    if (!response.ok) throw apiError(response.status, await response.json().catch(() => ({})), response.headers);
  } catch (error) {
    await writer.abort().catch(() => undefined);
    throw error;
  }
  if (!response.body) {
    await writer.abort();
    return saveStaffDownload(path, filename);
  }
  await response.body.pipeTo(writer);
}
