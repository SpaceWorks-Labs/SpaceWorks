import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { activatePseudoLocale, pseudo } from "../../../../test/pseudoLocale";
import { StaffListContext } from "../../StaffListContext";
import { initialJobValues, jobFormBlocker } from "./jobActionBody";
import { JobActionDialog } from "./JobActionDialog";
import { JobActionFields } from "./JobActionFields";
import { JobBoardCard } from "./JobBoardCard";
import { actionErrorHelp, atRiskLabels, changeCodes, failCodes } from "./jobLabels";
import type { StaffJob } from "./machineJobsApi";
import { jobErrorMessage } from "../../../machine-jobs/api";
import { StructuredApiError } from "../../../../lib/api/errors";
import { KIND_LABELS } from "../../../incidents/api";
import { STATUS_LABELS } from "./workOrders/workOrdersApi";
import { jobStatusLabel } from "./ServiceConsoleSections";
import { machineStatusLabel } from "./machineStatusLabel";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async () => ({ ...(await vi.importActual<object>("../../../../lib/api")), staffRequest }));

let restore: (() => void) | null = null;
beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({}); });
afterEach(() => { restore?.(); restore = null; });

const job = (extra: Partial<StaffJob> = {}) => ({ id: 3, title: "Bracket", status: "requested", requester_name: "Ada", ...extra }) as StaffJob;
const handlers = { onDialog: vi.fn(), onDirect: vi.fn(), onUncollected: vi.fn(), onFiles: vi.fn() };
const withClient = (ui: ReactNode) => <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <StaffListContext.Provider value={{ ownerName: "x", canShare: false, actions: ["manage_machines"], makerspace: { id: 2 } }}>{ui}</StaffListContext.Provider>
</QueryClientProvider>;

describe("machine job labels follow the active locale (UX-B P2, module-scope t)", () => {
  it("reads incident, work-order and queue labels after the locale changes", () => {
    const presence = "Check in at the space first, then send your request.";
    restore = activatePseudoLocale(["Near miss", "On hold", "Ready", presence]);
    expect(KIND_LABELS.near_miss).toBe(pseudo("Near miss"));
    expect(STATUS_LABELS.on_hold).toBe(pseudo("On hold"));
    expect(jobStatusLabel("completed")).toBe(pseudo("Ready"));
    const error = new StructuredApiError(403, { code: "presence_required", detail: "Check in first." });
    expect(error).toMatchObject({ status: 403, code: "presence_required" });
    expect(jobErrorMessage(error)).toBe(pseudo(presence));
  });

  it("reads reason codes, at-risk wording, refusal help and status words on each call", () => {
    restore = activatePseudoLocale(["Problem with the file", "Bed adhesion", "Past its needed-by date",
      "This machine is locked out until its overdue maintenance is done.", "Quote sent", "Choose a machine."]);
    expect(changeCodes()[0]).toEqual(["file_problem", pseudo("Problem with the file")]);
    expect(failCodes()[0]).toEqual(["adhesion", pseudo("Bed adhesion")]);
    expect(atRiskLabels().needed_by_passed).toBe(pseudo("Past its needed-by date"));
    expect(actionErrorHelp().machine_locked_out).toBe(pseudo("This machine is locked out until its overdue maintenance is done."));
    expect(machineStatusLabel("quoted")).toBe(pseudo("Quote sent"));
    expect(jobFormBlocker("start", initialJobValues(job()))).toBe(pseudo("Choose a machine."));
    restore(); restore = null;
    expect(changeCodes()[0][1]).toBe("Problem with the file");
    expect(machineStatusLabel("quoted")).toBe("Quote sent");
  });

  it("labels the change-request and failure forms with translated text", () => {
    const fields = (action: "request-changes" | "fail") => <JobActionFields printer={false} action={action} values={initialJobValues(job())} set={vi.fn()}
      machines={[]} pools={[]} unitLabel="g" hasPool={false} showOverride={false} />;
    const { unmount } = render(fields("request-changes"));
    expect(screen.getByRole("combobox", { name: "Reason" })).toHaveTextContent("Problem with the file");
    expect(screen.getByRole("textbox", { name: "Message to the member" })).toBeInTheDocument();
    unmount();
    restore = activatePseudoLocale(["What went wrong", "Machine fault", "The space or machine", "Percent complete"]);
    render(fields("fail"));
    expect(screen.getByRole("combobox", { name: pseudo("What went wrong") })).toHaveTextContent(pseudo("Machine fault"));
    expect(screen.getByRole("radio", { name: pseudo("The space or machine") })).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: pseudo("Percent complete") })).toBeInTheDocument();
  });

  it("titles the dialog, its confirm button and its blocker in the active locale", () => {
    restore = activatePseudoLocale(["Ask for changes", "Send to member", "Choose a reason and write a message."]);
    render(withClient(<JobActionDialog job={job()} action="request-changes" makerspaceId={2} typeId={1} machines={[]}
      pools={() => []} unitLabel="g" hasPool={false} printer={false} onClose={vi.fn()} />));
    expect(screen.getByRole("dialog", { name: `${pseudo("Ask for changes")}: Bracket` })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: pseudo("Send to member") })).toBeDisabled();
    expect(screen.getByText(pseudo("Choose a reason and write a message."))).toBeInTheDocument();
  });
});

describe("job card money and dates go through the shared formatters (UX-B P2)", () => {
  it("shows the quote as money and the needed-by day as that calendar day", () => {
    render(withClient(<ul><JobBoardCard makerspaceId={7} job={job({ status: "quoted", needed_by: "2026-12-01",
      quote_snapshot: { total: "1200.5", currency: "usd" } })} {...handlers} /></ul>));
    // formatMoney: "$1,200.50", not the old "1200.5 USD"; formatCalendarDate: 1 December, never 30 November west of UTC.
    expect(screen.getByText("Quote $1,200.50")).toBeInTheDocument();
    expect(screen.getByText(/Needed by Dec 1, 2026/)).toBeInTheDocument();
  });
});
