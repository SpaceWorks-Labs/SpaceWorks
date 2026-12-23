import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { BulkCertificates } from "./BulkCertificates";

vi.mock("./CertificatePublicationControls", () => ({ CertificatePublicationControls: () => null }));
vi.mock("./IssuedCertificatesList", () => ({ IssuedCertificatesList: () => null }));
vi.mock("./issueApi", () => {
  const idle = () => ({ error: null, isPending: false, mutate: vi.fn() });
  return { useIssuePlan: idle, useSample: idle, useIssue: idle, useBatch: () => ({ error: null, data: {
    id: 1, state: "completed", total: 2, completed: 1,
    failures: [{ id: 9, error_code: "layout_does_not_fit", reason: "Their details do not fit.", name: "Ada Longname", subject_id: 4 }],
  } }) };
});

it("names the person whose certificate failed and says why", () => {
  render(<BulkCertificates eventId={7} />);
  const list = screen.getByRole("list", { name: "Certificates that were not issued", hidden: true });
  expect(list).toHaveTextContent("Ada Longname: Their details do not fit.");
});
