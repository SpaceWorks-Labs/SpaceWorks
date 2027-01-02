import { tenantPublicRequestBlob } from "../../lib/api";
import { eventFileName } from "./eventConfirmation";

export async function downloadEventCalendar(slug: string, event: { public_token: string; title: string }) {
  const blob = await tenantPublicRequestBlob(slug, `/public/${encodeURIComponent(slug)}/events/${encodeURIComponent(event.public_token)}/calendar.ics`);
  saveCalendarBlob(blob, event.title, event.public_token);
}

export function saveCalendarBlob(blob: Blob, title: string, eventId?: number | string) {
  const url = URL.createObjectURL(blob);
  try {
    const link = document.createElement("a");
    link.href = url;
    link.download = `${eventFileName(title, eventId)}.ics`;
    link.click();
  } finally { window.setTimeout(() => URL.revokeObjectURL(url), 1000); }
}
