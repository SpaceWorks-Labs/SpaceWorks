import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { EventCrossLinks } from "./EventCrossLinks";

vi.mock("../crossLinks/staffHref", () => ({ useCrossLink: () => () => undefined }));
vi.mock("../crossLinks/subjectIncidents", () => ({ useSubjectIncidents: () => ({ hidden: true }) }));
vi.mock("./eventLinksApi", () => ({
  useEventGuestPasses: () => ({ hidden: true }),
  useEventLoans: () => ({ hidden: false, query: { isFetched: true }, count: 3, rows: [
    { request_id: 1, status: "rejected", items: [{ product_name: "Drill", requested: 3, issued: 0, returned: 0 }] },
    { request_id: 2, status: "returned", items: [{ product_name: "Wrench", requested: 2, issued: 2, returned: 2 }] },
    { request_id: 3, status: "partially_returned", items: [{ product_name: "Clamp", requested: 5, issued: 4, returned: 2, outstanding: 1 }] },
  ] }),
}));

it("shows outstanding items for active loans and no lent count for rejected or returned requests", () => {
  render(<EventCrossLinks makerspaceId={2} eventId={9} />);
  expect(screen.getByRole("region", { name: "Loans for this event" })).toBeVisible();
  expect(screen.getByText("Drill")).toBeVisible();
  expect(screen.getByText("Wrench")).toBeVisible();
  expect(screen.getByText("Clamp ×1")).toBeVisible();
  expect(screen.queryByText(/Drill ×3|Wrench ×2/)).toBeNull();
});
