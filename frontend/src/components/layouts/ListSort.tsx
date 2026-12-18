import { t } from "@lingui/core/macro";
import type { ChangeEventHandler } from "react";

export function ListSort({ value, onChange, options, label = t`Sort` }: {
  value: string; onChange: ChangeEventHandler<HTMLSelectElement>;
  options: readonly (readonly [string, string])[]; label?: string;
}) {
  return <label className="flex min-w-0 flex-wrap items-center gap-2">
    <span className="text-sm text-muted">{label}</span>
    <select className="desk-input h-11 min-w-0 flex-1" value={value} onChange={onChange}>
      {options.map(([key, text]) => <option value={key} key={key}>{text}</option>)}
    </select>
  </label>;
}
