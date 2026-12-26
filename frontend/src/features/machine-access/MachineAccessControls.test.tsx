import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { accessKeys, listAccess } from "./api";
import { MachineAccessGrantForm } from "./MachineAccessGrantForm";
import { MemberMachineAccessSection } from "./MemberMachineAccessSection";
import { OpenToAllToggle } from "./OpenToAllToggle";
import { RegisterMachineAccessBar } from "./RegisterMachineAccessBar";

const api = vi.hoisted(() => ({ staffRequest: vi.fn(), memberRequest: vi.fn(), getMachines: vi.fn(), getMachineTypes: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest, memberRequest: api.memberRequest }));
vi.mock("../staff/machinesApi", async original => ({ ...(await original<object>()), getMachines: api.getMachines, getMachineTypes: api.getMachineTypes }));

const wrap = (node: ReactNode, client = new QueryClient({ defaultOptions: { queries: { retry: false } } })) =>
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
const targets = { types: [{ id: 2, name: "Laser" }], machines: [{ id: 9, name: "Epilog", machine_type: 2 }] };

beforeEach(() => { Object.values(api).forEach(mock => mock.mockReset()); });

describe("machine access api", () => {
  it("builds the list query from the filters, defaulting to live grants on page one", async () => {
    api.staffRequest.mockResolvedValue({ results: [] });
    await listAccess(4, {});
    await listAccess(4, { machineId: 9, memberId: 3, status: "all", source: "migration", page: 2 });
    expect(api.staffRequest).toHaveBeenNthCalledWith(1, "/admin/makerspaces/4/machine-access?status=live&page=1");
    const second = api.staffRequest.mock.calls[1][0] as string;
    expect(second).toContain("status=all");
    expect(second).toContain("machine_id=9");
    expect(second).toContain("member_id=3");
    expect(second).toContain("source=migration");
    expect(second).toContain("page=2");
    expect(accessKeys.list(4, {})).toEqual(["machine-access", 4, "list", {}]);
  });
});

describe("OpenToAllToggle", () => {
  it("saves the switch and explains the consequence of each state", async () => {
    api.staffRequest.mockResolvedValue({ open_to_all_members: true });
    const client = new QueryClient();
    client.setQueryData(["machine", 9], { open_to_all_members: false });
    wrap(<OpenToAllToggle machineId={9} makerspaceId={4} value={false} canEdit />, client);
    expect(screen.getByText("Members need access from the machine's manager before they can use this machine.")).toBeVisible();
    fireEvent.click(screen.getByRole("checkbox", { name: "Open to all members" }));
    expect(await screen.findByText("Any active member can use this machine without being given access.")).toBeVisible();
    expect(api.staffRequest).toHaveBeenCalledWith("/admin/machines/9/open-access", { method: "PATCH", body: JSON.stringify({ open_to_all_members: true }) });
    expect(client.getQueryState(["machine", 9])?.isInvalidated).toBe(true);
  });

  it("is read-only without permission and shows a failed save", async () => {
    const { unmount } = wrap(<OpenToAllToggle machineId={9} makerspaceId={4} value canEdit={false} />);
    expect(screen.getByRole("checkbox", { name: "Open to all members" })).toBeDisabled();
    unmount();
    api.staffRequest.mockRejectedValue(new Error("Not allowed"));
    wrap(<OpenToAllToggle machineId={9} makerspaceId={4} value={false} canEdit />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Open to all members" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Not allowed");
  });
});

describe("MachineAccessGrantForm", () => {
  it("keeps only the members who failed, so staff can retry them", async () => {
    api.staffRequest.mockImplementation(async (path: string) => {
      if (path.includes("/candidates")) return { results: [{ user_id: 1, name: "Ada" }, { user_id: 2, name: "Bo" }] };
      return { granted: [{ id: 1, member: 1, member_name: "Ada" }], failed: [{ member_id: 2, detail: "Their membership is not active." }] };
    });
    const onDone = vi.fn();
    wrap(<MachineAccessGrantForm makerspaceId={4} targets={targets} fixed="type:2" onDone={onDone} />);
    const give = screen.getByRole("button", { name: "Give access" });
    expect(give).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Find members"), { target: { value: "a" } });
    fireEvent.click(await screen.findByRole("button", { name: "Add Ada" }));
    fireEvent.change(screen.getByLabelText("Find members"), { target: { value: "b" } });
    fireEvent.click(await screen.findByRole("button", { name: "Add Bo" }));
    expect(give).toBeEnabled();
    fireEvent.click(give);
    expect(await screen.findByRole("alert")).toHaveTextContent("1 member could not be given access.Bo · Their membership is not active.");
    expect(screen.getByText("Access given to 1 member.")).toBeVisible();
    const post = api.staffRequest.mock.calls.find(call => call[1]?.method === "POST")!;
    expect(JSON.parse(post[1].body)).toMatchObject({ member_ids: [1, 2], machine_type_id: 2 });
    await waitFor(() => expect(screen.queryByRole("button", { name: "Remove Ada" })).toBeNull());
    expect(screen.getByRole("button", { name: "Remove Bo" })).toBeVisible();
    expect(onDone).not.toHaveBeenCalled();
  });

  it("targets a single machine when one is chosen and calls onDone on full success", async () => {
    api.staffRequest.mockResolvedValue({ granted: [{ id: 1 }], failed: [] });
    const onDone = vi.fn();
    wrap(<MachineAccessGrantForm makerspaceId={4} targets={targets} onDone={onDone}
      preselected={[{ user_id: 5, name: "Cy" }]} />);
    fireEvent.change(screen.getByLabelText("Machine or machine type"), { target: { value: "machine:9" } });
    fireEvent.click(screen.getByRole("button", { name: "Give access" }));
    await waitFor(() => expect(onDone).toHaveBeenCalledTimes(1));
    expect(JSON.parse(api.staffRequest.mock.calls[0][1].body)).toMatchObject({ member_ids: [5], machine_id: 9, expires_at: null });
  });
});

describe("RegisterMachineAccessBar", () => {
  beforeEach(() => {
    api.getMachines.mockResolvedValue({ results: [{ id: 9, name: "Epilog" }] });
    api.getMachineTypes.mockResolvedValue([{ id: 2, name: "Laser" }]);
  });

  it("shows nothing until someone is selected", () => {
    const { container } = wrap(<RegisterMachineAccessBar makerspaceId={4} selected={[]} onDone={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("grants the selected memberships access to a type and finishes", async () => {
    api.staffRequest.mockResolvedValue({ granted: [{ id: 1 }, { id: 2 }], failed: [] });
    const onDone = vi.fn();
    wrap(<RegisterMachineAccessBar makerspaceId={4} selected={[11, 12]} onDone={onDone} />);
    fireEvent.click(screen.getByRole("button", { name: "Give machine access to 2 selected" }));
    const select = await screen.findByLabelText("Machine or machine type");
    await screen.findByRole("option", { name: "Laser" });
    fireEvent.change(select, { target: { value: "type:2" } });
    fireEvent.click(screen.getByRole("button", { name: "Give access" }));
    await waitFor(() => expect(onDone).toHaveBeenCalledTimes(1));
    expect(JSON.parse(api.staffRequest.mock.calls[0][1].body)).toMatchObject({ membership_ids: [11, 12], machine_type_id: 2 });
  });

  it("says how many people got access after the selection is gone (persona-fx-workshop F3)", async () => {
    api.staffRequest.mockResolvedValue({ granted: [{ id: 1 }, { id: 2 }], failed: [] });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const bar = (selected: number[]) => <QueryClientProvider client={client}><RegisterMachineAccessBar makerspaceId={4} selected={selected} onDone={() => view.rerender(bar([]))} /></QueryClientProvider>;
    const view = render(bar([11, 12]));
    fireEvent.click(screen.getByRole("button", { name: "Give machine access to 2 selected" }));
    await screen.findByRole("option", { name: "Laser" });
    fireEvent.change(screen.getByLabelText("Machine or machine type"), { target: { value: "type:2" } });
    fireEvent.click(screen.getByRole("button", { name: "Give access" }));
    expect(await screen.findByText("Access given to 2 members.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Give access" })).toBeNull();
  });

  it("keeps admitted failed memberships selected and retries only failures after a partial save", async () => {
    api.staffRequest.mockResolvedValueOnce({
      granted: [{ member: 1 }, { member: 2 }],
      failed: [{ member_id: 3, membership_id: 13, detail: "Certification expired." },
        { member_id: 4, detail: "An active member of this makerspace is required." }],
    }).mockResolvedValueOnce({ granted: [{ member: 3 }, { member: 4 }], failed: [] });
    const onRemaining = vi.fn();
    const onDone = vi.fn();
    wrap(<RegisterMachineAccessBar makerspaceId={4} selected={[11, 12, 13, 14]} onDone={onDone}
      onRemaining={onRemaining} memberName={id => id === 13 ? "Bo" : undefined} />);
    fireEvent.click(screen.getByRole("button", { name: "Give machine access to 4 selected" }));
    await screen.findByRole("option", { name: "Laser" });
    fireEvent.change(screen.getByLabelText("Machine or machine type"), { target: { value: "type:2" } });
    fireEvent.click(screen.getByRole("button", { name: "Give access" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Bo · Certification expired.");
    expect(onRemaining).toHaveBeenCalledExactlyOnceWith([13]);
    fireEvent.click(screen.getByRole("button", { name: "Give access" }));
    await waitFor(() => expect(onDone).toHaveBeenCalledOnce());
    expect(JSON.parse(api.staffRequest.mock.calls[1][1].body)).toEqual({
      member_ids: [3, 4], machine_type_id: 2, expires_at: null, note: "",
    });
  });

  it("stays open and counts the failures", async () => {
    api.staffRequest.mockResolvedValue({ granted: [], failed: [{ member_id: 1, detail: "no" }] });
    const onDone = vi.fn();
    wrap(<RegisterMachineAccessBar makerspaceId={4} selected={[11]} onDone={onDone} />);
    fireEvent.click(screen.getByRole("button", { name: "Give machine access to 1 selected" }));
    await screen.findByRole("option", { name: "Epilog" });
    fireEvent.change(screen.getByLabelText("Machine or machine type"), { target: { value: "machine:9" } });
    fireEvent.click(screen.getByRole("button", { name: "Give access" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("1 member could not be given access.");
    expect(screen.getByRole("alert")).toHaveTextContent("Member #1 · no");
    expect(onDone).not.toHaveBeenCalled();
  });
});

it("uses the current fixed machine type if the target changes before submission", async () => {
  api.staffRequest.mockResolvedValue({ granted: [{ id: 1 }], failed: [] });
  const client = new QueryClient();
  const form = (fixed: string) => <MachineAccessGrantForm makerspaceId={4} targets={targets} fixed={fixed}
    preselected={[{ user_id: 5, name: "Cy" }]} />;
  const { rerender } = wrap(form("type:2"), client);
  rerender(<QueryClientProvider client={client}>{form("type:3")}</QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Give access" }));
  await waitFor(() => expect(api.staffRequest).toHaveBeenCalledWith("/admin/makerspaces/4/machine-access", {
    method: "POST", body: JSON.stringify({ member_ids: [5], expires_at: null, note: "", machine_type_id: 3 }),
  }));
});

describe("finding members to give access (screens-09 F12)", () => {
  it("does not give access when Enter is pressed in the search, and says when nobody matches", async () => {
    api.staffRequest.mockResolvedValue({ results: [] });
    wrap(<MachineAccessGrantForm makerspaceId={4} targets={targets} fixed="machine:9" preselected={[{ user_id: 3, name: "Asha" } as never]} />);
    const search = screen.getByRole("searchbox", { name: "Find members" });
    fireEvent.change(search, { target: { value: "Zed" } });
    // fireEvent returns false when the key press was cancelled, which is what stops the browser submitting the form.
    expect(fireEvent.keyDown(search, { key: "Enter" })).toBe(false);
    expect(await screen.findByText('No members match "Zed".')).toBeVisible();
  });

  it("shows a failed search instead of an empty list", async () => {
    api.staffRequest.mockRejectedValue(new Error("Search is down"));
    wrap(<MachineAccessGrantForm makerspaceId={4} targets={targets} fixed="machine:9" />);
    fireEvent.change(screen.getByRole("searchbox", { name: "Find members" }), { target: { value: "Ash" } });
    expect(await screen.findByText("Search is down")).toBeVisible();
    expect(screen.queryByText(/No members match/)).toBeNull();
  });
});

it("says that the machines and types to choose from could not be loaded", async () => {
  api.getMachines.mockRejectedValueOnce(new Error("offline")).mockResolvedValue({ results: [{ id: 9, name: "Epilog" }] });
  api.getMachineTypes.mockResolvedValue([]);
  wrap(<RegisterMachineAccessBar makerspaceId={4} selected={[11]} onDone={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: "Give machine access to 1 selected" }));
  expect(await screen.findByText(/Couldn't load all machines and machine types/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByRole("option", { name: "Epilog" })).toBeInTheDocument();
});

it("a person's own page says that their machine access could not be loaded, and hides it only on a refusal", async () => {
  api.staffRequest.mockRejectedValueOnce(new StructuredApiError(503, { detail: "Service unavailable" }));
  const page = wrap(<MemberMachineAccessSection makerspaceId={4} userId={5} name="Cy" />);
  expect(await screen.findByText(/Couldn't load this person's machine access/)).toBeVisible();
  page.unmount();
  api.staffRequest.mockReset().mockRejectedValue(new StructuredApiError(403, { detail: "No." }));
  const refused = wrap(<MemberMachineAccessSection makerspaceId={4} userId={5} name="Cy" />);
  await waitFor(() => expect(api.staffRequest).toHaveBeenCalled());
  expect(refused.container).toBeEmptyDOMElement();
});
