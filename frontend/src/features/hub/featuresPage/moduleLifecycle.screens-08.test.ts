import { expect, it } from "vitest";
import { moduleKeys } from "../../../lib/moduleLabels";
import { moduleMoney, moduleWithout } from "./moduleLifecycle";

it("names settings as the console does, never by their internal key (screens-08 F26)", () => {
  for (const key of moduleKeys()) expect(`${moduleMoney(key)} ${moduleWithout()[key]}`).not.toMatch(/\b(charges|payments|billing)\.[a-z_]+/);
});
