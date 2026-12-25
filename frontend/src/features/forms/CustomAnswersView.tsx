import { ph, plural, t } from "@lingui/core/macro";
import { formatMinorMoney } from "../../lib/money";
import { formatDateTime } from "../../lib/format";
import type { CustomAnswerSnapshot, CustomAnswerSnapshotV2, CustomAnswerValue } from "./customFormTypes";
import type { ReactNode } from "react";

const ANSWER_TONES = [
  "border-accent bg-accent-soft",
  "border-line bg-accent-soft",
  "border-success bg-success-soft",
  "border-warn bg-warn-soft",
] as const;

function answerTone(id: string) {
  const total = [...id].reduce((sum, character) => sum + character.codePointAt(0)!, 0);
  return ANSWER_TONES[total % ANSWER_TONES.length];
}

function displayValue(value: CustomAnswerValue) {
  if (typeof value === "boolean") return value ? t`Yes` : t`No`;
  if (Array.isArray(value)) return value.join(", ");
  return String(value);
}

/** A list names a private answer without its words (decision 2329). */
const isWithheld = (answer: object) => "withheld" in answer && answer.withheld === true;

export function CustomAnswersView({ snapshot, viewer, renderFiles }: {
  snapshot: CustomAnswerSnapshot | CustomAnswerSnapshotV2 | null | undefined;
  viewer?: "owner" | "finance" | "reviewer";
  renderFiles?: (answer: CustomAnswerSnapshotV2["answers"][number]) => ReactNode;
}) {
  if (!snapshot?.answers.length) {
    return <p className="text-sm text-muted">{t`No custom answers were submitted.`}</p>;
  }

  return (
    <dl className="grid gap-3">
      {snapshot.answers.filter(answer => isWithheld(answer) || !("sensitive" in answer && answer.sensitive) || viewer === "owner" || viewer === "finance" || (viewer === "reviewer" && answer.type === "file")).map((answer) => (
        <div key={answer.id} className={`rounded-lg border ${answerTone(answer.id)} p-3`}>
          <dt className="eyebrow">{answer.label}</dt>
          <dd className="mt-1 whitespace-pre-wrap break-words text-sm text-ink">{isWithheld(answer) ? t`An answer is stored. It is private.` : snapshot.version === 2 && answer.type === "file" && renderFiles ? renderFiles(answer as CustomAnswerSnapshotV2["answers"][number]) : snapshot.version === 2 ? displayV2(answer) : displayValue(answer.value as CustomAnswerValue)}</dd>
        </div>
      ))}
    </dl>
  );
}

function itineraryTime(value: unknown) {
  return typeof value === "string" && Number.isFinite(Date.parse(value)) ? formatDateTime(value) : value;
}

function displayV2(answer: { type: string; value?: unknown; display_labels?: string[] }) {
  const value = answer.value;
  if (["single_choice", "multi_choice", "dropdown", "grid_single", "grid_multi"].includes(answer.type)) {
    return answer.display_labels?.length ? answer.display_labels.join(answer.type.startsWith("grid_") ? "\n" : ", ")
      : value == null ? t`Not answered` : t`Answer unavailable`;
  }
  if (answer.type === "age_at_event" && value === undefined) return t`See the authorized age projection for the event date.`;
  if (answer.type === "asset_reference") return value ? t`File attached` : t`No file`;
  if (answer.type === "file") return Array.isArray(value) ? plural(ph({ count: value.length }), { one: "# file attached", other: "# files attached" }) : t`No files`;
  if (value !== null && typeof value === "object" && !Array.isArray(value)) {
    const object = value as Record<string, unknown>;
    if (answer.type === "money") return Number.isSafeInteger(object.amount_minor) && typeof object.currency === "string" ? formatMinorMoney(object.amount_minor as number, object.currency) : t`Answer unavailable`;
    // Times as the reader's local date and time, never raw ISO text (line-web-02-r2 F7, P6-F10).
    if (answer.type === "itinerary") return [object.mode, object.origin, object.destination, itineraryTime(object.depart_at), itineraryTime(object.arrive_at)]
      .filter(item => typeof item === "string").join(" · ");
    if (answer.type === "emergency_contact") return [object.name, object.relationship, object.phone].filter(item => typeof item === "string").join(" · ");
    return t`Answer unavailable`;
  }
  return value === undefined || value === null ? t`Not answered` : displayValue(value as CustomAnswerValue);
}
