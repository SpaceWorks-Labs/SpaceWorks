import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { nowConfigApi, type NowConfig } from "./anthiasApi";
import { PublicPageSettings } from "./PublicPageSettings";

afterEach(() => vi.restoreAllMocks());

it("shows a loader until the public page settings arrive", async () => {
  let finish!: (config: NowConfig) => void;
  const pendingConfig = new Promise<NowConfig>((resolve) => { finish = resolve; });
  vi.spyOn(nowConfigApi, "get").mockReturnValue(pendingConfig);
  render(<QueryClientProvider client={new QueryClient()}><PublicPageSettings makerspaceId={7} /></QueryClientProvider>);

  expect(screen.getByLabelText("Loading page settings…")).toBeVisible();
  finish({ sections: ["here_now"], privacy: "profiles", refresh_seconds: 30 });

  expect(await screen.findByRole("button", { name: "Save page settings" })).toBeVisible();
  expect(screen.queryByLabelText("Loading page settings…")).not.toBeInTheDocument();
});

it("blocks Save while every public page section is unticked", async () => {
  vi.spyOn(nowConfigApi, "get").mockResolvedValue({ sections: ["here_now", "machines", "events"], privacy: "profiles", refresh_seconds: 30 });
  const put = vi.spyOn(nowConfigApi, "put");
  render(<QueryClientProvider client={new QueryClient()}><PublicPageSettings makerspaceId={7} /></QueryClientProvider>);

  const save = await screen.findByRole("button", { name: "Save page settings" });
  expect(save).toBeEnabled();
  expect(save).not.toHaveAttribute("aria-disabled");
  for (const name of ["Here now", "Machines now", "Events calendar"]) {
    fireEvent.click(screen.getByRole("checkbox", { name }));
  }
  expect(save).toBeDisabled();
  expect(screen.getByRole("status")).toHaveTextContent("Choose at least one section, or turn the public page off.");
  fireEvent.click(save);
  expect(put).not.toHaveBeenCalled();

  fireEvent.click(screen.getByRole("checkbox", { name: "Here now" }));
  expect(save).toBeEnabled();
  expect(save).not.toHaveAttribute("aria-disabled");
  expect(screen.queryByRole("status")).not.toBeInTheDocument();
});

it("P4-F12: a cleared refresh box stays empty, shows an error and blocks Save instead of sending 0", async () => {
  vi.spyOn(nowConfigApi, "get").mockResolvedValue({ sections: ["here_now"], privacy: "profiles", refresh_seconds: 30 });
  const put = vi.spyOn(nowConfigApi, "put");
  render(<QueryClientProvider client={new QueryClient()}><PublicPageSettings makerspaceId={7} /></QueryClientProvider>);
  const save = await screen.findByRole("button", { name: "Save page settings" });
  const refresh = screen.getByRole("textbox", { name: "Refresh every (seconds)" });
  fireEvent.change(refresh, { target: { value: "" } });
  expect(refresh).toHaveValue("");
  expect(refresh).toHaveAttribute("aria-invalid", "true");
  expect(screen.getByText("Enter a number.")).toBeInTheDocument();
  fireEvent.click(save);
  expect(put).not.toHaveBeenCalled();
  fireEvent.change(refresh, { target: { value: "5" } });
  expect(screen.getByText("Enter a number from 10 to 600.")).toBeInTheDocument();
  fireEvent.click(save);
  expect(put).not.toHaveBeenCalled();
});

it("keeps a refresh typed as a part number and refuses it rather than cutting it to digits (line-web-04b-r5)", async () => {
  vi.spyOn(nowConfigApi, "get").mockResolvedValue({ sections: ["here_now"], privacy: "profiles", refresh_seconds: 30 });
  const put = vi.spyOn(nowConfigApi, "put").mockResolvedValue({ sections: ["here_now"], privacy: "profiles", refresh_seconds: 45 });
  render(<QueryClientProvider client={new QueryClient()}><PublicPageSettings makerspaceId={7} /></QueryClientProvider>);
  const save = await screen.findByRole("button", { name: "Save page settings" });
  const refresh = screen.getByRole("textbox", { name: "Refresh every (seconds)" });
  fireEvent.change(refresh, { target: { value: "1.5" } });
  expect(refresh).toHaveValue("1.5");
  expect(screen.getByText("Enter a whole number.")).toBeInTheDocument();
  fireEvent.click(save);
  expect(put).not.toHaveBeenCalled();
  fireEvent.change(refresh, { target: { value: "45" } });
  fireEvent.click(save);
  await waitFor(() => expect(put).toHaveBeenCalledWith(7, expect.objectContaining({ refresh_seconds: 45 })));
});
