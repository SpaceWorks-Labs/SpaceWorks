import { useState } from "react";
import { useInRouterContext, useSearchParams } from "react-router-dom";

/**
 * DEEP-UX-3: a queue's tab and page kept in the URL, so "Refunds > Approved, page 2" is a link a
 * colleague (or the Requests hub) can open, and Back returns to the same tab. Outside a router
 * (isolated panels and their tests) the same state lives in memory. A component's router context
 * never changes between renders, so the hook order stays stable.
 */
export function useQueueParams<T extends Record<string, string>>(defaults: T): [T, (patch: Partial<T>) => void] {
  if (!useInRouterContext()) return useMemoryParams(defaults); // eslint-disable-line react-hooks/rules-of-hooks
  return useUrlParams(defaults); // eslint-disable-line react-hooks/rules-of-hooks
}

function useMemoryParams<T extends Record<string, string>>(defaults: T): [T, (patch: Partial<T>) => void] {
  const [values, setValues] = useState(defaults);
  return [values, patch => setValues(current => ({ ...current, ...patch }))];
}

function useUrlParams<T extends Record<string, string>>(defaults: T): [T, (patch: Partial<T>) => void] {
  const [params, setParams] = useSearchParams();
  const values = Object.fromEntries(Object.entries(defaults).map(([key, value]) => [key, params.get(key) ?? value])) as T;
  const update = (patch: Partial<T>) => setParams(current => {
    const next = new URLSearchParams(current);
    for (const [key, value] of Object.entries(patch)) {
      if (value === undefined || value === defaults[key]) next.delete(key); else next.set(key, value);
    }
    return next;
  }, { replace: true });
  return [values, update];
}
