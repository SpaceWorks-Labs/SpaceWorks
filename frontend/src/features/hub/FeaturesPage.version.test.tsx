import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { FeaturesPage } from "./FeaturesPage";
import { NEW_IN_RELEASE } from "./featuresPage/catalogue";

vi.mock("./hubLinks", async original => ({ ...await original<typeof import("./hubLinks")>(), HUB_VERSION: "9.8.7" }));
vi.mock("../hosting/hostingApi", () => ({ useHostingConfig: () => ({ data: false, isPending: false }) }));
vi.mock("../organizations/publicDirectoryApi", () => ({ useOrganizationDirectoryEnabled: () => false,
  usePublicOrganizationDirectory: () => ({ isSuccess: false, error: null }) }));
vi.mock("./useLandingEnabled", () => ({ useLandingEnabled: () => ({ loading: false, enabled: true }) }));
vi.mock("./HubAccount", () => ({ HubAccount: () => <a href="/member">Sign in</a> }));

// line-web-03-r3 F9 (replaces line-web-03-r2 F7): the heading names the release its items describe
// (NEW_IN_RELEASE), so a build at another version never retitles an old list.
it("titles the release strip with the release the list describes, not the build version", () => {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } })}><MemoryRouter initialEntries={["/features"]}><FeaturesPage /></MemoryRouter></QueryClientProvider>);
  expect(screen.getByRole("heading", { level: 2, name: `New in ${NEW_IN_RELEASE}` })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "New in 9.8.7" })).toBeNull();
});
