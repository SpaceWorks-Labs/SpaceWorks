import { ph, plural, t } from "@lingui/core/macro";
import { formatCalendarDate } from "../../../lib/format";
import type { GroupingDimension, SmartCondition } from "./groupingsApi";

type Leaf = Extract<SmartCondition, { field: string }>;
type Names = { dimensions: GroupingDimension[]; question: (key: string) => string | undefined };
const list = (value: unknown) => (Array.isArray(value) ? value.map(String) : [String(value ?? "")]);
const days = (value: unknown) => Number(value) || 0;

function dateText(leaf: Leaf): string {
  const joined = leaf.field === "joined";
  switch (leaf.op) {
    case "within_last_days": return joined ? plural(ph({ count: days(leaf.value) }), { one: "Joined in the last # day", other: "Joined in the last # days" })
      : plural(ph({ count: days(leaf.value) }), { one: "Expired in the last # day", other: "Expired in the last # days" });
    case "within_next_days": return plural(ph({ count: days(leaf.value) }), { one: "Expires in the next # day", other: "Expires in the next # days" });
    case "before": return joined ? t`Joined before ${ph({ date: formatCalendarDate(String(leaf.value)) })}` : t`Expires before ${ph({ date: formatCalendarDate(String(leaf.value)) })}`;
    default: return joined ? t`Joined after ${ph({ date: formatCalendarDate(String(leaf.value)) })}` : t`Expires after ${ph({ date: formatCalendarDate(String(leaf.value)) })}`;
  }
}

function ageText(leaf: Leaf): string {
  const age = days(leaf.value);
  switch (leaf.op) {
    case "gte": return t`Age is ${age} or more`;
    case "gt": return t`Age is over ${age}`;
    case "lte": return t`Age is ${age} or less`;
    case "lt": return t`Age is under ${age}`;
    default: return t`Age is exactly ${age}`;
  }
}

function leafText(leaf: Leaf, names: Names): string {
  const count = Array.isArray(leaf.value) ? leaf.value.length : 1;
  switch (leaf.field) {
    case "status": return t`Status is ${ph({ statuses: list(leaf.value).map(value => value === "active" ? t`Active` : value === "revoked" ? t`Revoked` : value).join(", ") })}`;
    case "plan": return plural(ph({ count }), { one: "Is on # chosen plan", other: "Is on one of # chosen plans" });
    case "unit": return plural(ph({ count }), { one: "Is in # chosen unit", other: "Is in one of # chosen units" });
    case "joined": case "expires": return dateText(leaf);
    case "age": return ageText(leaf);
    case "answer": {
      const question = names.question(leaf.key ?? "");
      // Withdrawn, sensitive, still loading or unreadable: say so, never the stored key.
      if (!question) return leaf.op === "not_empty" ? t`A question you cannot see is answered`
        : leaf.op === "contains" ? t`The answer to a question you cannot see contains “${ph({ answer: list(leaf.value).join(", ") })}”`
          : t`The answer to a question you cannot see is “${ph({ answer: list(leaf.value).join(", ") })}”`;
      return leaf.op === "not_empty" ? t`“${question}” is answered`
        : leaf.op === "contains" ? t`The answer to “${question}” contains “${ph({ answer: list(leaf.value).join(", ") })}”`
          : t`The answer to “${question}” is “${ph({ answer: list(leaf.value).join(", ") })}”`;
    }
    case "grouping": {
      const dimension = names.dimensions.find(row => row.id === leaf.dimension);
      const name = dimension?.name ?? t`An archived grouping`;
      return leaf.op === "empty" ? t`${name} is not set` : t`${name} is ${ph({ values: list(leaf.value)
        .map(id => dimension?.values.find(value => String(value.id) === id)?.name ?? t`an archived value`).join(", ") })}`;
    }
    case "details": return leaf.op === "incomplete" ? t`Still owes member details` : t`Has given every member detail`;
    default: return t`A rule this page cannot describe (${ph({ field: leaf.field })})`;
  }
}

/** One readable line per rule of a saved smart group; `depth` indents the rules inside an all/any group. */
export function smartRuleLines(node: SmartCondition, names: Names, depth = 0): { text: string; depth: number }[] {
  if ("not" in node) {
    return "field" in node.not ? [{ depth, text: t`Not: ${ph({ rule: leafText(node.not, names) })}` }]
      : [{ depth, text: t`None of this:` }, ...smartRuleLines(node.not, names, depth + 1)];
  }
  if ("field" in node) return [{ depth, text: leafText(node, names) }];
  const any = "any" in node;
  const children = any ? node.any : node.all;
  if (!children.length) return [{ depth, text: any ? t`No member` : t`Every member` }];
  const inner = children.flatMap(child => smartRuleLines(child, names, children.length > 1 ? depth + 1 : depth));
  return children.length > 1 ? [{ depth, text: any ? t`Any of these:` : t`All of these:` }, ...inner] : inner;
}
