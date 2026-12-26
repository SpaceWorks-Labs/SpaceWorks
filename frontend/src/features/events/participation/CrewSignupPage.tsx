import { LogoLoader } from "../../../components/LogoLoader";
import { formatEventDateTime } from "../formatEventDateTime";
import { t } from "@lingui/core/macro";
import { lazy, Suspense, useState } from "react";
import { useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { memberRequest } from "../../../lib/api";
import { StructuredApiError } from "../../../lib/api/errors";
import { isRetryable } from "../../../lib/api/errors";
import { ActionControl, Card, ErrorText, StatusBadge } from "../../../components/ui";
import { ownSavedDetails } from "../../accountSavedDetails/api";
import { useUnsavedWork } from "../../../lib/unsavedWork";
// Loaded only when a signed-out reader needs it (these pages are usually opened from an email).
const MemberAuthPanel = lazy(() => import("../../members/MemberAuthPanel").then(m => ({ default: m.MemberAuthPanel })));

type Crew = { id: number; version: number; crew_role: string; state: string; show_publicly: boolean };
type State = { event_id: number; event_title: string; starts_at: string; timezone_name?: string; open: boolean; approval_required: boolean; crew: Crew | null };


/** The crew sign-up link (#128 C-36). A crew place is free; dietary needs stay private (#28). */
export function CrewSignupPage() {
  const labels: Record<string, string> = { applied: t`Waiting for review`, approved: t`You are on the crew`,
    declined: t`Not this time`, withdrawn: t`You withdrew`, removed: t`Removed by the organisers` };
  const { eventId, slug } = useParams();
  const url = `/member/events/${Number(eventId)}/crew-signup/`;
  const client = useQueryClient();
  const state = useQuery({ queryKey: ["member-crew", eventId], retry: false, queryFn: () => memberRequest<State>(url) });
  const [role, setRole] = useState(""), [dietary, setDietary] = useState(""), [notes, setNotes] = useState("");
  const [shown, setShown] = useState(false), [prefillNote, setPrefillNote] = useState("");
  useUnsavedWork(Boolean(role || dietary || notes || shown));
  // Opt-in (#28): Saved details are read only when the member asks, and only the dietary
  // field is copied into this form; nothing leaves the browser until they sign up.
  const prefill = useMutation({ mutationFn: ownSavedDetails, onSuccess: details => {
    const value = details.fields.find(field => field.field_key === "dietary_needs")?.value;
    if (typeof value === "string" && value.trim()) { setDietary(value.slice(0, 300)); setPrefillNote(t`Filled from your Saved details. Edit it if needed.`); }
    else setPrefillNote(t`Your Saved details have no dietary needs.`);
  }, onError: () => setPrefillNote(t`Your Saved details are not available right now.`) });
  const save = (data: State) => client.setQueryData(["member-crew", eventId], data);
  const signup = useMutation({ mutationFn: () => memberRequest<State>(url, { method: "POST",
    body: JSON.stringify({ crew_role: role, dietary, notes, show_publicly: shown }) }),
    onSuccess: data => { save(data); setRole(""); setDietary(""); setNotes(""); setShown(false); setPrefillNote(""); } });
  const withdraw = useMutation({ mutationFn: () => memberRequest<State>(url + "withdraw/", { method: "POST", body: "{}" }), onSuccess: save });
  // Decision 588: only an outage is retried; a closed or refused sign-up gets the way out.
  // UIUX-AUDIT-1.0.0 (UX-A): these links arrive by email, so signed out is the usual case -- sign in here, then the page loads.
  if (state.error instanceof StructuredApiError && state.error.status === 401) return <Suspense fallback={<LogoLoader label={t`Loading…`} />}><MemberAuthPanel makerspaceSlug={slug ?? ""} onAuthenticated={() => client.invalidateQueries({ queryKey: ["member-crew", eventId] })} /></Suspense>;
  if (state.error) return <div className="mx-auto grid max-w-xl gap-3 p-4">{isRetryable(state.error)
    ? <ErrorText message={t`Couldn't load this page. Try again.`} onRetry={() => { void state.refetch(); }} />
    : <><ErrorText message={t`This crew sign-up is not open.`} />
      <a className="desk-button justify-self-start" href={slug ? `/m/${encodeURIComponent(slug)}/member` : "/member"}>{t`Back to your account`}</a></>}</div>;
  if (!state.data) return <LogoLoader label={t`Loading…`} />;
  const data = state.data, live = data.crew && ["applied", "approved"].includes(data.crew.state);
  return <div className="mx-auto grid max-w-xl gap-4 p-4">
    <h1 className="font-display text-2xl text-ink">{t`Join the crew`}</h1>
    <p className="text-ink">{data.event_title}, {formatEventDateTime(data.starts_at, data.timezone_name)}</p>
    {signup.error || withdraw.error ? <ErrorText message={(signup.error ?? withdraw.error)!.message} /> : null}
    {data.crew ? <Card><div className="flex flex-wrap items-center justify-between gap-3">
      <StatusBadge status={data.crew.state} label={labels[data.crew.state] ?? data.crew.state} />
      {live ? <ActionControl action={{ label: t`Withdraw`, tone: "danger", pending: withdraw.isPending,
        confirm: { title: t`Withdraw from the crew?`, message: t`The organisers are told you can no longer help. You can sign up again while the crew list is open.`, confirmLabel: t`Withdraw` },
        onClick: () => withdraw.mutate() }} /> : null}
    </div></Card> : null}
    {!live && data.open ? <Card><form className="grid gap-3" onSubmit={event => { event.preventDefault(); signup.mutate(); }}>
      <label className="grid gap-1 text-sm text-ink">{t`How would you like to help? (optional)`}<input className="desk-input" maxLength={60} value={role} onChange={e => setRole(e.target.value)} placeholder={t`Door, AV, catering`} /></label>
      <label className="grid gap-1 text-sm text-ink">{t`Dietary needs (only counted for catering, never shown with your name)`}<input className="desk-input" maxLength={300} value={dietary} onChange={e => setDietary(e.target.value)} /></label>
      <div className="flex flex-wrap items-center gap-3">
        <button type="button" className="desk-button" disabled={prefill.isPending} onClick={() => prefill.mutate()}>{t`Use my Saved details`}</button>
        <p role="status" className={prefillNote ? "text-sm text-muted" : "sr-only"}>{prefillNote || ""}</p>
      </div>
      <label className="grid gap-1 text-sm text-ink">{t`Anything else the organisers should know`}<textarea className="desk-input min-h-20" maxLength={1000} value={notes} onChange={e => setNotes(e.target.value)} /></label>
      <label className="flex min-h-11 items-center gap-3 text-sm text-ink"><input type="checkbox" checked={shown}
        onChange={e => setShown(e.target.checked)} />{t`Show me in the event's public crew section (needs a public profile)`}</label>
      <p className="text-sm text-muted">{data.approval_required ? t`The organisers review each sign-up.` : t`You join straight away.`} {t`Your crew place is free.`}</p>
      <button type="submit" className="desk-button justify-self-start" disabled={signup.isPending}>{t`Sign up`}</button>
    </form></Card> : null}
  </div>;
}
