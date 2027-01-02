import { t } from "@lingui/core/macro";
import { useState } from "react";
import { ErrorBlock } from "../../../components/ui/ErrorBlock";
import { SearchField } from "../../../components/ui/SearchField";
import { type DestinationScope } from "../notificationDestinationTypes";
import { type ScopeOptions } from "./scopeOptions";

/** Past this many choices a list gets a search box. */
const SEARCH_FROM = 12;

export function ScopePicker({
  onChange,
  options,
  scopeRequired = false,
  scope,
}: {
  onChange: (scope: DestinationScope) => void;
  options: ScopeOptions;
  scopeRequired?: boolean;
  scope: DestinationScope;
}) {
  const [search, setSearch] = useState("");
  if (options.error) return <div className="grid gap-1">
    <ErrorBlock error={options.error} resource={t`the machines and categories you can limit to`} onRetry={options.retry} />
    <p className="text-sm text-muted">{t`You can save once they load, so nothing is sent to more people than you meant.`}</p>
  </div>;
  const groups = [
    { key: "machine_type_ids" as const, label: t`Machine types`, items: options.machineTypes },
    { key: "machine_ids" as const, label: t`Machines`, items: options.machines },
    { key: "category_ids" as const, label: t`Categories`, items: options.categories },
  ].filter((group) => group.items.length > 0);

  if (groups.length === 0) return null;
  const searchable = groups.some((group) => group.items.length > SEARCH_FROM);
  const wanted = searchable ? search.trim().toLowerCase() : "";

  return (
    <fieldset className="grid gap-2">
      <legend className="text-sm text-muted">
        {scopeRequired
          ? t`Required: choose at least one machine or machine type`
          : t`Limit to (leave everything unticked to receive all alerts)`}
      </legend>
      {searchable ? <SearchField aria-label={t`Search machines, types and categories`} placeholder={t`Search by name`}
        value={search} onChange={(event) => setSearch(event.target.value)} /> : null}
      <div className="@container"><div className="grid gap-3 @lg:grid-cols-3">
        {groups.map((group) => (
          <div key={group.key}>
            <p className="eyebrow">{group.label}</p>
            <div className="mt-1 grid max-h-40 gap-1 overflow-y-auto">
              {group.items.filter((item) => !wanted || scope[group.key].includes(item.id) || item.name.toLowerCase().includes(wanted)).map((item) => (
                <label className="flex min-h-11 items-center gap-2 text-sm" key={item.id}>
                  <input
                    checked={scope[group.key].includes(item.id)}
                    onChange={(event) =>
                      onChange({
                        ...scope,
                        [group.key]: event.target.checked
                          ? [...scope[group.key], item.id]
                          : scope[group.key].filter((id) => id !== item.id),
                      })
                    }
                    type="checkbox"
                  />
                  <span>{item.name}</span>
                </label>
              ))}
            </div>
          </div>
        ))}
      </div></div>
    </fieldset>
  );
}
