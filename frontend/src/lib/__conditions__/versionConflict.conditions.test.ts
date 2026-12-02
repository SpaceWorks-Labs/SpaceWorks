import { describe, expect, it, vi } from "vitest";
import { apiError, isVersionConflict } from "../api/errors";
import { createQueryClient } from "../queryClient";

// UI-EDIT-B (decision 1121): a write refused because someone else saved first reloads the screen's data (the form's
// draft stays in component state) and reads as one plain sentence, whatever the module's own code.
describe("version conflicts", () => {
  it.each(["stale_version", "stale_payee_version", "stale_pool_version", "stale_claim_revision", "stale_due_revision", "revision_changed"])(
    "%s on a 409 is a version conflict with plain copy", code => {
      const error = apiError(409, { code, detail: "This item changed." });
      expect(isVersionConflict(error)).toBe(true);
      expect(error.message).toBe("Someone changed this while you were editing, so it was not saved. The latest version is loaded now: check it, then save again.");
      expect(error.detail).toBe(error.message);
    });

  it("is not a version conflict for other 409s or other statuses", () => {
    expect(isVersionConflict(apiError(409, { code: "last_manager", detail: "x" }))).toBe(false);
    expect(isVersionConflict(apiError(409, { code: "stale_timestamp", detail: "x" }))).toBe(false);
    expect(isVersionConflict(apiError(400, { code: "stale_version", detail: "x" }))).toBe(false);
    expect(isVersionConflict(new Error("stale_version"))).toBe(false);
  });

  it("reloads every query after a conflict, and only after a conflict", async () => {
    const client = createQueryClient();
    const fetchItem = vi.fn(async () => ({ version: 2 }));
    await client.fetchQuery({ queryKey: ["item"], queryFn: fetchItem });
    const invalidate = vi.spyOn(client, "invalidateQueries");
    const run = (error: Error) => client.getMutationCache().build(client, { mutationFn: async () => { throw error; }, retry: false }).execute(undefined).catch(() => undefined);
    await run(apiError(409, { code: "last_manager", detail: "x" }));
    expect(invalidate).not.toHaveBeenCalled();
    await run(apiError(409, { code: "stale_version", detail: "This item changed." }));
    expect(invalidate).toHaveBeenCalledTimes(1);
    client.clear();
  });

  it("reads a DRF list-wrapped refusal without leaking its code into the sentence", () => {
    const error = apiError(400, { detail: ["This restore is not waiting for confirmation."], code: ["stage_conflict"] });
    expect(error.message).toBe("This restore is not waiting for confirmation.");
    expect(error.code).toBe("stage_conflict");
    expect(apiError(400, { reason: ["Too long."], code: ["bad_reason"] }).message).toBe("Too long.");
  });
});
