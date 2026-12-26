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

it("reads refresh and rotation whole: empty or exponent text is a problem and is never sent as a number (line-web-04b-r5)", () => {
  const playlist = { ...blank, layout: "playlist" as const };
  expect(displayConfigProblems({ ...playlist, refresh: "1e2" }).refresh).toBe("Enter a whole number from 10 to 600.");
  expect(displayConfigProblems({ ...playlist, rotation: "\u0000" }).rotation).toBe("Enter a whole number from 5 to 120.");
  expect(displayConfigProblems({ ...playlist, refresh: " 45 ", rotation: "20" })).toEqual({ refresh: undefined, rotation: undefined, slides: undefined });
  expect(toInput({ ...playlist, refresh: "", rotation: "1e1" })).toMatchObject({ refresh_seconds: Number.NaN, rotation_seconds: Number.NaN });
  expect(toInput({ ...playlist, refresh: " 45 ", rotation: "20" })).toMatchObject({ refresh_seconds: 45, rotation_seconds: 20 });
});
