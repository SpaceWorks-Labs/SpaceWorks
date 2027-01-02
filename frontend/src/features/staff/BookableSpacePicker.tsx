import { t } from "@lingui/core/macro";
import { useState } from "react";

import { ErrorBlock } from "../../components/ui";
import { AsyncSearchPicker, type PickerOption } from "./AsyncSearchPicker";
import { useBookableSpaces } from "./bookingsApi";

/** screens-01a F10: picks one active space by server search, so a space past the first list page can be found. */
export function BookableSpacePicker({ makerspaceId, label, helper, placeholder, value, onChange }: {
  makerspaceId: number; label: string; helper?: string; placeholder?: string;
  value: PickerOption | null; onChange: (next: PickerOption | null) => void;
}) {
  const [term, setTerm] = useState("");
  const query = new URLSearchParams({ page: "1", ordering: "name", is_active: "true", ...(term ? { q: term } : {}) }).toString();
  const spaces = useBookableSpaces(makerspaceId, 1, query);
  const options = (spaces.data?.results ?? []).filter((space) => space.is_active)
    .map((space) => ({ id: space.id, label: space.name, detail: space.location || undefined }));
  return <div className="grid min-w-0 gap-2">
    <AsyncSearchPicker label={label} helper={helper} placeholder={placeholder} selected={value ? [value] : []} options={options}
      loading={spaces.isFetching && !spaces.data} onSearch={setTerm} onChange={(next) => onChange(next.at(-1) ?? null)}
      emptyText={spaces.isError ? t`The spaces could not be loaded.` : term ? t`No active space matches. Try another name.`
        : t`No active spaces yet. Create a space before taking bookings.`} />
    {spaces.data?.next ? <p className="text-xs text-muted">{t`More spaces match than are listed. Type more of the name to find the others.`}</p> : null}
    <ErrorBlock error={spaces.error} resource={t`the spaces`} onRetry={() => { void spaces.refetch(); }} />
  </div>;
}
