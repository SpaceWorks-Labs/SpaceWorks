import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { BulkCertificates } from "./BulkCertificates";

vi.mock("./CertificatePublicationControls", () => ({ CertificatePublicationControls: () => null }));
vi.mock("./IssuedCertificatesList", () => ({ IssuedCertificatesList: () => null }));
vi.mock("./issueApi", () => {
  const idle = () => ({ error: null, isPending: false, mutate: vi.fn() });
  return { FAILURES_PAGE_SIZE: 100, useIssuePlan: idle, useSample: idle, useIssue: idle,
    useBatch: (_event: number, _batch: number | null, page = 1) => ({ error: null, data: {
      id: 1, state: "completed", total: 300, completed: 150, failed: 150,
      failures: [{ id: 9, error_code: "layout_does_not_fit", reason: "Their details do not fit.",
        name: page === 1 ? "Ada Longname" : "Zed Last", subject_id: 4 }],
    } }) };
});

it("names the person whose certificate failed and says why", () => {
  render(<BulkCertificates eventId={7} />);
  const list = screen.getByRole("list", { name: "Certificates that were not issued", hidden: true });
  expect(list).toHaveTextContent("Ada Longname: Their details do not fit.");
});

it("counts every failure and pages to the ones past the first hundred", () => {
  render(<BulkCertificates eventId={7} />);
  expect(screen.getByText(/150 need review/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /next/i, hidden: true }));
  expect(screen.getByRole("list", { name: "Certificates that were not issued", hidden: true })).toHaveTextContent("Zed Last");
});
