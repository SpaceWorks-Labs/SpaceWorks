import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api/errors";
import { InvitationRequestsSection } from "./InvitationRequestsSection";
import { ImportPreviewTable } from "./memberImport/ImportSteps";
import type { ImportPreview } from "./membershipLifecycleApi";

const list = vi.hoisted(() => vi.fn());
vi.mock("./membershipPlansApi", async (original) => ({ ...await original<object>(), listInvitationRequests: list }));

describe("staff limited to a unit (backend-B15-r2)", () => {
  it("shows no invitation request section instead of a standing error", async () => {
    list.mockRejectedValue(new StructuredApiError(403, { code: "unit_scope_forbids", detail: "refused" }));
    const { container } = render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <InvitationRequestsSection makerspaceId={4} roles={[]} />
    </QueryClientProvider>);
    await waitFor(() => expect(container).toBeEmptyDOMElement());
  });

  it("says why a row is skipped instead of showing its code", () => {
    const preview = { headers: [], mapping: {}, counts: { create: 0, update: 0, skip: 1 }, total_rows: 1,
      rows: [{ row: 2, action: "skip", reason: "open_request_exists", data: { email: "a@example.test" } }] };
    render(<ImportPreviewTable preview={preview as unknown as ImportPreview} recordOnly={[]} skip={[]}
      onRecordOnly={() => {}} onSkip={() => {}} />);
    expect(screen.getByText("An invitation or import for this person is already open")).toBeVisible();
    expect(screen.queryByText("open_request_exists")).toBeNull();
  });
});
