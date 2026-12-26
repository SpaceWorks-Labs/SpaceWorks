import { isRetryable, placeFieldErrors } from "../../../lib/api/errors";
import { QueryErrors } from "../../../components/ui/QueryErrors";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ErrorText, Field, StatusPill } from "../../../components/ui";
import { formatDate, formatList } from "../../../lib/format";
import { parseIntegerDraft } from "../../../lib/integerDraft";
import { boxText } from "../../../lib/typedNumber";
import { guestErrorText } from "../../guestPasses/api";
import { communityKeys, communityMemberApi } from "../api";
import { creditLabel, creditStatusLabel, entryStatusLabel, hoursLabel } from "../labels";
import { LogoLoader } from "../../../components/LogoLoader";
import { useUnsavedForm } from "../../../lib/unsavedWork";

/** The credits as a locale list ("2 free days and $5.00 off"), named in one message (line-web-02-r2 F7, P1-F12). */
function creditsWaitingText(labels: string[]) {
  const credits = formatList(labels);
  return t`Credits waiting for your next charge: ${credits}`;
}

/** A member's volunteer hours and the credits they earned (decision 223 k). Hidden when the feature is off. */
export function VolunteerLog({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const [form, setForm] = useState({ minutes: "", day: "", description: "" });
  useUnsavedForm(form);
  const hours = useQuery({ queryKey: communityKeys.myHours(makerspaceId), queryFn: () => communityMemberApi.hours(makerspaceId), retry: false });
  const credits = useQuery({ queryKey: communityKeys.myCredits(makerspaceId), queryFn: () => communityMemberApi.credits(makerspaceId), retry: false, enabled: hours.isSuccess });
  // line-web-04b-r5: minutes are read as a whole number from 1 to 1440; once typed in, an emptied or unreadable box is
  // named at the box and nothing is sent.
  const [touched, setTouched] = useState(false);
  const minutes = parseIntegerDraft(form.minutes, 1, 1440);
  const log = useMutation({
    mutationFn: (worked: number) => communityMemberApi.logHours(makerspaceId, { minutes: worked, worked_on: form.day, description: form.description.trim() }),
    onSuccess: () => { setForm({ minutes: "", day: "", description: "" }); setTouched(false); void client.invalidateQueries({ queryKey: communityKeys.myHours(makerspaceId) }); },
  });
  const ready = minutes.value !== null && Boolean(form.day);
  const send = () => { if (minutes.value !== null && form.day && !log.isPending) log.mutate(minutes.value); };
  const errors = placeFieldErrors(log.error, ["minutes", "worked_on", "description"], log.error ? guestErrorText(log.error) : "");
  if (hours.error && isRetryable(hours.error)) return <QueryErrors queries={[hours, credits]} />;
  if (hours.isError) return null;
  const entries = hours.data ?? [];
  const available = (credits.data ?? []).filter((row) => row.status === "available");
  return <section aria-labelledby="volunteer-log-title" className="desk-panel grid gap-4 p-5">
    <div><h2 id="volunteer-log-title" className="title-panel">{t`Volunteering`}</h2>
      <p className="mt-1 text-sm text-muted">{t`Log the time you gave. Once staff approve it, hours can earn a credit on your next membership charge.`}</p></div>
    {credits.error && isRetryable(credits.error) ? <QueryErrors queries={[credits]} /> : null}
    {available.length ? <p className="text-sm text-success-ink">{creditsWaitingText(available.map(creditLabel))}</p> : null}
    <form className="grid gap-3" aria-label={t`Log volunteer hours`} onSubmit={(event) => { event.preventDefault(); send(); }}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label={t`Minutes`} error={(touched ? minutes.error : null) ?? errors.on("minutes")}><input className="desk-input" type="number" min={1} max={1440} value={form.minutes.replace("\u0000", "")}
          onChange={(event) => { setTouched(true); setForm({ ...form, minutes: boxText(event.target) }); }} /></Field>
        <Field label={t`Day`} error={errors.on("worked_on")}><input className="desk-input" type="date" value={form.day} onChange={(event) => setForm({ ...form, day: event.target.value })} /></Field>
      </div>
      <Field label={t`What you did (optional)`} error={errors.on("description")}><input className="desk-input" maxLength={200} value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} /></Field>
      <div><button type="submit" className="desk-button-brand min-h-11" disabled={!ready || log.isPending}>{log.isPending ? t`Sending…` : t`Send for approval`}</button></div>
      {errors.general ? <ErrorText message={errors.general}
        onRetry={log.error && isRetryable(log.error) && ready ? send : undefined} /> : null}
    </form>
    {hours.isLoading ? <LogoLoader label={t`Loading your hours…`} size={48} className="min-h-16 py-3" /> : null}
    {entries.length ? <ul className="grid gap-2" aria-label={t`Your volunteer hours`}>
      {entries.map((row) => <li key={row.id} className="flex flex-wrap items-center gap-2 rounded-control border border-line p-3 text-sm">
        <span className="min-w-0 flex-1 basis-40 text-ink">{hoursLabel(row.minutes)} · {formatDate(row.worked_on)}{row.description ? <span className="text-muted"> · {row.description}</span> : null}
          {row.status === "rejected" && row.review_note ? <span className="mt-1 block text-muted [overflow-wrap:anywhere]">{t`Reason from staff: ${ph({ reviewNote: row.review_note })}`}</span> : null}</span>
        <StatusPill tone={row.status === "approved" ? "success" : row.status === "rejected" ? "danger" : "warn"} label={entryStatusLabel(row.status)} />
      </li>)}
    </ul> : hours.isSuccess ? <p className="text-sm text-muted">{t`No hours logged yet.`}</p> : null}
    {credits.data?.some((row) => row.status !== "available") ? <details className="text-sm"><summary className="cursor-pointer text-muted">{t`Credit history`}</summary>
      <ul className="mt-2 grid gap-1 text-muted">{credits.data.filter((row) => row.status !== "available").map((row) => <li key={row.id}>{creditLabel(row)} · {creditStatusLabel(row.status)}{row.member_name ? ` · ${row.member_name}` : ""}</li>)}</ul>
    </details> : null}
  </section>;
}
