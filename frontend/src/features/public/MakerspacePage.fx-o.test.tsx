import { render, fireEvent, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { MakerspacePage } from "./MakerspacePage";

const boot = vi.hoisted(() => ({ error: null as Error | null, refetch: vi.fn() }));
vi.mock("../hub/useLandingEnabled", () => ({ useLandingEnabled: () => ({ loading: false, enabled: false }) }));
vi.mock("../inventory/usePublicInventory", () => ({ useTenantBootstrap: () => boot }));
vi.mock("../publicPages/pageApi", async original => ({ ...await original<typeof import("../publicPages/pageApi")>(), usePublicPage: () => ({ data: undefined }) }));
vi.mock("../../lib/tenant", async original => ({
  ...await original<typeof import("../../lib/tenant")>(),
  useTenant: () => ({ mode: "central" }), useTenantPath: () => (path = "") => "/m/lab/" + path,
}));

it("shows bootstrap loading followed by a retryable failure on a public handle", () => {
  const view = render(<MemoryRouter><MakerspacePage profileSlug="lab" profileOnly /></MemoryRouter>);
  expect(screen.getByText("Opening Space Works…")).toBeInTheDocument();
  boot.error = new StructuredApiError(503, { code: "unavailable" });
  view.rerender(<MemoryRouter><MakerspacePage profileSlug="lab" profileOnly /></MemoryRouter>);
  expect(screen.getByRole("alert")).toHaveTextContent("Couldn't load this space.");
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(boot.refetch).toHaveBeenCalledTimes(1);
});
