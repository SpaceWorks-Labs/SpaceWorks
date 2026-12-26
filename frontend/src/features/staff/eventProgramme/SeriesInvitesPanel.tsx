import { ph, plural, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ActionControl, Card, EmptyState, ErrorText, PagePager, StatusPill } from "../../../components/ui";
import { staffRequest } from "../../../lib/api";
import { useEventDateTime } from "../../events/EventTimeInput";
import type { Paginated } from "../eventsApiTypes";
import { eventErrorText } from "../eventUi";
import { EventTimeInput } from "../../events/EventTimeInput";
import { BoxArt } from "../../../components/BoxSpinner";
import { isRetryable } from "../../../lib/api/errors";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { useStepBackPage } from "../../../lib/useStepBackPage";
import { useUnsavedWork } from "../../../lib/unsavedWork";

type SeriesInvite = { id: number; expires_at: string | null; revoked_at: string | null; created_at: string };
const MAX_BATCH = 200;
const EMAIL = /^[^\s@,;]+@[^\s@,;]+\.[^\s@,;]+$/;

/** Split pasted text into addresses: commas, semicolons, spaces or new lines all separate them. */
export function parseEmails(text: string) {
  const parts = text.split(/[\s,;]+/).map(part => part.trim().toLowerCase()).filter(Boolean);
  const unique = [...new Set(parts)];
  return { valid: unique.filter(part => EMAIL.test(part)), invalid: unique.filter(part => !EMAIL.test(part)) };
}

/**
 * The series allowlist (parity E-F3, B12): an address on it may register for every occurrence of an invite-only
 * series. Entries keep a digest of the address only, so the list shows when each was added, never the email.
 */
export function SeriesInvitesPanel({ seriesId, disabled = false, timeZone }: { seriesId: number; disabled?: boolean; timeZone?: string }) {
  const dateTime = useEventDateTime();
  const client = useQueryClient();
  const [page, setPage] = useState(1);
  const [text, setText] = useState("");
  const [expires, setExpires] = useState<string | null>(null);
  const [result, setResult] = useState("");
  useUnsavedWork(Boolean(text));
  const key = ["event-series-invites", seriesId];
  const rows = useQuery({ queryKey: [...key, page], retry: false,
    queryFn: () => staffRequest<Paginated<SeriesInvite>>(`/admin/event-series/${seriesId}/invites/?page=${page}`) });
  useStepBackPage(rows, page, setPage);
  const add = useMutation({
    mutationFn: (emails: string[]) => staffRequest<{ created: SeriesInvite[]; skipped: number }>(`/admin/event-series/${seriesId}/invites/`,
      { method: "POST", body: JSON.stringify({ emails, ...(expires ? { expires_at: expires } : {}) }) }),
    onSuccess: data => {
      // What was not an address stays in the box, so it can be corrected.
      setText(value => parseEmails(value).invalid.join("\n"));
      setResult(`${plural(ph({ createdCount: data.created.length }), { one: "# address added.", other: "# addresses added." })}${data.skipped ? ` ${plural(ph({ skipped: data.skipped }), { one: "# was already on the list.", other: "# were already on the list." })}` : ""}`);
      void client.invalidateQueries({ queryKey: key });
    },
  });
  const revoke = useMutation({
    mutationFn: (id: number) => staffRequest<SeriesInvite>(`/admin/event-series-invites/${id}/revoke/`, { method: "POST", body: "{}" }),
    onSuccess: () => client.invalidateQueries({ queryKey: key }),
  });
  const parsed = parseEmails(text);
  const tooMany = parsed.valid.length > MAX_BATCH;
  return <section className="grid gap-4" aria-labelledby={`series-invites-${seriesId}`}>
    <div><h3 id={`series-invites-${seriesId}`} className="title-section">{t`Invited people`}</h3>
      <p className="mt-1 max-w-[65ch] text-sm text-muted">{t`People on this list can sign up for every date in the series while sign-up is by invitation. Addresses are stored only as a fingerprint, so they are not shown again.`}</p></div>
    <Card><form className="grid gap-3" onSubmit={event => { event.preventDefault(); setResult(""); if (parsed.valid.length && !tooMany) add.mutate(parsed.valid); }}>
      <label className="grid gap-1 text-sm font-semibold">{t`Email addresses`}
        <textarea className="desk-input min-h-28 font-normal" value={text} disabled={disabled} onChange={event => setText(event.target.value)}
          placeholder={t`One per line, or separated by commas`} /></label>
      <EventTimeInput label={t`Invitation ends (optional)`} value={expires} timeZone={timeZone} disabled={disabled} onChange={setExpires} />
      <p className="text-sm text-muted" aria-live="polite">{parsed.valid.length ? plural(ph({ validCount: parsed.valid.length }), { one: "# address ready to add.", other: "# addresses ready to add." }) : t`Paste the addresses to invite.`}
        {parsed.invalid.length ? ` ${t`Not an address: ${ph({ invalid: parsed.invalid.slice(0, 3).join(", ") })}`}` : ""}</p>
      {tooMany ? <p role="alert" className="text-sm text-danger">{t`Add at most ${MAX_BATCH} addresses at a time.`}</p> : null}
      <button type="submit" className="desk-button-primary justify-self-start" disabled={disabled || add.isPending || !parsed.valid.length || tooMany}>{add.isPending ? <><BoxArt size={16} mono />{t`Adding…`}</> : t`Add to the list`}</button>
      {result ? <LiveStatus className="text-sm text-success-ink">{result}</LiveStatus> : null}
      {add.error ? <p role="alert" className="text-sm text-danger">{eventErrorText(add.error)}</p> : null}
    </form></Card>
    {rows.error ? <ErrorText message={eventErrorText(rows.error)} onRetry={isRetryable(rows.error) ? () => { void rows.refetch(); } : undefined} /> : null}
    {rows.data && !rows.data.results.length ? <EmptyState message={t`Nobody is on the list yet.`} /> : null}
    {rows.data?.results.length ? <ul className="grid gap-2" aria-label={t`Allowlist entries`}>{rows.data.results.map(row => <li key={row.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-panel p-3">
      <div className="min-w-0 text-sm"><p className="font-semibold text-ink">{t`Entry ${ph({ id: row.id })}`}</p>
        <p className="tabular-nums text-muted">{t`Added ${ph({ createdAt: dateTime(row.created_at) })}`}{row.expires_at ? ` · ${t`ends ${ph({ expiresAt: dateTime(row.expires_at) })}`}` : ""}</p></div>
      {row.revoked_at ? <StatusPill label={t`Removed`} /> : <ActionControl action={{ label: t`Remove entry ${ph({ id: row.id })}`, tone: "danger",
        disabled: disabled || revoke.isPending, pending: revoke.isPending && revoke.variables === row.id,
        confirm: { title: t`Remove this entry?`, message: t`This person can no longer register through the series list. Add them again if you change your mind.`, confirmLabel: t`Remove entry` },
        onClick: () => revoke.mutate(row.id) }} />}
    </li>)}</ul> : null}
    {revoke.error ? <p role="alert" className="text-sm text-danger">{eventErrorText(revoke.error)}</p> : null}
    <PagePager page={page} setPage={setPage} count={rows.data?.count} next={rows.data?.next} />
  </section>;
}
