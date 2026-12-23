import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { StaffAuthUser } from "../../lib/api";
import { i18n } from "../../lib/i18n";
import { expectNoA11yViolations } from "../../test/axe";
import { HelpPage } from "./HelpPage";

const state = vi.hoisted(() => ({
  user: null as StaffAuthUser | null,
  tenant: { mode: "central" } as Record<string, unknown>,
  bootstrap: undefined as Record<string, unknown> | undefined,
}));

vi.mock("../../lib/api", async () => ({
  ...await vi.importActual("../../lib/api"),
  refreshAccessToken: async () => Boolean(state.user),
  fetchMe: async () => state.user,
}));
vi.mock("../../lib/tenant", () => ({ useTenant: () => state.tenant }));
vi.mock("../inventory/usePublicInventory", () => ({
  useTenantBootstrap: () => ({ data: state.bootstrap, isLoading: false, isError: false }),
}));
vi.mock("../NotFoundPage", () => ({ NotFoundPage: () => <p>Page not found</p> }));

function bootstrap(features: string[], modules: string[] = ["request_workflow"]) {
  return { makerspace: { id: 1, slug: "tinkerspace", name: "Tinkerspace" }, branding: { display_name: "Tinkerspace" }, modules, features };
}

function technician(): StaffAuthUser {
  return { username: "tech", email_verified: true, role: "staff", is_superuser: false, must_change_password: false, kind: "person",
    makerspaces: [{ id: 1, slug: "tinkerspace", role: null, role_id: null, role_ids: [], role_slugs: ["technician"], role_names: ["Technician"],
      role_name: "Technician", role_slug: "technician", source: "membership", actions: ["work_repairs", "run_maintenance", "set_service_state"],
      can_configure_machine_types: false, is_machine_only: false, can_refer: false, can_verify: false, verified_at: null, referrals_enabled: false }] };
}

function open(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[path]}><Routes>
    <Route path="/help" element={<HelpPage />} />
    <Route path="/help/:sectionId" element={<HelpPage />} />
    <Route path="/help/:sectionId/:articleSlug" element={<HelpPage />} />
    <Route path="/m/:slug/help" element={<HelpPage />} />
    <Route path="/m/:slug/help/:sectionId/:articleSlug" element={<HelpPage />} />
  </Routes></MemoryRouter></QueryClientProvider>);
}

beforeEach(() => {
  state.user = null; state.tenant = { mode: "central" }; state.bootstrap = undefined;
});

describe("/help", () => {
  it("shows a visitor the member guides only, with search over them", async () => {
    const { container } = open("/help");
    expect(await screen.findByRole("heading", { level: 1, name: "How can we help?" })).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("heading", { name: "Members and visitors" })).toBeInTheDocument());
    expect(screen.queryByRole("heading", { name: "Technician" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Space Manager" })).toBeNull();
    fireEvent.change(screen.getByLabelText("Search the guide"), { target: { value: "stocktake" } });
    expect(screen.getByText("0 articles match")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Search the guide"), { target: { value: "borrow" } });
    expect(screen.getByRole("list", { name: "Search results" })).toHaveTextContent("Borrow tools from Inventory");
    await expectNoA11yViolations(container);
  });

  it("shows a Technician their section", async () => {
    state.user = technician();
    open("/help");
    expect(await screen.findByRole("heading", { name: "Technician" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Finance" })).toBeNull();
  });

  it("resolves a deep link to an article, with steps and no uncaptured screenshot placeholder", async () => {
    state.user = technician();
    const { container } = open("/help/technician/your-jobs");
    expect(await screen.findByRole("heading", { level: 1, name: "Your repair jobs" })).toBeInTheDocument();
    await waitFor(() => expect(container.querySelector("ol li")).not.toBeNull());
    expect(container.querySelector("[data-screenshot='tech-repair-job']")).toBeNull();
    expect(screen.getAllByRole("link", { name: "Help" })[0]).toHaveAttribute("href", "/help");
    await expectNoA11yViolations(container);
  });

  it("explains a staff article to a member instead of showing it", async () => {
    open("/help/finance/refunds");
    expect(await screen.findByText(/This article is written for/)).toBeInTheDocument();
    expect(screen.queryByText(/Decide a case/)).toBeNull();
  });

  it("answers page not found for a space that switched the help centre off", async () => {
    state.tenant = { mode: "single", loading: false, bootstrap: bootstrap(["ui.delight"]) };
    open("/help");
    expect(await screen.findByText("Page not found")).toBeInTheDocument();
  });

  it("serves a space's guide when its switch is on, hiding what it doesn't run", async () => {
    state.bootstrap = bootstrap(["platform.help_centre"]);
    open("/m/tinkerspace/help/member/book-a-room");
    expect(await screen.findByText(/feature this space has not switched on/)).toBeInTheDocument();
  });

  it("says so for an article that doesn't exist", async () => {
    open("/help/member/no-such-article");
    expect(await screen.findByRole("heading", { name: "We couldn't find that article" })).toBeInTheDocument();
  });
});

it("translates help metadata and lets the sign-in link move within the sentence", async () => {
  state.bootstrap = bootstrap(["platform.help_centre"], []);
  const previousLocale = i18n.locale;
  i18n.loadAndActivate({ locale: "fr", messages: {
    [generateMessageId("{spaceName} help")]: "Aide de {spaceName}",
    [generateMessageId("Space Works help centre")]: "Centre d’aide Space Works",
    [generateMessageId("Guides for staff roles appear here once you <0>sign in</0> with an account that holds one.")]:
      "<0>Connectez-vous</0> pour voir les guides de votre rôle.",
  } });
  const view = open("/m/tinkerspace/help");
  try {
    expect(document.title).toBe("Aide de Tinkerspace");
    expect(screen.getByText("Centre d’aide Space Works")).toBeVisible();
    const link = await screen.findByRole("link", { name: "Connectez-vous" });
    expect(link).toHaveAttribute("href", "/m/tinkerspace/member");
    expect(link.closest("p")).toHaveTextContent("Connectez-vous pour voir les guides de votre rôle.");
  } finally {
    view.unmount();
    i18n.activate(previousLocale);
  }
});

it("links to the full article list with its count", async () => {
  open("/help");
  const more = await screen.findByRole("link", { name: /^All \d+ Members and visitors articles →$/ });
  expect(more).toHaveAttribute("href", "/help/member");
});

it("keeps the guide link in the missing-article sentence", async () => {
  open("/help/member/missing");
  const browse = await screen.findByRole("link", { name: "Browse the guide" });
  expect(browse).toHaveAttribute("href", "/help");
  expect(browse.closest("p")).toHaveTextContent("The link may be old, or the article moved. Browse the guide or search it.");
});

it("keeps the role name and sign-in link with the restricted-article explanation", async () => {
  open("/help/finance/refunds");
  const note = await screen.findByText(/If you hold that role/);
  expect(within(note).getByRole("link", { name: "sign in" })).toHaveAttribute("href", "/member");
  expect(note).toHaveTextContent("If you hold that role, sign in and open this link again.");
  expect(screen.getByText(/This article is written for/)).toHaveTextContent("This article is written for Finance, or for a feature this space has not switched on.");
});

it("says a section does not exist instead of asking the reader to sign in (screens-07 F23)", async () => {
  open("/help/no-such-section");
  expect(await screen.findByRole("heading", { name: "We couldn't find that section" })).toBeInTheDocument();
  expect(await screen.findByRole("link", { name: "Browse the guide" })).toHaveAttribute("href", "/help");
  expect(screen.queryByText(/Sign in with the right account/)).toBeNull();
});

it("offers a way back when a search finds nothing (screens-07 F23)", async () => {
  open("/help");
  const box = await screen.findByRole("searchbox", { name: "Search the guide" });
  fireEvent.change(box, { target: { value: "zzqqxx" } });
  fireEvent.click(screen.getByRole("button", { name: "Show all sections" }));
  expect(box).toHaveValue("");
});
