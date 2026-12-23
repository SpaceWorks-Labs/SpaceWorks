import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

const { staffRequest, send } = vi.hoisted(() => ({ staffRequest: vi.fn(), send: vi.fn() }));
vi.mock("../../../lib/api", async (original) => ({ ...(await original<object>()), staffRequest }));
vi.mock("../../events/hackathonAdmission/transport", () => ({ CommandSession: class { send = send; } }));

import { SeedPicker } from "./SeedPicker";
import { renderStaffPanel } from "../staffPanelTestkit";

beforeEach(() => {
  staffRequest.mockReset(); send.mockReset();
  staffRequest.mockResolvedValue({ results: [{ seed_id: "classic", seed_version: 1, document: {} }] });
  send.mockResolvedValue({ id: 1 });
});

it("screens-01a F18: installing a design over unsaved edits asks first", async () => {
  const onInstall = vi.fn();
  renderStaffPanel(<SeedPicker eventId={2} version={1} kind="certificate" unsaved onInstall={onInstall} />);
  fireEvent.click(await screen.findByRole("button", { name: "Install design" }));
  const dialog = screen.getByRole("dialog", { name: "Discard unsaved changes to this design?" });
  expect(send).not.toHaveBeenCalled();
  fireEvent.click(within(dialog).getByRole("button", { name: "Discard and install" }));
  await waitFor(() => expect(onInstall).toHaveBeenCalled());
});

it("installs at once when nothing is unsaved", async () => {
  renderStaffPanel(<SeedPicker eventId={2} version={1} kind="certificate" onInstall={vi.fn()} />);
  fireEvent.click(await screen.findByRole("button", { name: "Install design" }));
  await waitFor(() => expect(send).toHaveBeenCalledTimes(1));
});
