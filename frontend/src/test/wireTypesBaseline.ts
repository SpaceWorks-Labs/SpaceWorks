import { createHash } from "node:crypto";
import type ts from "typescript";

// What `wireTypes.guard.test.ts` keeps, and how a difference is told.

/** Per file: the hand-typed calls, the hand-written fields behind them (how many, and a hash of their names, so a renamed
 *  field is seen), and the calls that take the answer as `unknown` and must read it field by field. */
export type Baseline = { calls: Record<string, number>; fields: Record<string, string>; unknown: Record<string, number> };

/** `12 1f0c9a3b`: how many fields, and a hash of their sorted names. */
export function fieldNames(members: ReadonlySet<ts.Node>): string {
  const names = [...members].map(member => ((member as ts.PropertySignature).name ?? member).getText()).sort();
  return `${members.size} ${createHash("sha256").update(names.join("\n")).digest("hex").slice(0, 8)}`;
}

/** Every difference from the baseline, in words. Fewer is a difference too, so an improvement lowers the baseline and a
 *  request function that was renamed cannot count zero unseen. */
export function differences(found: Baseline, allowed: Baseline): string[] {
  const words = { calls: "hand-typed calls", unknown: "answers taken as `unknown`", fields: "hand-written fields of server answers" };
  return (["calls", "unknown", "fields"] as const).flatMap(kind => [...new Set([...Object.keys(found[kind]), ...Object.keys(allowed[kind])])].sort().flatMap(name => {
    const [now, before] = [found[kind][name] ?? 0, allowed[kind][name] ?? 0];
    if (now === before) return [];
    const [count, allowance] = [parseInt(String(now), 10), parseInt(String(before), 10)];
    if (count < allowance) return [`${name}: ${count} ${words[kind]}, the baseline still says ${allowance}. Lower it to ${now}, unless a request function was renamed.`];
    if (count === allowance) return [`${name}: a hand-written field was renamed. Use the type in src/generated/api.ts; if the server really sends the new name, the baseline becomes ${now}.`];
    const advice = kind === "unknown" ? "Use the type in src/generated/api.ts. Only a reader that checks every field it uses may be added." : "Use the type in src/generated/api.ts (Refine<> narrows it).";
    return [`${name}: ${count} ${words[kind]}, ${allowance} allowed. ${advice}`];
  }));
}
