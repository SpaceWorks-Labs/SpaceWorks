import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { FeaturesPage } from "./FeaturesPage";

vi.mock("../hosting/hostingApi", () => ({ useHostingConfig: () => ({ data: false, isPending: false }) }));
vi.mock("../organizations/publicDirectoryApi", () => ({ useOrganizationDirectoryEnabled: () => false,
  usePublicOrganizationDirectory: () => ({ isSuccess: false, error: null }) }));

it("P8-F5 draws one magnifier in the features search", () => {
  const { container } = render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={["/features"]}><FeaturesPage /></MemoryRouter></QueryClientProvider>);
  const box = container.querySelector(".sw-features-search")!;
  expect(box.querySelector("input")).toBeTruthy();
  expect(box.querySelectorAll("svg")).toHaveLength(1);
});
