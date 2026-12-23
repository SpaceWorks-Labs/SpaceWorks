import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import { formatDate, formatDateTime } from "../../lib/format";
import { FreeQuotaPanel } from "./FreeQuotaPanel";
import { QuotaCard } from "./QuotaCard";
import type { FreeUsage, UsageSample } from "./types";

const sample = (over: Partial<UsageSample> = {}): UsageSample => ({ used: 10, cap: 100, uncertain: 0, unit: "recipients", state: "ok", source: "application",
  cap_source: "operator_configuration", cap_verified_on: null, scope: "deployment", sampled_at: "2026-10-18T14:35:00Z", reason_code: "", ...over });
const usage = (tick: Partial<FreeUsage["tick"]> = {}): FreeUsage => ({ profile: "free", visibility: "deployment", database: sample({ unit: "bytes" }),
  objects: sample({ unit: "bytes" }), email: sample(), email_pending: 3, email_uncertain: 1, notices: [],
  tick: { last_completed_at: "2026-11-01T10:00:00Z", last_contact_at: "2026-11-01T10:01:00Z", age_seconds: 120, interval_seconds: 600, state: "ok", failed_tasks: 0, ...tick } });

it("P2-F5 formats the cap verification date as a date and keeps the sample time", () => {
  const verified = "2026-10-18T14:35:00Z";
  render(<QuotaCard label="Email" sample={sample({ cap_verified_on: verified })} />);
  const line = screen.getByText(/Cap checked:/).textContent ?? "";
  expect(line).toContain(`Cap checked: ${formatDate(verified)}. Sampled: ${formatDateTime("2026-10-18T14:35:00Z")}.`);
  expect(formatDateTime(verified)).not.toBe(formatDate(verified));
});

it.each([["late", "Overdue"], ["failed", "Task failure"]] as const)("P2-F6 a server %s tick state shows %s and the operator hint despite a recent age", (state, label) => {
  render(<FreeQuotaPanel usage={usage({ state, age_seconds: 30 })} />);
  expect(screen.getByText(label)).toBeInTheDocument();
  expect(screen.queryByText("Recent completion")).toBeNull();
  expect(screen.getByText(/Ask the operator to check the trigger/)).toBeInTheDocument();
});
