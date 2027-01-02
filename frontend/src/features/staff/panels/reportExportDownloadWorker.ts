/// <reference lib="webworker" />

export {};
declare const self: ServiceWorkerGlobalScope;

type PendingAttachment = { response: Response; take: () => void };
const attachments = new Map<string, PendingAttachment>();

self.addEventListener("install", event => event.waitUntil(self.skipWaiting()));

self.addEventListener("message", event => {
  const port = event.ports[0];
  if (!port) return;
  const { attachment, action, ticket, filename } = event.data;
  if (typeof attachment !== "string" || !attachment.startsWith(self.registration.scope)
    || typeof action !== "string" || typeof ticket !== "string" || typeof filename !== "string") {
    port.close();
    return;
  }
  event.waitUntil(prepareAttachment(attachment, action, ticket, filename, port));
});

async function prepareAttachment(attachment: string, action: string, ticket: string, filename: string, port: MessagePort) {
  const controller = new AbortController();
  const headerTimeout = self.setTimeout(() => controller.abort(), 60_000);
  try {
    // Use the normal CORS admission on split hosts. The one-use form ticket carries
    // the original session proof, so the worker has no browser bearer or cookies.
    const upstream = await fetch(action, {
      method: "POST", body: new URLSearchParams({ ticket }), credentials: "omit",
      cache: "no-store", redirect: "error", signal: controller.signal,
    });
    if (!upstream.ok) {
      port.postMessage({ status: upstream.status, body: await upstream.json().catch(() => ({})) });
      return;
    }
    if (!upstream.body) {
      port.postMessage({ status: 503, body: { code: "storage_unavailable" } });
      return;
    }
    // Once the response is open, the download can take as long as the file requires.
    self.clearTimeout(headerTimeout);
    const disposition = upstream.headers.get("Content-Disposition");
    const headers = new Headers({
      "Content-Type": "application/octet-stream",
      "Content-Disposition": disposition && /^attachment(?:;|$)/i.test(disposition)
        ? disposition : `attachment; filename*=UTF-8''${encodeURIComponent(filename).replaceAll("'", "%27")}`,
      "Cache-Control": "private, no-store",
      "X-Content-Type-Options": "nosniff",
    });
    const response = new Response(upstream.body, { headers });
    // Keep the worker alive until the browser claims the stream. A lost tab or
    // blocked navigation releases the unopened stream without retaining a file.
    await new Promise<void>(resolve => {
      const timeout = self.setTimeout(() => {
        attachments.delete(attachment);
        void response.body?.cancel().catch(() => undefined);
        resolve();
      }, 15_000);
      attachments.set(attachment, { response, take: () => { self.clearTimeout(timeout); resolve(); } });
      port.postMessage({ status: 200 });
    });
  } catch {
    port.postMessage({ status: 503, body: { code: "storage_unavailable" } });
  } finally {
    self.clearTimeout(headerTimeout);
    port.close();
  }
}

self.addEventListener("fetch", event => {
  const attachment = attachments.get(event.request.url);
  if (event.request.method !== "GET" || event.request.mode !== "navigate" || !attachment) return;
  attachments.delete(event.request.url);
  event.respondWith(attachment.response);
  attachment.take();
});
