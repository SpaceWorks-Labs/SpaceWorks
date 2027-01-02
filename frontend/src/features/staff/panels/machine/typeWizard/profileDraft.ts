import { t } from "@lingui/core/macro";
import { amountProblem, typedAmount } from "../../../../../lib/decimalAmount";
import { currencyExponent } from "../../../../../lib/money";
import { readTypedAmount } from "../../../../../lib/typedNumber";

import type { ConsumableDefinition, ConsumableInput } from "./consumablesApi";
import { poolUnitFor, productUnit, type ConsumableKind, type ConsumableUnit, type EstimateBy, type ProfileAttributes, type RecordBy } from "./profileUnits";

export type ProfileDraft = {
  key: string; name: string; kind: ConsumableKind; unit: ConsumableUnit; attributes: ProfileAttributes; required: boolean;
  estimate_by: EstimateBy; record_by: RecordBy[]; unit_price: string; consumable_pool: number | null; product: number | null; is_active: boolean;
};

export const blankDraft = (): ProfileDraft => ({ key: "", name: "", kind: "material", unit: "g", attributes: {}, required: false,
  estimate_by: "none", record_by: ["staff"], unit_price: "", consumable_pool: null, product: null, is_active: true });

export const draftFromRow = (row: ConsumableDefinition, currency?: string): ProfileDraft => ({ key: row.key, name: row.name, kind: row.kind, unit: row.unit,
  attributes: row.attributes ?? {}, required: row.required, estimate_by: row.estimate_by, record_by: row.record_by, unit_price: !row.unit_price || !currency ? row.unit_price ?? "" : typedAmount(row.unit_price, currencyExponent(currency)),
  consumable_pool: row.consumable_pool, product: row.product, is_active: row.is_active });

/** A lowercase key the server accepts: `[a-z][a-z0-9_]{0,49}`, never ending in `_id`. */
export function keyFromName(name: string) {
  const key = name.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^[^a-z]+/, "").replace(/_+$/, "").slice(0, 50);
  return key.endsWith("_id") ? `${key}_x`.slice(0, 50) : key;
}

/** The typed price in the space's currency; `stored` is the saved one. "1.000" is never taken as 1.00 (line-web-04b r6 F2). */
const priceOf = (draft: ProfileDraft, currency?: string, stored?: string | null) => readTypedAmount(draft.unit_price, currency || undefined, stored);

/** What still blocks saving a profile row, in words; empty when it can be sent. */
export function draftProblem(draft: ProfileDraft, isNew: boolean, currency?: string, stored?: string | null): string {
  const price = priceOf(draft, currency, stored);
  if (!draft.name.trim()) return t`Give the consumable a name.`;
  if (isNew && (!/^[a-z][a-z0-9_]{0,49}$/.test(draft.key) || draft.key.endsWith("_id"))) return t`The key starts with a letter and uses only lowercase letters, digits and underscores.`;
  if (!draft.record_by.length) return t`Choose who records the amount used.`;
  if (price.state === "unreadable") return amountProblem(currency || undefined);
  if (price.state === "number" && price.value < 0) return t`The price per unit must be zero or more.`;
  if (draft.consumable_pool !== null && draft.product !== null) return t`Link a stock pool or a product, not both.`;
  if (draft.product !== null && !productUnit(draft.unit)) return t`A product can only be linked when the unit is sheets, pieces or uses.`;
  return "";
}

/** The unit changed: a stock link that no longer matches the new unit is dropped. */
export function withUnit(draft: ProfileDraft, unit: ConsumableUnit, poolUnit?: (poolId: number) => string | undefined): ProfileDraft {
  const poolMismatch = draft.consumable_pool !== null && poolUnit?.(draft.consumable_pool) !== poolUnitFor(unit);
  return { ...draft, unit, consumable_pool: poolMismatch ? null : draft.consumable_pool, product: productUnit(unit) ? draft.product : null };
}

const exactPrice = (price: ReturnType<typeof priceOf>) => price.state === "number" ? price.exact : null;

export const draftBody = (draft: ProfileDraft, position: number, currency?: string, stored?: string | null): ConsumableInput => ({ key: draft.key, name: draft.name.trim(), kind: draft.kind,
  unit: draft.unit, attributes: draft.attributes, required: draft.required, estimate_by: draft.estimate_by, record_by: draft.record_by,
  unit_price: exactPrice(priceOf(draft, currency, stored)), consumable_pool: draft.consumable_pool, product: draft.product, position, is_active: draft.is_active });
