import { expect, it } from "vitest";

import { knownReason } from "../../features/inventory/publicErrorState";
import { StructuredApiError } from "./errors";

// aud-security r3 R2: a one-space backup and a move refuse with the same code; only the purpose tells them apart.
it("names a backup, and never says that the space is being moved", () => {
  const refused = (purpose: string) => new StructuredApiError(423, { code: "tenant_migration_quiesced", detail: "raw", purpose });
  expect(refused("backup").message).toBe("A backup of this space is being made. You can save changes again in a few minutes.");
  expect(knownReason(refused("backup"))).toBe(refused("backup").message);
  expect(knownReason(refused("migration"))).toMatch(/^This space is being moved/);
});
