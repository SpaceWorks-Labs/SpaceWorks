import { expect, test } from "@playwright/test";

import { everyLook } from "./looks";
import { blockThirdParty, staffConsole } from "./r2";
import { manage } from "./journeys/superadmin";
import { ownSpace } from "./journeys/support-b";

// Decision 2445: a space move does not carry the names of the people who acted. The entries it brought say so,
// not "the system". A real move needs a second server, so the entry is written here the way the import marks it.

const WORDS = {
  en: { lost: "Name not carried over by the move" },
  de: { lost: "Name beim Umzug nicht übernommen" },
};

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

test("the activity feed and the audit log say that the name was not carried over", async ({ page, request }) => {
  test.setTimeout(600_000);
  const own = await ownSpace(request, "Since moved");
  await own.api.setFeatures(["membership.groupings"]);
  manage(["shell", "-c", `
import os
from apps.audit import services as audit
from apps.makerspaces.models import Makerspace
space = Makerspace.objects.get(pk=int(os.environ["E2E_SPACE"]))
audit.record(None, "inventory.created", makerspace=space, meta={"actor_not_carried": True})
`], { E2E_SPACE: String(own.api.makerspaceId) });

  await staffConsole(page, "members?section=activity", own.manager.account, own.slug);
  await test.step("activity feed", () => everyLook(page, async ({ locale }) => {
    await expect(page.getByText(WORDS[locale].lost, { exact: true })).toBeVisible({ timeout: 20_000 });
  }));

  await page.goto(`/m/${own.slug}/admin/audit`);
  await test.step("audit log", () => everyLook(page, async ({ locale }) => {
    await expect(page.getByText(WORDS[locale].lost, { exact: true }).filter({ visible: true }).first()).toBeVisible({ timeout: 20_000 });
  }));
});
