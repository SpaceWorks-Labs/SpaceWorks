import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api";
import { ImportReviewQueue } from "./ImportReviewQueue";

// backend-B15-r3 F5 and L1: the second page, and what an approval says.
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...(await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api")), staffRequest }));

const row = (id: number) => ({ id, unit_id: 2, review_status: "pending", row_status: "record_only", name: `Person ${id}`,
  email: `p${id}@example.test`, created_at: "2026-11-01T10:00:00Z" });
const tree = { levels: [], templates: [], limit: null, used: 0, scoped: false, units: [] };

describe("import review paging", () => {
  it("lands on page 1 after deciding the last row of page 2, and says when no invitation went out", async () => {
    let decided = false;
    staffRequest.mockImplementation((path: string) => {
      if (path.endsWith("/approve")) { decided = true; return Promise.resolve({ id: 25, review_status: "approved", invited: false }); }
      if (path.endsWith("/member-import-reviews?page=2")) {
        return decided ? Promise.reject(new StructuredApiError(404, { detail: "Invalid page." }))
          : Promise.resolve({ count: 25, results: [row(25)] });
      }
      if (path.endsWith("/member-import-reviews")) {
        return Promise.resolve({ count: decided ? 24 : 25, results: Array.from({ length: 24 }, (_, index) => row(index + 1)) });
      }
      return Promise.resolve(tree);
    });
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ImportReviewQueue makerspaceId={4} />
    </QueryClientProvider>);
    expect(await screen.findByText("Person 1")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /next/i }));
    expect(await screen.findByText("Person 25")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(await screen.findByText("Person 24")).toBeInTheDocument();
    expect(screen.queryByText("Person 25")).toBeNull();
    expect(screen.getByText(/No invitation was sent/)).toBeInTheDocument();
  });
});
