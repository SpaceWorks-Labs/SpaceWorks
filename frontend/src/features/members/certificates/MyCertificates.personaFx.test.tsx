// persona-fx-public r2 F8: a refusal shows translated copy, never the server's own sentence.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

const { memberRequest } = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api"), memberRequest }));

import { StructuredApiError } from "../../../lib/api";
import { MyCertificates } from "./MyCertificates";

it("does not show the raw server detail for a 403", async () => {
  memberRequest.mockRejectedValue(new StructuredApiError(403, { detail: "raw detail" }));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MyCertificates makerspaceId={7} /></QueryClientProvider>);
  expect(await screen.findByRole("alert")).toHaveTextContent("This content is no longer available for your access.");
  expect(screen.queryByText(/raw detail/)).toBeNull();
});
