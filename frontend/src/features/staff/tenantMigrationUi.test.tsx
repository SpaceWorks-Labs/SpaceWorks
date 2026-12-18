import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { activatePseudoLocale, pseudo } from "../../test/pseudoLocale";
import { migrationError, StatusPill } from "./tenantMigrationUi";

it("keeps the refusal code out of copy and translates the migration status", () => {
  const refusal = new StructuredApiError(409, { detail: "The move has advanced.", code: "stage_conflict" });
  expect(refusal).toMatchObject({ status: 409, code: "stage_conflict" });
  expect(migrationError(refusal)).toBe("The move has advanced.");
  const restore = activatePseudoLocale(["Awaiting identity decisions"]);
  try {
    render(<StatusPill>awaiting_identity</StatusPill>);
    expect(screen.getByText(pseudo("Awaiting identity decisions"))).toBeVisible();
  } finally { restore(); }
});
