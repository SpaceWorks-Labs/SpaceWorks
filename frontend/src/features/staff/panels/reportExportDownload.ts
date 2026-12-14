import { API_V1_URL, staffFetch } from "../../../lib/api/client";
import { apiError, guardNetwork, type ApiErrorBody } from "../../../lib/api/errors";
import { staffRequest } from "../../../lib/api/requests";
import workerUrl from "./reportExportDownloadWorker?worker&url";

type ExportFileWindow = Window & {
  showSaveFilePicker?: (options: { suggestedName: string }) => Promise<{
    createWritable: () => Promise<WritableStream<Uint8Array>>;
  }>;
};

async function attachmentWorker() {
  const scope = new URL("./report-attachment/", new URL(workerUrl, window.location.href));
  const registration = await navigator.serviceWorker.register(workerUrl, { scope: scope.href });
  const worker = registration.active ?? registration.waiting ?? registration.installing;
  if (!worker) throw new DOMException("Download worker unavailable", "InvalidStateError");
  await new Promise<void>((resolve, reject) => {
    const timeout = window.setTimeout(() => finish(false), 10_000);
    const finish = (ready: boolean) => {
      window.clearTimeout(timeout);
      worker.removeEventListener("statechange", check);
      if (ready) resolve();
      else reject(new DOMException("Download worker unavailable", "InvalidStateError"));
    };
    const check = () => {
      if (worker.state === "activated") finish(true);
      if (worker.state === "redundant") finish(false);
    };
    worker.addEventListener("statechange", check);
    check();
  });
  return { worker, scope };
}

function submitAttachment(action: URL, ticket: string) {
  const form = document.createElement("form");
  form.method = "POST";
  form.action = action.href;
  form.target = "_blank";
  form.rel = "noopener noreferrer";
  const credential = document.createElement("input");
  credential.type = "hidden";
  credential.name = "ticket";
  credential.value = ticket;
  form.append(credential);
  document.body.append(form);
  try {
    form.submit();
  } finally {
    form.remove();
  }
}

async function saveBrowserAttachment(path: string, filename: string) {
  const action = new URL(`${API_V1_URL}${path}`, window.location.origin);
  const localWorker = await attachmentWorker().catch(() => null);
  const { ticket } = await staffRequest<{ ticket: string }>(`${path}-ticket`, { method: "POST" });
  if (!localWorker) {
    // Keep native navigation available when the browser disables service workers.
    submitAttachment(action, ticket);
    return;
  }
  const attachment = new URL(crypto.randomUUID(), localWorker.scope);
  const channel = new MessageChannel();
  type Result = { status: number; body?: ApiErrorBody };
  try {
    const result = await guardNetwork(new Promise<Result>((resolve, reject) => {
      const timeout = window.setTimeout(() => reject(apiError(503, { code: "storage_unavailable" })), 65_000);
      channel.port1.onmessage = ({ data }: MessageEvent<Result>) => {
        window.clearTimeout(timeout);
        resolve(data);
      };
      try {
        localWorker.worker.postMessage({ attachment: attachment.href, action: action.href, ticket, filename }, [channel.port2]);
      } catch (error) {
        window.clearTimeout(timeout);
        reject(error);
      }
    }));
    if (result.status !== 200) throw apiError(result.status, result.body ?? {});
    const anchor = document.createElement("a");
    anchor.href = attachment.href;
    anchor.click();
  } finally {
    channel.port1.close();
  }
}

/** Stream into the chosen file on browsers that expose a native file writer. */
export async function savePreparedReport(path: string, filename: string) {
  const browser = window as ExportFileWindow;
  if (!browser.showSaveFilePicker) return saveBrowserAttachment(path, filename);
  let file;
  try {
    file = await browser.showSaveFilePicker({ suggestedName: filename });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") return;
    if (error instanceof DOMException && ["SecurityError", "NotAllowedError"].includes(error.name)) {
      return saveBrowserAttachment(path, filename);
    }
    throw error;
  }
  if (typeof file.createWritable !== "function") return saveBrowserAttachment(path, filename);
  let writer;
  try {
    writer = await file.createWritable();
  } catch (error) {
    if (error instanceof DOMException && ["SecurityError", "NotAllowedError"].includes(error.name)) {
      return saveBrowserAttachment(path, filename);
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
    return saveBrowserAttachment(path, filename);
  }
  await response.body.pipeTo(writer);
}
