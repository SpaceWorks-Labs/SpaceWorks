import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState, type ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { NumberInput, OptionalNumberInput } from "../../components/ui/NumberInput";
import { AbandonedUploadCleanupSection } from "./AbandonedUploadCleanupSection";
import { PageSizeFields } from "./eventCredentials/designer/PageAndSample";
import { EventReturnWindowField } from "./eventEquipment/EventReturnWindowField";
import { CheckInListRow } from "./eventParticipation/CheckInListRow";
import type { CheckInList } from "./eventParticipation/api";
import { RequiredSubmissionField } from "./eventReimbursements/RequiredSubmissionField";
import type { PolicySettings } from "./eventReimbursements/types";
import { EventRegisterMember } from "./EventRegisterMember";
import { OrganizationHoursBankEditor } from "./OrganizationHoursBankEditor";
import { RoleLifecycleActions } from "./mentorDesk/RoleLifecycleActions";

/** line-web-04b r6: event and settings boxes. Unreadable or emptied text is never read as "none", as 1 or as another number. */
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest }));
beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({}); });

const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
/** What a browser reports for text it cannot read, such as "1e": an empty value and `badInput`. */
function typeUnreadable(box: HTMLElement) {
  fireEvent.change(box, { target: { value: "7" } });
  Object.defineProperty(box, "validity", { configurable: true, value: { badInput: true } });
  fireEvent.change(box, { target: { value: "" } });
}
const writes = () => staffRequest.mock.calls.filter(call => call[1]?.method && call[1].method !== "GET");

describe("number boxes in a form (r6)", () => {
  it.each(["required", "optional"])("the browser refuses to submit a %s box with text that is not one number", kind => {
    const submitted = vi.fn();
    function Form() {
      const [value, setValue] = useState<number | null>(5);
      return <form onSubmit={event => { event.preventDefault(); submitted(); }}>
        {kind === "required" ? <NumberInput aria-label="Box" value={value ?? Number.NaN} onChange={setValue} />
          : <OptionalNumberInput aria-label="Box" value={value} onChange={setValue} />}<button>Save</button></form>;
    }
    render(<Form />);
    fireEvent.change(screen.getByLabelText("Box"), { target: { value: "1e3" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(submitted).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Box"), { target: { value: "12" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(submitted).toHaveBeenCalledTimes(1);
  });

  it("keeps every decimal of a pasted coordinate", () => {
    const change = vi.fn();
    render(<OptionalNumberInput aria-label="Latitude" decimals={15} step="any" value={null} onChange={change} />);
    fireEvent.change(screen.getByLabelText("Latitude"), { target: { value: "12.97159871234" } });
    expect(change).toHaveBeenLastCalledWith(12.97159871234);
  });
});

describe("event boxes (r6)", () => {
  it("an unreadable return window is refused, not saved as 'at the event end'", () => {
    wrap(<EventReturnWindowField makerspaceId={3} eventId={9} hours={24} />);
    typeUnreadable(screen.getByLabelText(/Items due N hours/));
    expect(screen.getByRole("button", { name: "Save return window" })).toBeDisabled();
    expect(screen.getByText(/Enter a whole number of hours/)).toBeVisible();
  });

  it("a registration number with a point is refused, never read as another guest", async () => {
    const list = { id: 4, name: "Lunch", collected: 0, eligible: 9, per_person: 1, archived: false } as unknown as CheckInList;
    wrap(<ul><CheckInListRow eventId={3} list={list} canManage={false} first last moving={false} onMove={vi.fn()} /></ul>);
    fireEvent.click(screen.getByRole("button", { name: "Collect" }));
    const box = screen.getByLabelText(/Registration number/);
    fireEvent.change(box, { target: { value: "12.5" } });
    expect(screen.getByRole("button", { name: "Record collection" })).toBeDisabled();
    expect(screen.getByText("Enter a whole number.")).toBeVisible();
    fireEvent.change(box, { target: { value: "12" } });
    fireEvent.click(screen.getByRole("button", { name: "Record collection" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(JSON.parse(writes()[0][1].body)).toMatchObject({ registration_id: 12 });
  });

  it("an emptied stage position stays empty instead of becoming stage 1", () => {
    const change = vi.fn();
    render(<RequiredSubmissionField value={{ required_submission: "stage", required_submission_stage: 3 } as PolicySettings} onChange={change} />);
    fireEvent.change(screen.getByLabelText(/Stage position/), { target: { value: "" } });
    expect(change.mock.lastCall![0].required_submission_stage).toBeNaN();
  });

  it("an account number that is not a whole number cannot be registered", () => {
    wrap(<EventRegisterMember makerspaceId={7} eventId={3} audience="accounts" customForm={[]} disabled={false} />);
    fireEvent.change(screen.getByLabelText(/Account ID/), { target: { value: "1.5" } });
    expect(screen.getByRole("button", { name: "Register" })).toBeDisabled();
    expect(screen.getByText("Enter a whole number.")).toBeVisible();
  });

  it("a page side that cannot be read is refused and the stored size stays", () => {
    const change = vi.fn();
    render(<PageSizeFields document={{ page_width_mm: 297, page_height_mm: 210 } as never} onChange={change} />);
    const box = screen.getByLabelText("Width (mm)");
    fireEvent.change(box, { target: { value: "3e2" } });
    expect(screen.getByText("Use 100 to 420 mm.")).toBeVisible();
    fireEvent.blur(box);
    expect(change).not.toHaveBeenCalled();
    expect(box).toHaveValue(297);
  });
});

describe("programme and settings boxes (r6)", () => {
  it("a requirement number that is not whole is refused with a message", () => {
    wrap(<RoleLifecycleActions scope={{ makerspaceId: 1, eventId: 3 } as never} row={{ id: 8, state: "approved", version: 1 } as never} />);
    for (const name of [/^Requirement ID/, /^Completed requirement ID/]) {
      const box = screen.queryByLabelText(name);
      if (!box) continue;
      fireEvent.change(box, { target: { value: "2.5" } });
      expect(box).toHaveAccessibleDescription(/Enter a whole number/);
    }
    expect(screen.getAllByText("Enter a whole number.").length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: "Record completion" })).toBeDisabled();
  });

  it("the upload age is never sent as 0 or with a fraction", () => {
    const change = vi.fn();
    const policy = { abandoned_upload_effective_days: 7, abandoned_upload_override_days: 7, abandoned_upload_platform_default_days: 7, abandoned_upload_cleanup_enabled: true };
    wrap(<AbandonedUploadCleanupSection policy={policy as never} preview={undefined} pending={false} onChange={change} />);
    const box = screen.getByLabelText(/Abandoned upload age/);
    for (const text of ["", "0", "2.5"]) {
      fireEvent.change(box, { target: { value: text } });
      fireEvent.submit(box.closest("form")!);
    }
    expect(change).not.toHaveBeenCalled();
    fireEvent.change(box, { target: { value: "14" } });
    fireEvent.submit(box.closest("form")!);
    expect(change).toHaveBeenCalledWith({ abandoned_upload_retention_days: 14 });
  });
});

describe("organization hours bank (r6)", () => {
  it("unreadable hours are refused with a message; a stored part of an hour stays valid", async () => {
    staffRequest.mockImplementation(async (path: string) => path.includes("ledger") ? { count: 0, next: null, previous: null, results: [] }
      : { configured: true, allowance_minutes: 100, period: "none", remaining_minutes: 100, pool_minutes: 100, period_ends_at: null });
    wrap(<OrganizationHoursBankEditor makerspaceId={7} organizationId={2} />);
    const box = await screen.findByLabelText(/Allowance \(hours per period\)/);
    expect(box).toHaveAccessibleDescription("");
    typeUnreadable(box);
    expect(screen.getByRole("button", { name: "Save allowance" })).toBeDisabled();
    expect(box).toHaveAccessibleDescription(/Enter a number from 0 to/);
    const delta = screen.getByLabelText(/Grant or adjust/);
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Bonus" } });
    fireEvent.change(delta, { target: { value: "1e2" } });
    expect(screen.getByRole("button", { name: "Add to ledger" })).toBeDisabled();
    fireEvent.change(delta, { target: { value: "-1.5" } });
    fireEvent.click(screen.getByRole("button", { name: "Add to ledger" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(JSON.parse(writes()[0][1].body)).toMatchObject({ entry: "adjust", minutes: -90 });
  });
});
