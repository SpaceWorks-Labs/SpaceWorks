/** line-web-02-r3 F5: unnamed teammates get distinct, id-free names on every row and row action. */
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { PrizeSplitEditor } from "./prizes/PrizeSplitEditor";

vi.mock("./prizes/api", async original => ({ ...(await original<typeof import("./prizes/api")>()),
  useLeaderTeam: () => ({ isLoading: false, error: null, data: { members: [
    { id: 1, member_id: 17, joined_at: "", profile: null }, { id: 2, member_id: 18, joined_at: "", profile: null },
    { id: 3, member_id: 19, joined_at: "", profile: null }] } }) }));

it("names unnamed teammates by position, never by account id", () => {
  render(<PrizeSplitEditor makerspaceId={9} eventId={4} actorId={17} pending={false} currency="INR" onSubmit={() => {}} onCancel={() => {}} />);
  expect(screen.getByLabelText("You")).toBeVisible();
  expect(screen.getByLabelText("Teammate 2")).toBeVisible();
  expect(screen.getByLabelText("Teammate 3")).toBeVisible();
  expect(screen.queryByText(/Member \d/)).toBeNull();
});
