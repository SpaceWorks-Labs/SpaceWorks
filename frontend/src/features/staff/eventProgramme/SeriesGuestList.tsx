import { formatDateTime } from "../../../lib/format";
import { formatEventDateTime } from "../../events/formatEventDateTime";
import { ph, t } from "@lingui/core/macro";
import { registrationStatusLabel } from "../../members/registrationLabels";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { staffRequest } from "../../../lib/api";
import { eventErrorText } from "../eventUi";
import { CustomAnswersView } from "../../forms/CustomAnswersView";
import type { CustomAnswerSnapshot, CustomAnswerSnapshotV2 } from "../../forms/customFormTypes";
import { PrivateAnswers } from "../eventRoster/PrivateAnswers";
import { sessionScope, useClearDeniedQuery } from "./sessionScope";
import { EventPanelPager } from "../EventPanelPager";
import { LogoLoader } from "../../../components/LogoLoader";
import { eventSeriesKeys } from "../eventSeriesApi";
import { useStepBackPage } from "../../../lib/useStepBackPage";
// F6: one page at the occurrence list's maximum, so the date filter and labels need no paging of their own.
const OCCURRENCE_FILTER_PAGE = 200;
const STATUSES = ["registered", "attended", "waitlisted", "cancelled", "pending_approval", "rejected"];
type Occurrence = { id: number; starts_at: string; timezone_name?: string | null };
type Guest = { member_id: number | null; registration_id: number | null; name?: string; occurrences: { event_id: number; registration_id: number; name?: string; status: string; attended_at: string | null; email?: string; phone?: string; custom_answers?: CustomAnswerSnapshot | CustomAnswerSnapshotV2 | null }[] };
export function SeriesGuestList({ seriesId }: { seriesId: number }) {
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState("");
  const [attendance, setAttendance] = useState("");
  const [event, setEvent] = useState("");
  const filters = new URLSearchParams({ page: String(page), ...(status ? { status } : {}), ...(attendance ? { attendance } : {}), ...(event ? { event_id: event } : {}) });
  const key = ["event-series-guests", seriesId, filters.toString(), ...sessionScope()];
  const query = useQuery({ queryKey: key, queryFn: () => staffRequest<{ count: number; next: string | null; previous: string | null; results: Guest[] }>(`/admin/event-series/${seriesId}/guests/?${filters}`) });
  useStepBackPage(query, page, setPage);
  const denied = useClearDeniedQuery(query.error, key);
  const sessions = useQuery({ queryKey: [...eventSeriesKeys.occurrences(seriesId), "guest-filter", ...sessionScope()],
    queryFn: () => staffRequest<{ results: Occurrence[] }>(`/admin/event-series/${seriesId}/occurrences/?page=1&page_size=${OCCURRENCE_FILTER_PAGE}`) });
  // Dated in the event's own zone, never "Occurrence 4123": staff think in sessions, not ids.
  const dated = (sessions.data?.results ?? []).filter(row => typeof row?.id === "number" && typeof row.starts_at === "string");
  const when = new Map(dated.map(row => [row.id, formatEventDateTime(row.starts_at, row.timezone_name || undefined)]));
  const sessionDate = (id: number) => when.get(id) ?? t`Date unavailable`;
  if (denied) return <p role="alert" className="text-sm text-danger">{t`This guest list is no longer available for your access.`}</p>;
  return <section className="grid gap-4" aria-label={t`Series guest list`}><h3 className="title-section">{t`Guests across this series`}</h3><p className="text-sm text-muted">{t`Guests are counted once across occurrences you may access. Each occurrence keeps its own attendance and registration state.`}</p>
    <div className="grid gap-3 sm:grid-cols-3"><label className="grid gap-1 text-sm">{t`Registration status`}<select className="desk-input" value={status} onChange={e => { setStatus(e.target.value); setPage(1); }}><option value="">{t`All statuses`}</option>{STATUSES.map(item => <option key={item} value={item}>{registrationStatusLabel(item)}</option>)}</select></label>
      <label className="grid gap-1 text-sm">{t`Attendance`}<select className="desk-input" value={attendance} onChange={e => { setAttendance(e.target.value); setPage(1); }}><option value="">{t`Any`}</option><option value="attended">{t`Attended`}</option><option value="not_attended">{t`Not attended`}</option></select></label>
      <label className="grid gap-1 text-sm">{t`Session date`}<select className="desk-input" value={event} onChange={e => { setEvent(e.target.value); setPage(1); }}><option value="">{t`All dates`}</option>{dated.map(row => <option key={row.id} value={String(row.id)}>{when.get(row.id)}</option>)}</select></label></div>
    {query.isLoading ? <LogoLoader label={t`Loading series guests…`} size={48} className="min-h-16 py-3" /> : null}{query.error ? <p role="alert" className="text-sm text-danger">{eventErrorText(query.error)}</p> : null}
    <ul className="grid gap-3">{query.data?.results.map((guest, index) => <li key={`${guest.member_id}-${guest.registration_id}-${index}`} className="grid gap-2 rounded-2xl border border-line bg-panel p-4"><h4 className="font-semibold">{guest.name ?? guest.occurrences[0]?.name ?? t`Guest ${ph({ number: index + 1 + (page - 1) * 24 })}`}</h4><ul className="grid gap-1 text-sm text-muted">{guest.occurrences.map(occurrence => <li key={occurrence.registration_id} className="grid gap-2">{t`${ph({ sessionDate: sessionDate(occurrence.event_id) })} · ${ph({ registrationStatusLabel: registrationStatusLabel(occurrence.status) })}`}{occurrence.attended_at ? t` · checked in ${ph({ attendedAt: formatDateTime(occurrence.attended_at) })}` : ""}
      {occurrence.email !== undefined || occurrence.phone !== undefined || occurrence.custom_answers !== undefined ? <details><summary className="min-h-11 cursor-pointer text-ink">{t`Authorized registration details`}</summary><div className="grid gap-2 py-2">{occurrence.email ? <p>{t`Email: ${ph({ occurrenceEmail: occurrence.email })}`}</p> : null}{occurrence.phone ? <p>{t`Phone: ${ph({ phone: occurrence.phone })}`}</p> : null}{occurrence.custom_answers ? <CustomAnswersView snapshot={occurrence.custom_answers} /> : null}<PrivateAnswers row={occurrence} name={occurrence.name ?? ""} /></div></details> : null}
    </li>)}</ul></li>)}</ul>
    {query.data?.count === 0 ? <p className="text-sm text-muted">{t`No guests match these filters.`}</p> : null}
    <EventPanelPager page={page} setPage={setPage} count={query.data?.count} next={query.data?.next} />
  </section>;
}
