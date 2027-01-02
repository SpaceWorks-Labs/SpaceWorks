import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { StaffProjectFiles } from "./StaffProjectFiles";

it("counts a project's files instead of showing database numbers (screens-03 F4)", () => {
  render(<StaffProjectFiles scope={{ makerspaceId: 1, eventId: 2, actorId: 3, context: "person" }} assetIds={[9041, 9077]} purpose="judge" />);
  expect(screen.getByRole("button", { name: "Open original file 1" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Download original file 2" })).toBeInTheDocument();
  expect(document.body.textContent).not.toMatch(/90\d\d/);
});
