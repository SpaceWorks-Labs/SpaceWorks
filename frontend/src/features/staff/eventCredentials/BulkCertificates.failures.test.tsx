import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { BulkCertificates } from "./BulkCertificates";
import { LiveAnnouncer } from "../../../components/ui/EmptyState";
import { announcerRegion } from "../../../test/announcer";

vi.mock("./CertificatePublicationControls", () => ({ CertificatePublicationControls: () => null }));
vi.mock("./IssuedCertificatesList", () => ({ IssuedCertificatesList: () => null }));
const { asked, issued } = vi.hoisted(() => ({ asked: vi.fn(), issued: { notice: "" } }));
vi.mock("./issueApi", () => {
  const idle = () => ({ error: null, isPending: false, mutate: vi.fn() });
  const plan = { event_version: 1, recipients: [{ subject_kind: "registration", subject_id: 4, kind: "attendance", award_id: null, name: "Ada", kind_title: "Attendance" }], skipped: [], counts: {} };
  const answers = (value: unknown) => () => ({ error: null, isPending: false, mutate: (_input: unknown, options: { onSuccess: (value: unknown) => void }) => options.onSuccess(value) });
  return { FAILURES_PAGE_SIZE: 100, useIssuePlan: answers(plan), useSample: idle, useIssue: () => ({ ...answers({ id: 12 })(), data: issued.notice ? { id: 12, notice: issued.notice } : undefined }),
    useBatch: (event: number, batch: number | null, page = 1) => { asked(event, batch, page); return { error: null, data: {
      id: batch ?? 1, state: "completed", total: 300, completed: 150, failed: 150,
      failures: [{ id: 9, error_code: "layout_does_not_fit", reason: "Their details do not fit.",
        name: page === 1 ? "Ada Longname" : "Zed Last", subject_id: 4 }],
    } }; } };
});

function Address() { return <output data-testid="address">{useLocation().search}</output>; }
const show = (search = "") => render(<MemoryRouter initialEntries={[`/admin/events${search}`]}><BulkCertificates eventId={7} /><Address /></MemoryRouter>);
beforeEach(() => { asked.mockClear(); issued.notice = ""; });

it("names the person whose certificate failed and says why", () => {
  show();
  const list = screen.getByRole("list", { name: "Certificates that were not issued", hidden: true });
  expect(list).toHaveTextContent("Ada Longname: Their details do not fit.");
});

it("counts every failure and pages to the ones past the first hundred", () => {
  show();
  expect(screen.getByText(/150 need review/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /next/i, hidden: true }));
  expect(screen.getByRole("list", { name: "Certificates that were not issued", hidden: true })).toHaveTextContent("Zed Last");
});

it("opens the batch a notice links to, without a click (P1 F13)", () => {
  show("?event=7&eventTab=certificates&certificateBatch=9");
  expect(asked).toHaveBeenLastCalledWith(7, 9, 1);
  expect(screen.getByRole("list", { name: "Certificates that were not issued" })).toHaveTextContent("Ada Longname");
  fireEvent.click(screen.getByRole("button", { name: /next/i }));
  expect(asked).toHaveBeenLastCalledWith(7, 9, 2);
});

it("keeps a started batch in the address, so a reload shows its result again (P1 F13)", () => {
  show("?event=7&eventTab=certificates");
  expect(asked).toHaveBeenLastCalledWith(7, null, 1);
  fireEvent.click(screen.getByRole("button", { name: "Preview recipients", hidden: true }));
  fireEvent.click(screen.getByRole("checkbox", { name: "Issue 1 certificate as listed.", hidden: true }));
  fireEvent.click(screen.getByRole("button", { name: "Issue certificates", hidden: true }));
  expect(screen.getByTestId("address")).toHaveTextContent("?event=7&eventTab=certificates&certificateBatch=12");
  expect(asked).toHaveBeenLastCalledWith(7, 12, 1);
});

it("has the note on an issue request read once, by the region that was already there", async () => {
  issued.notice = "These were issued already.";
  const { container } = render(<LiveAnnouncer><MemoryRouter><BulkCertificates eventId={7} /></MemoryRouter></LiveAnnouncer>);
  const region = announcerRegion(container);
  await waitFor(() => expect(region).toHaveTextContent(issued.notice));
  expect(region.textContent?.split(issued.notice)).toHaveLength(2);
  expect(screen.getByText(issued.notice, { selector: "p.text-ink" })).toHaveAttribute("aria-live", "off");
});
