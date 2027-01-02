import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ErrorBlock } from "../../components/ui/ErrorBlock";
import { apiError, isSurfaceOff, NOT_FOUND_MESSAGE } from "./errors";

// F-12 (decision 1103): a concealed or canonical 404 never reaches a screen as the bare server word "Not found.".
const PLAIN = "This item doesn't exist or you can't access it.";

describe("concealed and canonical 404s", () => {
  it.each([
    ["the canonical code", { detail: "Not found.", code: "not_found" }],
    ["DRF's bare detail with no code", { detail: "Not found." }],
    ["the code with a localised detail", { detail: "Nicht gefunden.", code: "not_found" }],
  ])("maps %s to one plain sentence", (_label, body) => {
    const error = apiError(404, body);
    expect(error.message).toBe(PLAIN);
    expect(error.message).not.toBe("Not found.");
    expect(error.detail).toBe(PLAIN);
  });

  it("shows it the same way on every screen that renders an error (e.g. the sponsor console's ErrorBlock)", () => {
    render(<ErrorBlock error={apiError(404, { detail: "Not found.", code: "not_found" })} />);
    expect(screen.getByRole("alert")).toHaveTextContent(PLAIN);
    expect(screen.queryByText("Not found.")).toBeNull();
  });

  it("leaves a typed module/feature-off 404 and the Django model 404 to their own copy", () => {
    const off = apiError(404, { detail: "Not found.", code: "module_disabled", module: "events" });
    expect(isSurfaceOff(off)).toBe(true);
    expect(off.message).not.toBe(PLAIN);
    expect(apiError(404, { detail: "No MakerspaceMembership matches the given query." }).message).toBe(NOT_FOUND_MESSAGE);
    expect(apiError(404, { detail: "That booking was cancelled.", code: "booking_gone" }).message).toBe("That booking was cancelled.");
  });
});
