import { ph, t } from "@lingui/core/macro";
import { useId } from "react";

import type { JoinGrouping } from "./joinPlansApi";

const INDENT = "\u2003";

/** Values in tree order (parents before children), each with its depth, so a tree dimension reads as an outline. */
function ordered(values: JoinGrouping["values"]) {
  const out: { id: number; name: string; depth: number }[] = [];
  const walk = (parent: number | null, depth: number) => {
    for (const value of values.filter(item => item.parent_id === parent)) {
      out.push({ id: value.id, name: value.name, depth });
      walk(value.id, depth + 1);
    }
  };
  walk(null, 0);
  return out;
}

/**
 * The grouping dimensions the space asks on the join form (decision 960): one select each. The choices are
 * sent as `grouping_values` ({dimension id: value id}); the server refuses a missing required answer.
 */
export function JoinGroupings({ dimensions, value, onChange, errors = {} }: {
  dimensions: JoinGrouping[]; value: Record<string, number>; onChange: (next: Record<string, number>) => void;
  /** One message per dimension id, from the form's own check or the server. */
  errors?: Record<string, string>;
}) {
  const prefix = useId();
  if (!dimensions.length) return null;
  return <div className="mt-3 grid gap-3">
    {dimensions.map(dimension => {
      const id = `${prefix}-${dimension.id}`, error = errors[String(dimension.id)];
      return <div key={dimension.id} className="grid gap-2">
        <label htmlFor={id} className="text-sm font-semibold text-ink">
          {dimension.required ? t`${ph({ dimensionName: dimension.name })} (required)` : dimension.name}</label>
        <select id={id} className="desk-input max-w-full" required={dimension.required} value={value[String(dimension.id)] ?? ""}
          aria-invalid={error ? true : undefined} aria-describedby={error ? `${id}-error` : undefined}
          onChange={event => {
            const next = { ...value };
            if (event.target.value) next[String(dimension.id)] = Number(event.target.value);
            else delete next[String(dimension.id)];
            onChange(next);
          }}>
          <option value="">{dimension.required ? t`Choose…` : t`Prefer not to say`}</option>
          {ordered(dimension.values).map(row => <option key={row.id} value={row.id}>{INDENT.repeat(row.depth)}{row.name}</option>)}
        </select>
        {error ? <p id={`${id}-error`} role="alert" className="text-sm text-danger">{error}</p> : null}
      </div>;
    })}
  </div>;
}
