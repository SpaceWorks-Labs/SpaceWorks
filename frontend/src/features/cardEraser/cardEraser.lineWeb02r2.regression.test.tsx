import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { SettingsLayout } from "../../components/layouts";
import { staffRequest } from "../../lib/api";
import { EraserProviderCard } from "./EraserProviderCard";
import { eraserSettingsSections } from "./eraserSettingsSection";

vi.mock("../../lib/api", async (original) => ({ ...(await original<typeof import("../../lib/api")>()), staffRequest: vi.fn() }));

const status = { configured: true, provider_url: "https://eraser.example.org", fingerprint: "abc123def456", last_test_at: null,
  last_test_ok: null, last_test_error: "", use_platform_provider: true, platform_available: true, effective: "space" as const };
const wrap = (ui: React.ReactNode) => <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>;

beforeEach(() => { vi.mocked(staffRequest).mockReset().mockResolvedValue(status); });

it("P1-F9 renders the Background eraser heading once inside the settings layout", async () => {
  const sections = eraserSettingsSections({ id: 3, enabled_features: ["cards.photo_cutout"], enabled_modules: ["membership"] }, true);
  render(wrap(<SettingsLayout standalone state={{ status: "ready" }} header={{ title: "Settings", subtitle: "s" }} sections={sections} />));
  await screen.findByText("Eraser service");
  expect(screen.getAllByRole("heading", { name: "Background eraser" })).toHaveLength(1);
  expect(screen.getAllByText(/Connect your own background-removal service/)).toHaveLength(1);
});

it("P1-F15 keeps the platform checkbox disabled while the service form is open so a draft is never wiped", async () => {
  render(wrap(<EraserProviderCard embedded scope={{ kind: "space", makerspaceId: 3 }} />));
  fireEvent.click(await screen.findByRole("button", { name: "Replace service" }));
  fireEvent.change(screen.getByLabelText("Service address"), { target: { value: "https://new.example.org" } });
  fireEvent.change(screen.getByLabelText("Shared secret"), { target: { value: "a-long-enough-secret-1" } });
  const box = screen.getByRole("checkbox", { name: /Use the platform's service/ });
  expect(box).toBeDisabled();
  fireEvent.click(box);
  expect(screen.getByLabelText("Service address")).toHaveValue("https://new.example.org");
  expect(screen.getByLabelText("Shared secret")).toHaveValue("a-long-enough-secret-1");
  expect(vi.mocked(staffRequest)).toHaveBeenCalledTimes(1);
});

it("P1-F15 a fallback-only save does not close the open service form or clear its fields", async () => {
  let release: (value: unknown) => void = () => undefined;
  vi.mocked(staffRequest).mockImplementation((_path: string, options?: RequestInit) =>
    options?.method === "PATCH" ? new Promise((resolve) => { release = resolve; }) : Promise.resolve(status));
  render(wrap(<EraserProviderCard embedded scope={{ kind: "space", makerspaceId: 3 }} />));
  fireEvent.click(await screen.findByRole("checkbox", { name: /Use the platform's service/ }));
  await waitFor(() => expect(vi.mocked(staffRequest)).toHaveBeenCalledWith("/admin/makerspaces/3/image-adapter", expect.objectContaining({ method: "PATCH" })));
  release({ ...status, use_platform_provider: false });
  await waitFor(() => expect(screen.getByRole("checkbox", { name: /Use the platform's service/ })).not.toBeChecked());
  expect(screen.queryByLabelText("Service address")).toBeNull();
});
