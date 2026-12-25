import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { LogoLoader } from "../../components/LogoLoader";
import { Field } from "../../components/ui";
import { SearchField } from "../../components/ui/SearchField";
import { formatDate } from "../../lib/format";
import { useDebouncedValue } from "../../lib/useDebouncedValue";
import { financeApi, type FinanceEventOption } from "./financeApi";

/**
 * Pick an event by name (screens-09 F14). The events list belongs to the event staff, so finance staff who cannot
 * read it, or who see none in it, still type the number.
 */
export function FinanceEventPicker({ makerspaceId, value, onChange }: { makerspaceId: number; value: string; onChange: (eventId: string, title?: string) => void }) {
  const [search, setSearch] = useState("");
  const [chosen, setChosen] = useState<FinanceEventOption | null>(null);
  const term = useDebouncedValue(search.trim());
  const events = useQuery({ queryKey: ["finance-event-options", makerspaceId, term], queryFn: () => financeApi.eventOptions(makerspaceId, term),
    retry: false, placeholderData: previous => previous });
  if (events.isPending) return <LogoLoader label={t`Loading events…`} size={32} className="min-h-11" />;
  const found = events.data?.results ?? [];
  if (events.isError || (!found.length && !term && !search)) return <Field label={t`Event number`} hint={t`Shown on the event's page in the console.`}>
    <input className="desk-input" inputMode="numeric" value={value} onChange={event => onChange(event.target.value.replace(/\D/g, ""))} /></Field>;
  const rows = chosen && !found.some(row => row.id === chosen.id) ? [chosen, ...found] : found;
  return <div className="grid gap-3 sm:grid-cols-2">
    <Field label={t`Find an event`}><SearchField className="desk-input" value={search} placeholder={t`Search by name`} onChange={event => setSearch(event.target.value)} /></Field>
    <Field label={t`Event`} hint={!found.length ? t`No events match your search.` : events.data?.next ? t`Showing the latest events. Search by name to find an older one.` : undefined}>
      <select className="desk-input" value={value} onChange={event => {
        const picked = rows.find(row => String(row.id) === event.target.value) ?? null;
        setChosen(picked);
        onChange(event.target.value, picked?.title);
      }}>
        <option value="">{t`Choose an event`}</option>
        {rows.map(row => <option key={row.id} value={String(row.id)}>{row.title} · {formatDate(row.starts_at, { dateStyle: "medium", timeZone: row.timezone_name })}</option>)}
      </select></Field>
  </div>;
}
