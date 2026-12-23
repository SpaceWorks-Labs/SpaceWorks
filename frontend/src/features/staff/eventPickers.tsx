import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { staffRequest } from "../../lib/api";
import { AsyncSearchPicker, type PickerOption } from "./AsyncSearchPicker";
import { ActionControl, ErrorBlock } from "../../components/ui";
import { eventOptions } from "./eventTicketingApi";
import type { EventRegistration } from "./eventsApiTypes";
import { useEventEligibleMembers, useEventRegistrations } from "./eventsRegistrationApi";

/** Finding a team or a person of one event by name; every form sends the id the choice carries, nobody types it. */
type OneProps = { eventId: number; label: string; helper?: string; value: PickerOption | null; onChange: (next: PickerOption | null) => void; disabled?: boolean };
type ManyProps = Omit<OneProps, "value" | "onChange"> & { value: PickerOption[]; onChange: (next: PickerOption[]) => void };
type TeamRow = { id: number; name: string; state: string; member_count: number };

const message = (error: unknown) => error instanceof Error ? error.message : error ? t`Could not search.` : null;
const one = (value: PickerOption | null) => value ? [value] : [];
/** Choosing another replaces the first; removing the chip clears it. */
const last = (onChange: OneProps["onChange"]) => (next: PickerOption[]) => onChange(next[next.length - 1] ?? null);

export function useEventTeams(eventId: number, term: string, state = "") {
  const query = new URLSearchParams({ page: "1", ...(term ? { q: term } : {}), ...(state ? { state } : {}) });
  return useQuery({ queryKey: ["programme-teams", eventId, "search", term, state], gcTime: 0, retry: false,
    queryFn: () => staffRequest<{ results: TeamRow[] }>(`/admin/events/${eventId}/teams/?${query}`) });
}

export function TeamPicker({ eventId, value, onChange, state, exclude, ...rest }: OneProps & { state?: string; exclude?: number }) {
  const [term, setTerm] = useState("");
  const teams = useEventTeams(eventId, term, state);
  const options = (teams.data?.results ?? []).filter(row => row.id !== exclude)
    .map(row => ({ id: row.id, label: row.name, detail: t`${ph({ memberCount: row.member_count })} members` }));
  return <AsyncSearchPicker {...rest} placeholder={t`Search teams by name`} selected={one(value)} options={options}
    loading={teams.isFetching && !teams.data} error={message(teams.error)} onSearch={setTerm} onChange={last(onChange)} emptyText={t`No team matches.`} />;
}

/** A person's place at the event. The option's id is the registration, or the member with `by="member"`. */
function useRegistrationOptions(eventId: number, by: "registration" | "member") {
  const [term, setTerm] = useState("");
  const rows = useEventRegistrations(eventId, 1, { q: term });
  const options = (rows.data?.results ?? []).flatMap(row => {
    const id = by === "member" ? row.member_id : row.id;
    return id ? [{ id, label: row.name || t`No name given` }] : [];
  });
  return { options, setTerm, loading: rows.isFetching && !rows.data, error: message(rows.error) };
}

export function RegistrationPicker({ eventId, value, onChange, ...rest }: OneProps) {
  const { options, setTerm, loading, error } = useRegistrationOptions(eventId, "registration");
  return <AsyncSearchPicker {...rest} placeholder={t`Search by name or email`} selected={one(value)} options={options} loading={loading}
    error={error} onSearch={setTerm} onChange={last(onChange)} emptyText={t`Nobody registered matches.`} />;
}

export function ParticipantsPicker({ eventId, value, onChange, ...rest }: ManyProps) {
  const { options, setTerm, loading, error } = useRegistrationOptions(eventId, "member");
  return <AsyncSearchPicker {...rest} placeholder={t`Search by name or email`} selected={value} options={options} loading={loading}
    error={error} onSearch={setTerm} onChange={onChange} emptyText={t`Nobody registered matches.`} />;
}

/** Everyone whose place is live, once each; loaded only when asked for. */
export function ChooseEveryone({ eventId, limit, onChange }: { eventId: number; limit: number; onChange: (next: PickerOption[]) => void }) {
  const load = useMutation({ mutationFn: () => eventOptions<EventRegistration>(`/admin/events/${eventId}/registrations/`), onSuccess: rows => {
    const live = rows.filter(row => row.member_id && (row.status === "registered" || row.status === "attended"));
    onChange([...new Map(live.map(row => [row.member_id!, { id: row.member_id!, label: row.name || t`No name given` }])).values()].slice(0, limit));
  } });
  return <div className="grid justify-items-start gap-2">
    <ActionControl action={{ label: t`Choose everyone registered`, pending: load.isPending, pendingLabel: t`Loading people…`, onClick: () => load.mutate() }} />
    <ErrorBlock error={load.error} /></div>;
}

/** Members of the space, whether or not they registered. */
export function SpaceMemberPicker({ eventId, value, onChange, ...rest }: OneProps) {
  const [term, setTerm] = useState("");
  const free = useEventEligibleMembers(eventId, term), registered = useRegistrationOptions(eventId, "member");
  const options = [...(free.data?.results ?? []).map(row => ({ id: row.member_id, label: row.display_name })), ...registered.options];
  return <AsyncSearchPicker {...rest} placeholder={t`Search by name or email`} selected={one(value)}
    options={[...new Map(options.map(row => [row.id, row])).values()]} loading={(free.isFetching && !free.data) || registered.loading}
    error={message(free.error) ?? registered.error} onSearch={next => { setTerm(next); registered.setTerm(next); }} onChange={last(onChange)} emptyText={t`No member matches.`} />;
}
