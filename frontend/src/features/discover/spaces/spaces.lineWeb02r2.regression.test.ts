import { expect, it } from "vitest";

import type { Makerspace } from "../../../types/inventory";
import { filterSpaces } from "./spacesFilter";

const spaces = [
  { name: "Café Makers", public_code: "CAF1", slug: "cafe-makers", location: "Zürich" },
  { name: "Plain Lab", public_code: "PLN2", slug: "plain-lab", location: "Oslo" },
] as Makerspace[];

it("P2-F15 folds accents so cafe finds Café and zurich finds Zürich", () => {
  const all = { place: "", sort: "name" as const };
  expect(filterSpaces(spaces, { ...all, query: "cafe" }).map((space) => space.slug)).toEqual(["cafe-makers"]);
  expect(filterSpaces(spaces, { ...all, query: "ZURICH" }).map((space) => space.slug)).toEqual(["cafe-makers"]);
  expect(filterSpaces(spaces, { ...all, query: "Café" }).map((space) => space.slug)).toEqual(["cafe-makers"]);
});
