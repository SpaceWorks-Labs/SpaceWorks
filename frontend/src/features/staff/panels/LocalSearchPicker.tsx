import { t } from "@lingui/core/macro";
import { useState } from "react";
import { AsyncSearchPicker } from "../AsyncSearchPicker";

type Item = { id: number; label: string; detail?: string };

/** A type-to-find picker over a list already in memory (persona-fx-lending F11), shown 50 matches at a time. */
export function LocalSearchPicker({ label, placeholder, items, value, disabled = false, onChange }: {
  label: string; placeholder: string; items: Item[]; value: string; disabled?: boolean; onChange: (id: string) => void;
}) {
  const [term, setTerm] = useState("");
  const needle = term.toLocaleLowerCase();
  const matches = items.filter(item => !needle || item.label.toLocaleLowerCase().includes(needle)).slice(0, 50);
  const held = items.find(item => String(item.id) === value);
  return <AsyncSearchPicker label={label} placeholder={placeholder} disabled={disabled} selected={held ? [held] : []}
    options={matches} emptyText={t`No match.`} onSearch={setTerm}
    onChange={next => onChange(next.length ? String(next[next.length - 1].id) : "")} />;
}
