import { LogoLoader } from "../../../components/LogoLoader";
import { formatEventDateTime } from "../formatEventDateTime";
import { t } from "@lingui/core/macro";
import { lazy, Suspense, useState } from "react";
import { useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { memberRequest } from "../../../lib/api";
import { StructuredApiError } from "../../../lib/api/errors";
import { isRetryable } from "../../../lib/api/errors";
import { Card, ConfirmDialog, ErrorText } from "../../../components/ui";
import { useUnsavedWork } from "../../../lib/unsavedWork";
// Loaded only when a signed-out reader needs it (these pages are usually opened from an email).
const MemberAuthPanel = lazy(() => import("../../members/MemberAuthPanel").then(m => ({ default: m.MemberAuthPanel })));

type Own = { event_id: number; event_title: string; starts_at: string; timezone_name?: string; registration_id: number;
  answer: "yes" | "no" | null; note: string; replied_at: string | null; effect: string; free_on_no: boolean; place_held?: boolean };

const EFFECTS = (): Record<string, string> => ({
  released: t`Your place was released for someone on the waitlist.`,
  due_case: t`Your place was cancelled. Any refund the event's policy allows is reviewed by the organisers.`,
  left_to_staff: t`The organisers will look at your group booking.`,
});

/** The private "Are you still coming?" page: only the registered person sees and answers it. */
export function AttendanceReplyPage() {
  const { eventId, slug } = useParams();
  const url = `/member/events/${Number(eventId)}/attendance/`;
  const client = useQueryClient();
  const own = useQuery({ queryKey: ["member-attendance", eventId], retry: false, queryFn: () => memberRequest<Own>(url) });
  const [note, setNote] = useState("");
  useUnsavedWork(Boolean(note));
  const [confirmNo, setConfirmNo] = useState(false);
  const reply = useMutation({ mutationFn: (answer: "yes" | "no") => memberRequest<Own>(url, {
    method: "POST", body: JSON.stringify({ answer, note }) }),
  onSuccess: data => { client.setQueryData(["member-attendance", eventId], data); setNote(""); } });
  // Decision 588: only an outage is retried; a refusal (not registered, event gone, events off) gets the way out.
  // UIUX-AUDIT-1.0.0 (UX-A): these links arrive by email, so signed out is the usual case -- sign in here, then the page loads.
  if (own.error instanceof StructuredApiError && own.error.status === 401) return <Suspense fallback={<LogoLoader label={t`Loading…`} />}><MemberAuthPanel makerspaceSlug={slug ?? ""} onAuthenticated={() => client.invalidateQueries({ queryKey: ["member-attendance", eventId] })} /></Suspense>;
  if (own.error) return <div className="mx-auto grid max-w-xl gap-3 p-4">{isRetryable(own.error)
    ? <ErrorText message={t`Couldn't load this page. Try again.`} onRetry={() => { void own.refetch(); }} />
    : <><ErrorText message={t`This page is not available.`} />
      <a className="desk-button justify-self-start" href={slug ? `/m/${encodeURIComponent(slug)}/member` : "/member"}>{t`Back to your account`}</a></>}</div>;
  if (!own.data) return <LogoLoader label={t`Loading…`} />;
  // Only a released place is final; a group booking left to the organisers can still change its answer.
  const data = own.data, settled = data.effect === "released" || data.effect === "due_case";
  // A cancelled or declined registration has no place to keep, whatever was answered before.
  const gone = data.place_held === false;
  const freesPlace = data.free_on_no && data.effect !== "left_to_staff";
  return <div className="mx-auto grid max-w-xl gap-4 p-4">
    <h1 className="font-display text-2xl text-ink">{t`Are you still coming?`}</h1>
    <p className="text-ink">{data.event_title}, {formatEventDateTime(data.starts_at, data.timezone_name)}</p>
    {reply.error ? <ErrorText message={reply.error.message} /> : null}
    <p role="status" className={data.answer && !gone ? "text-ink" : "sr-only"}>{data.answer && !gone ? data.answer === "yes" ? t`You answered: still coming.` : t`You answered: not coming.` : ""}</p>
    {data.effect !== "none" && (settled || !gone) ? <Card><p className="text-sm text-ink">{EFFECTS()[data.effect]}</p></Card> : null}
    {gone ? <Card><p className="text-sm text-ink">{t`You no longer have a place at this event. You can register again from the event page, or join the waitlist if it is full.`}</p></Card> : null}
    {settled || gone ? null : <Card><div className="grid gap-3">
      <label className="grid gap-1 text-sm text-ink">{t`A note for the organisers (optional)`}<textarea className="desk-input min-h-20" maxLength={1000} value={note} onChange={e => setNote(e.target.value)} /></label>
      {freesPlace ? <p className="text-sm text-muted">{t`If you answer No, your place goes to someone else.`}</p> : null}
      <div className="flex flex-wrap gap-2">
        <button type="button" className="desk-button" disabled={reply.isPending} onClick={() => reply.mutate("yes")}>{t`Yes, I'm coming`}</button>
        <button type="button" className="desk-button" disabled={reply.isPending} onClick={() => freesPlace ? setConfirmNo(true) : reply.mutate("no")}>{t`No, I can't come`}</button>
      </div>
    </div></Card>}
    {/* Answering No can hand the place to the waitlist and cannot be taken back: say so first. */}
    <ConfirmDialog open={confirmNo} tone="danger" pending={reply.isPending} error={reply.error} title={t`Give up your place?`}
      message={t`Your place goes to someone else straight away. You cannot take this answer back.`} confirmLabel={t`Yes, give up my place`}
      cancelLabel={t`Keep my place`} onCancel={() => setConfirmNo(false)}
      onConfirm={() => reply.mutate("no", { onSuccess: () => setConfirmNo(false) })} />
  </div>;
}
