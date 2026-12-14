import { expect, it } from "vitest";
import { inventoryArchiveMessage } from "./inventoryRefusals";

it("names reserved and issued stock in the archive confirmation", () => {
  const message = inventoryArchiveMessage({ reserved_quantity: 2, issued_quantity: 1 });
  expect(message).toContain("2 units are reserved");
  expect(message).toContain("1 unit is out on loan");
  expect(message).toContain("Return or release this stock before archiving.");
});

it("describes catalogue visibility when nothing is held or issued", () => {
  expect(inventoryArchiveMessage({ reserved_quantity: 0, issued_quantity: 0 })).toContain("leaves the catalogue");
});
