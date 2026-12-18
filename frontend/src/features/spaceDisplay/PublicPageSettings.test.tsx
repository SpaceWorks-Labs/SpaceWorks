import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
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
  for (const name of ["Here now", "Machines now", "Events calendar"]) {
    fireEvent.click(screen.getByRole("checkbox", { name }));
  }
  expect(save).toBeDisabled();
  expect(screen.getByRole("status")).toHaveTextContent("Choose at least one section, or turn the public page off.");
  fireEvent.click(save);
  expect(put).not.toHaveBeenCalled();

  fireEvent.click(screen.getByRole("checkbox", { name: "Here now" }));
  expect(save).toBeEnabled();
  expect(screen.queryByRole("status")).not.toBeInTheDocument();
});
