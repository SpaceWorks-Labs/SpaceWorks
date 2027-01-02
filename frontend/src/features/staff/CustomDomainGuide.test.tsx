import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it } from "vitest";
import { CustomDomainGuide, domainStatusLabel } from "./CustomDomainGuide";

it("P5-F2: console links stay in the manager's space on a multi-space deployment", () => {
  render(<MemoryRouter initialEntries={["/m/acme/admin/settings/domain"]}>
    <CustomDomainGuide domain="lab.example" record={null} status="pending" /></MemoryRouter>);
  expect(screen.getByRole("link", { name: "API access" }).getAttribute("href")).toMatch(/^\/m\/acme\/admin\//);
  expect(screen.getByRole("link", { name: /Settings › Integrations/ }).getAttribute("href")).toBe("/m/acme/admin/settings/integrations");
  expect(screen.getByRole("link", { name: "event and booking embeds" }).getAttribute("href")).toBe("/m/acme/admin/settings/features");
});

it("P5-F3: the domain status badge text is translated", () => {
  const locale = i18n.locale;
  i18n.loadAndActivate({ locale: "fr", messages: { [generateMessageId("Waiting for DNS proof")]: "En attente de la preuve DNS" } });
  try { expect(domainStatusLabel("pending")).toBe("En attente de la preuve DNS"); } finally { i18n.activate(locale); }
});
