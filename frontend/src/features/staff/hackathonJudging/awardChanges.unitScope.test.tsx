import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import { AwardChanges, type CurrentAward } from "./awardChanges";

const award: CurrentAward = { prize_id: 1, snapshot_id: 418, rank: 1, public_requested: true, tie_reason: "",
  prize_name: "Best design", title: "Solar Kettle", paid: null };

it("says when a removed team's payment can't be seen, instead of implying it was not paid (unit-scope-wider-1 F5)", () => {
  render(<AwardChanges before={[award]} after={[]} names={new Map()} prizeName={() => "Best design"} />);
  expect(screen.getByRole("note")).toHaveTextContent("outside your unit");
  expect(screen.queryByText("Some of these teams were already paid.")).toBeNull();
});
