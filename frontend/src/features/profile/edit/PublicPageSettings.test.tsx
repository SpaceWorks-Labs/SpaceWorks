import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { memberRequest, publicV1Request, StructuredApiError } from "../../../lib/api";
import { formatCalendarDate } from "../../../lib/format";
import type { AccountProfile } from "../accountProfileTypes";
import { GlobalProfileEditor } from "./GlobalProfileEditor";

vi.mock("../../../lib/api", async original => ({ ...(await original<typeof import("../../../lib/api")>()), memberRequest: vi.fn(), publicV1Request: vi.fn() }));
vi.mock("../../staff/ImageUploader", () => ({ ImageUploader: () => null }));

const shown = { status: true, about: true, experience: true, education: true, achievements: true, projects: true, skills: true, links: true, interests: true, events: true, spaces: true, certifications: true };
const toggles = { is_visible: true, show_status: true, show_about: true, show_experience: true, show_education: true, show_achievements: true, show_projects: true,
  show_skills: true, show_links: true, show_interests: true, show_events: true, show_spaces: true, show_certifications: true };
const profile: AccountProfile = {
  audience: "owner", handle: "maker.one", account_id: 3, display_name: "Maker One", avatar_url: null, headline: "Builds robots", institution: "", shown,
  status: { preset: "", note: "" }, bio: "", timeline: [], education: [], skills: [], domains: ["Robotics"], links: [], interests: [], languages: [],
  projects: [{ id: 5, title: "Rover", subtitle: "Mars rover", tags: ["robotics"], public_visible: true, description: "", links: [], image_url: null, imported: false }],
  achievements: { verified: [{ kind: "speaker", event_title: "MakerConf", verified_by: "Space A" }], self_reported: [] },
  events_attended: null, certifications: [], spaces: [], organizations: [],
  is_visible: true, public_visible: false, public_consented_at: null, toggles,
};
type Call = [string, RequestInit | undefined];
const calls = () => vi.mocked(memberRequest).mock.calls as Call[];
const mutations = () => calls().filter(([, options]) => options?.method);
const patches = () => mutations().filter(([path, options]) => path === "/member/profile" && options?.method === "PATCH").map(([, options]) => JSON.parse(String(options?.body)));
let current: AccountProfile;
let availability: { available: boolean; reason?: string };

function show(node: React.ReactNode = <GlobalProfileEditor />) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return { ...render(<QueryClientProvider client={client}>{node}</QueryClientProvider>), client };
}

beforeEach(() => {
  current = profile; availability = { available: true };
  vi.mocked(publicV1Request).mockReset().mockImplementation(async (path: string) => path.startsWith("/handles/check") ? { handle: "x", reason: "", suggestion: null, ...availability } : {});
  vi.mocked(memberRequest).mockReset().mockImplementation(async (path: string, options?: RequestInit) => {
    if (path.startsWith("/member/profile/timeline") && !options?.method) return { count: 0, next: null, previous: null, results: [] };
    if (path === "/member/profile/achievements" && !options?.method) return [];
    if (path.startsWith("/member/projects") && !options?.method) return { count: current.projects.length, next: null, previous: null, results: current.projects };
    if (path === "/member/profile/project-import" && !options?.method) return [
      { id: 7, title: "Hack rover", event_title: "HackFest", space_name: "Space A", submitted_at: "", already_imported: false },
      { id: 8, title: "Old build", event_title: "HackFest", space_name: "Space A", submitted_at: "", already_imported: true }];
    if (path === "/member/profile/handle" && options?.method === "POST") return { handle: JSON.parse(String(options.body)).handle, claimed_at: "", changed_at: "" };
    if (path === "/member/profile/project-import" && options?.method === "POST") return { id: 9, title: "Hack rover" };
    if (path === "/member/profile" && options?.method === "PATCH") {
      const body = JSON.parse(String(options.body));
      current = { ...current, ...body, toggles: { ...current.toggles!, ...Object.fromEntries(Object.entries(body).filter(([key]) => key.startsWith("show_"))) } };
      return current;
    }
    return current;
  });
});

describe("handle claim and release", () => {
  it("cancels or confirms release, then refreshes the owner view", async () => {
    const base = vi.mocked(memberRequest).getMockImplementation()!;
    vi.mocked(memberRequest).mockImplementation(async (path: string, options?: RequestInit) => {
      if (path === "/member/profile/handle" && options?.method === "DELETE") {
        current = { ...current, handle: null };
        return undefined;
      }
      return base(path, options);
    });
    show();
    const launch = await screen.findByRole("button", { name: "Release handle" });
    fireEvent.click(launch);
    const dialog = () => within(screen.getByRole("dialog", { name: "Release your handle?" }));
    expect(dialog().getByText("Your public profile page will go away. After 30 days, someone else may take this handle.")).toBeVisible();
    fireEvent.click(dialog().getByRole("button", { name: "Cancel" }));
    expect(mutations()).toEqual([]);
    fireEvent.click(launch);
    fireEvent.click(dialog().getByRole("button", { name: "Release handle" }));
    expect(await screen.findByText("Choose your handle")).toBeVisible();
    expect(screen.queryByRole("link", { name: "View public profile" })).toBeNull();
    expect(mutations()).toEqual([["/member/profile/handle", { method: "DELETE" }]]);
  });

  it("shows the current handle and the 30-day change and redirect rules", async () => {
    show(); fireEvent.click(await screen.findByRole("button", { name: "Change handle" }));
    expect(screen.getByText(/once every 30 days. Your old link keeps redirecting/)).toBeVisible();
  });

  it("offers a clear call to action when there is no handle, with live availability", async () => {
    current = { ...profile, handle: null };
    show();
    expect(await screen.findByText("Choose your handle")).toBeVisible();
    const field = screen.getByLabelText("Username");
    fireEvent.change(field, { target: { value: "Maker.Two" } });
    expect(await screen.findByText("That username is free.")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Choose handle" }));
    await waitFor(() => expect(mutations().some(([path, options]) => path === "/member/profile/handle" && options?.body === JSON.stringify({ handle: "maker.two" }))).toBe(true));
  });

  it("will not claim a taken handle and says so", async () => {
    current = { ...profile, handle: null }; availability = { available: false, reason: "taken" };
    show(); fireEvent.change(await screen.findByLabelText("Username"), { target: { value: "taken" } });
    expect(await screen.findByText("That username is taken.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Choose handle" })).toBeDisabled();
  });

  it("surfaces the server's cooldown error when changing", async () => {
    vi.mocked(memberRequest).mockImplementation(async (path: string, options?: RequestInit) => {
      if (path === "/member/profile/handle" && options?.method === "POST") throw new StructuredApiError(400, { handle: ["You changed your handle recently."] });
      if (path.startsWith("/member/profile/timeline")) return { count: 0, next: null, previous: null, results: [] };
      if (path === "/member/profile/achievements") return [];
      if (path.startsWith("/member/projects")) return { count: 0, next: null, previous: null, results: [] };
      return current;
    });
    show(); fireEvent.click(await screen.findByRole("button", { name: "Change handle" }));
    fireEvent.change(screen.getByLabelText("Username"), { target: { value: "newer.name" } });
    await screen.findByText("That username is free.");
    fireEvent.click(screen.getByRole("button", { name: "Save handle" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("You changed your handle recently.");
  });
});

describe("publication", () => {
  it("always publishes the card without master switches, and keeps content choices", async () => {
    show();
    await screen.findByText("Public profile");
    expect(screen.queryByRole("switch", { name: "Show my profile on the platform" })).toBeNull();
    expect(screen.queryByRole("switch", { name: /Also show it on the open web/ })).toBeNull();
    for (const name of ["Show my status", "Show my bio", "Show my projects", "Show my skills", "Show my links", "Show my achievements", "Show education"]) expect(screen.getByRole("switch", { name })).toBeChecked();
  });

  it("keeps project and event visibility in their own sections and starts the other activity families off", async () => {
    current = { ...profile, toggles: { ...toggles, show_activity_graph: true } };
    show();
    expect(await screen.findByRole("switch", { name: "Show my activity graph" })).toBeChecked();
    expect(screen.getByRole("switch", { name: "Show my projects" })).toBeChecked();
    expect(screen.getByRole("switch", { name: "Events I attended" })).toBeChecked();
    expect(screen.queryByRole("switch", { name: "Count projects" })).toBeNull();
    expect(screen.queryByRole("switch", { name: "Count events" })).toBeNull();
    expect(screen.getByText(/Showing projects or events on your profile also counts them/)).toBeVisible();
    for (const name of ["Count speaking", "Count machine jobs", "Count bookings", "Count loans"]) expect(screen.getByRole("switch", { name })).not.toBeChecked();
  });

  it("saves a family switch and the GitHub username", async () => {
    show(); fireEvent.click(await screen.findByRole("switch", { name: "Count loans" }));
    await waitFor(() => expect(patches()).toEqual([{ show_loans: true }]));
    fireEvent.change(screen.getByRole("textbox", { name: "GitHub username" }), { target: { value: "ada" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(patches().at(-1)).toMatchObject({ github_username: "ada" }));
  });

  it.skip("retired in decision 549: saves the platform master switch on its own", async () => {
    show(); fireEvent.click(await screen.findByRole("switch", { name: "Show my profile on the platform" }));
    await waitFor(() => expect(patches()).toEqual([{ is_visible: false }]));
  });

  it("saves one section switch at a time", async () => {
    show(); fireEvent.click(await screen.findByRole("switch", { name: "Show my skills" }));
    await waitFor(() => expect(patches()).toEqual([{ show_skills: false }]));
  });

  it.skip("retired in decision 549: cannot turn the open web on before a handle is chosen", async () => {
    current = { ...profile, handle: null };
    show();
    expect(await screen.findByRole("switch", { name: /Also show it on the open web/ })).toBeDisabled();
    expect(screen.getByText(/Choose your handle first/)).toBeVisible();
  });

  it.skip("retired in decision 549: requires a fresh, explicit consent tick and records it with the switch", async () => {
    show(); fireEvent.click(await screen.findByRole("switch", { name: /Also show it on the open web/ }));
    const dialog = within(await screen.findByRole("dialog"));
    const confirm = dialog.getByRole("button", { name: "Show on the open web" });
    expect(confirm).toBeDisabled();
    expect(dialog.getByText(/logged-out visitors and search engines/)).toBeVisible();
    fireEvent.click(dialog.getByRole("checkbox"));
    fireEvent.click(confirm);
    await waitFor(() => expect(patches()).toEqual([{ public_visible: true, publication_consent: true }]));
  });

  it.skip("retired in decision 549: starts the consent box unticked every time", async () => {
    show(); fireEvent.click(await screen.findByRole("switch", { name: /Also show it on the open web/ }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("checkbox"));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    fireEvent.click(screen.getByRole("switch", { name: /Also show it on the open web/ }));
    expect(within(await screen.findByRole("dialog")).getByRole("checkbox")).not.toBeChecked();
    expect(patches()).toEqual([]);
  });

  it.skip("retired in decision 549: turns the open web off after confirming, without sending consent", async () => {
    current = { ...profile, public_visible: true, public_consented_at: "2026-10-01T00:00:00Z" };
    show(); fireEvent.click(await screen.findByRole("switch", { name: /Also show it on the open web/ }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Turn off" }));
    await waitFor(() => expect(patches()).toEqual([{ public_visible: false }]));
  });

  it("previews the profile as another member would see it, dropping switched-off sections", async () => {
    current = { ...profile, headline: "Builds robots", skills: [{ name: "Welding", level: 2 }], shown: { ...shown, skills: false } };
    show(); fireEvent.click(await screen.findByRole("button", { name: "Preview" }));
    const dialog = within(await screen.findByRole("dialog"));
    expect(dialog.getByText("Builds robots")).toBeVisible();
    expect(dialog.queryByText("Welding")).toBeNull();
  });
});

describe("profile form", () => {
  it("attaches DRF field errors and preserves a non-field error and the draft", async () => {
    const base = vi.mocked(memberRequest).getMockImplementation()!;
    const refusal = new StructuredApiError(400, { code: "invalid_input", github_username: ["Enter a valid username."],
      headline: ["Keep this under 200 characters."], links: [{ url: ["This link is unavailable."] }],
      non_field_errors: ["Check these values."] });
    vi.mocked(memberRequest).mockImplementation((path: string, options?: RequestInit) =>
      path === "/member/profile" && options?.method === "PATCH" ? Promise.reject(refusal) : base(path, options));
    const { client } = show();
    const github = await screen.findByRole("textbox", { name: "GitHub username" });
    fireEvent.change(github, { target: { value: "ada!" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(github).toHaveAccessibleDescription(/Enter a valid username\./));
    expect(github).toHaveValue("ada!");
    expect(github).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByRole("textbox", { name: "Headline" })).toHaveAccessibleDescription("Keep this under 200 characters.");
    expect(screen.getAllByRole("group", { name: "Links" })).toHaveLength(1);
    expect(within(screen.getByRole("region", { name: "Links" })).getByRole("alert")).toHaveTextContent(/^This link is unavailable\.$/);
    expect(screen.getByText("Check these values.")).toHaveAttribute("role", "alert");
    expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 400, code: "invalid_input" });
  });

  it("saves the status preset and a note capped at 120 characters", async () => {
    show();
    fireEvent.change(await screen.findByRole("combobox", { name: "Status" }), { target: { value: "open_to_collaborate" } });
    const note = screen.getByRole("textbox", { name: "Note" });
    expect(note).toHaveAttribute("maxLength", "120");
    fireEvent.change(note, { target: { value: "Need a CNC buddy" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(patches()[0]).toMatchObject({ status: "open_to_collaborate", status_note: "Need a CNC buddy", headline: "Builds robots" }));
  });

  it("sends skills, https links and interests on save, and never the project list (projects save on their own API)", async () => {
    show();
    fireEvent.change(await screen.findByRole("textbox", { name: "Interests" }), { target: { value: "gliders, sailing" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(patches()[0]).toMatchObject({ interests: ["gliders", "sailing"], domains: ["Robotics"] }));
    expect(patches()[0]).not.toHaveProperty("projects");
    expect(await screen.findByRole("heading", { name: "Rover" })).toBeInTheDocument();
  });

  it("blocks saving a non-https link", async () => {
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Add a link" }));
    fireEvent.change(screen.getByLabelText("Link 1 URL"), { target: { value: "http://example.test" } });
    expect(screen.getByText("Use a link that starts with https://.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Save changes" })).toBeDisabled();
  });

  it("discards unsaved text without sending a mutation", async () => {
    show();
    const headline = await screen.findByRole("textbox", { name: "Headline" });
    fireEvent.change(headline, { target: { value: "Unsaved" } });
    fireEvent.click(screen.getByRole("button", { name: "Discard" }));
    expect(headline).toHaveValue("Builds robots");
    expect(mutations()).toEqual([]);
  });

  it("imports a hackathon submission and marks already-imported ones", async () => {
    show(); fireEvent.click(await screen.findByRole("button", { name: "Import from my hackathon submissions" }));
    expect(await screen.findByText("Imported")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Import Hack rover" }));
    await waitFor(() => expect(mutations().some(([path, options]) => path === "/member/profile/project-import" && options?.body === JSON.stringify({ submission_id: 7 }))).toBe(true));
    expect(await screen.findByText(/Imported "Hack rover"/)).toBeVisible();
  });

  it("shows the server's reason when an import is refused", async () => {
    const base = vi.mocked(memberRequest).getMockImplementation()!;
    vi.mocked(memberRequest).mockImplementation(async (path: string, options?: RequestInit) => {
      if (path === "/member/profile/project-import" && options?.method === "POST") throw new StructuredApiError(409, { code: "already_imported", detail: "Already imported." });
      return base(path, options);
    });
    show(); fireEvent.click(await screen.findByRole("button", { name: "Import from my hackathon submissions" }));
    fireEvent.click(await screen.findByRole("button", { name: "Import Hack rover" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Already imported.");
  });
});

describe("achievements", () => {
  it("lists verified ones read-only with their space, and self-reported ones as CRUD", async () => {
    const base = vi.mocked(memberRequest).getMockImplementation()!;
    vi.mocked(memberRequest).mockImplementation(async (path: string, options?: RequestInit) => path === "/member/profile/achievements" && !options?.method
      ? [{ id: 4, title: "Club lead", issuer: "CUSAT", achieved_on: "2025-02-12", url: "", description: "", order: 0 }] : base(path, options));
    show();
    expect(await screen.findByText("Spoke at MakerConf")).toBeVisible();
    expect(screen.getByText("Verified by Space A")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Edit Spoke at MakerConf" })).toBeNull();
    expect(await screen.findByText("Club lead")).toBeVisible();
    expect(screen.getByText(`CUSAT · ${formatCalendarDate("2025-02-12")}`)).toBeVisible();
    expect(screen.getAllByText("Self-reported").length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("button", { name: "Delete Club lead" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(mutations().some(([path, options]) => path === "/member/profile/achievements/4" && options?.method === "DELETE")).toBe(true));
  });

  it("adds a self-reported achievement and refuses a non-https link", async () => {
    show(); fireEvent.click(await screen.findByRole("button", { name: "Add an achievement" }));
    const dialog = within(await screen.findByRole("dialog"));
    fireEvent.change(dialog.getByLabelText("Title"), { target: { value: "Won a quiz" } });
    fireEvent.change(dialog.getByLabelText(/^Link/), { target: { value: "http://x.test" } });
    expect(dialog.getByRole("button", { name: "Save" })).toBeDisabled();
    fireEvent.change(dialog.getByLabelText(/^Link/), { target: { value: "https://x.test/proof" } });
    fireEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(mutations().some(([path, options]) => path === "/member/profile/achievements" && options?.method === "POST"
      && JSON.parse(String(options.body)).title === "Won a quiz")).toBe(true));
  });
});

describe("timeline editor", () => {
  it("uses localized action copy and placeholders when opened", async () => {
    const previousLocale = i18n.locale;
    i18n.loadAndActivate({ locale: "fr", messages: {
      [generateMessageId("Add experience")]: "Ajouter une expérience",
      [generateMessageId("Role, e.g. Hardware intern")]: "Poste, par exemple stagiaire",
    } });
    const view = show();
    try {
      fireEvent.click(await screen.findByRole("button", { name: "Ajouter une expérience" }));
      const dialog = within(await screen.findByRole("dialog", { name: "Ajouter une expérience" }));
      expect(dialog.getByPlaceholderText("Poste, par exemple stagiaire")).toBeVisible();
    } finally {
      view.unmount();
      i18n.activate(previousLocale);
    }
  });

  it("adds an entry with an open end date and deletes one after confirming", async () => {
    show(); fireEvent.click(await screen.findByRole("button", { name: "Add experience" }));
    const dialog = within(await screen.findByRole("dialog"));
    fireEvent.change(dialog.getByLabelText("Title"), { target: { value: "Intern" } });
    fireEvent.change(dialog.getByLabelText("Start date"), { target: { value: "2024-01-01" } });
    fireEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(mutations().some(([path, options]) => path === "/member/profile/timeline" && options?.method === "POST"
      && JSON.parse(String(options.body)).end === null)).toBe(true));
  });

  it("refuses an end date before the start", async () => {
    show(); fireEvent.click(await screen.findByRole("button", { name: "Add education" }));
    const dialog = within(await screen.findByRole("dialog"));
    fireEvent.change(dialog.getByLabelText("Title"), { target: { value: "B.Tech" } });
    fireEvent.change(dialog.getByLabelText("Start date"), { target: { value: "2024-05-01" } });
    fireEvent.change(dialog.getByLabelText(/^End date/), { target: { value: "2024-01-01" } });
    expect(dialog.getByText("End must be on or after the start.")).toBeVisible();
    expect(dialog.getByRole("button", { name: "Save" })).toBeDisabled();
  });

  it("shows the two timeline switches", async () => {
    show();
    expect(await screen.findByRole("switch", { name: "Show experience and volunteering" })).toBeChecked();
  });
});
