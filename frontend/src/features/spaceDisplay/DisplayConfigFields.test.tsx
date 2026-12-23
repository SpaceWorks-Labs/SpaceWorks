import { expect, it } from "vitest";
import { blank, displayConfigProblems, toInput } from "./DisplayConfigFields";

it("P4-F4: a slide timing typed under the playlist layout does not block saving once the layout is Grid", () => {
  const draft = { ...blank, slides: { here_now: "3" }, rotation: "2" };
  expect(displayConfigProblems(draft).slides).toBeTruthy();
  expect(displayConfigProblems(draft).rotation).toBeTruthy();
  const grid = { ...draft, layout: "grid" as const };
  expect(displayConfigProblems(grid).slides).toBeUndefined();
  expect(displayConfigProblems(grid).rotation).toBeUndefined();
});

it("P4-F4: only the playlist layout sends slide timings, so a hidden invalid value never reaches the server", () => {
  const draft = { ...blank, slides: { here_now: "3" }, layout: "grid" as const };
  expect(toInput(draft)).not.toHaveProperty("slide_seconds");
  expect(toInput(draft)).not.toHaveProperty("rotation_seconds");
  expect(toInput({ ...draft, layout: "playlist", slides: { here_now: "20" } })).toMatchObject({ rotation_seconds: 15, slide_seconds: { here_now: 20 } });
});
