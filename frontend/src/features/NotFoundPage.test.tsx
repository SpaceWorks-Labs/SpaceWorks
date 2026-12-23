import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it } from "vitest";
import { NotFoundPage } from "./NotFoundPage";

it("names the page in the tab, stays out of search engines and says what happened (screens-06 F17)", async () => {
  document.title = "Earlier page";
  const { unmount } = render(<MemoryRouter initialEntries={["/old/link"]}><NotFoundPage /></MemoryRouter>);
  await waitFor(() => expect(document.title).toBe("Page not found"));
  expect(document.head.querySelector('meta[name="robots"]')).toHaveAttribute("content", "noindex, nofollow");
  expect(screen.getByRole("heading", { name: "We couldn't find that page" })).toBeVisible();
  unmount();
  expect(document.title).toBe("Earlier page");
});
