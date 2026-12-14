import { API_V1_URL, staffFetch } from "../../../lib/api/client";
import { apiError } from "../../../lib/api/errors";
import { staffRequest } from "../../../lib/api/requests";

type ExportFileWindow = Window & {
  showSaveFilePicker?: (options: { suggestedName: string }) => Promise<{
    createWritable: () => Promise<WritableStream<Uint8Array>>;
  }>;
};

async function downloadAttachment(path: string) {
  const { ticket } = await staffRequest<{ ticket: string }>(`${path}-ticket`, { method: "POST" });
  // Form navigation lets the browser stream the attachment directly, including on Safari.
  // The one-use credential stays in the POST body and never enters the URL or browser storage.
  const target = "spaceworks-report-download";
  if (!document.querySelector(`iframe[name="${target}"]`)) {
    const frame = document.createElement("iframe");
    frame.name = target;
    frame.hidden = true;
    document.body.appendChild(frame);
  }
  const form = document.createElement("form");
  form.method = "POST";
  form.action = `${API_V1_URL}${path}`;
  form.target = target;
  form.hidden = true;
  const field = document.createElement("input");
  field.type = "hidden";
  field.name = "ticket";
  field.value = ticket;
  form.appendChild(field);
  document.body.appendChild(form);
  try {
    form.submit();
  } finally {
    form.remove();
  }
}

/** Stream into the chosen file on browsers that expose a native file writer. */
export async function savePreparedReport(path: string, filename: string) {
  const browser = window as ExportFileWindow;
  if (!browser.showSaveFilePicker) return downloadAttachment(path);
  let file;
  try {
    file = await browser.showSaveFilePicker({ suggestedName: filename });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") return;
    if (error instanceof DOMException && ["SecurityError", "NotAllowedError"].includes(error.name)) {
      return downloadAttachment(path);
    }
    throw error;
  }
  if (typeof file.createWritable !== "function") return downloadAttachment(path);
  let writer;
  try {
    writer = await file.createWritable();
  } catch (error) {
    if (error instanceof DOMException && ["SecurityError", "NotAllowedError"].includes(error.name)) {
      return downloadAttachment(path);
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
    return downloadAttachment(path);
  }
  await response.body.pipeTo(writer);
}
