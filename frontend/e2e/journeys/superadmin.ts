import { spawnSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { expect, type Page } from "@playwright/test";

import { API_URL } from "../helpers";
import { unique } from "../r2";
import { BACKEND_CONTAINER, requireLocalStack } from "./support-b";

// A platform superadmin of this run's own, with two-step sign-in already set up, for journeys that change or remove
// its sign-in. The seeded superadmins are shared by other specs and must stay as they are.

export type OwnSuperadmin = { username: string; password: string; codes: string[] };

/** Runs one command in the running local backend and returns what it printed. */
export function manage(args: string[], env: Record<string, string> = {}): string {
  requireLocalStack();
  const variables = Object.entries(env).flatMap(([name, value]) => ["-e", `${name}=${value}`]);
  const run = spawnSync("docker", ["exec", ...variables, BACKEND_CONTAINER, "python", "manage.py", ...args], { encoding: "utf8" });
  expect(run.status, `manage.py ${args[0]}: ${run.stderr}`).toBe(0);
  return run.stdout;
}

export function newSuperadmin(): OwnSuperadmin {
  const username = `e2e_own_${randomBytes(6).toString("hex")}`;
  const password = `${unique("Pw")}-${randomBytes(12).toString("hex")}`;
  const out = manage(["shell", "-c", `
import json, os
from django.utils import timezone
from apps.accounts.mfa_crypto import new_secret, recovery_codes
from apps.accounts.models import User
from apps.accounts.models_mfa import UserMFA
from apps.makerspaces.secrets import encrypt_value
name = os.environ["E2E_NAME"]
user = User.objects.create_superuser(name, name + "@e2e.local", os.environ["E2E_PASSWORD"],
                                     role=User.Role.SUPERADMIN, access_status=User.AccessStatus.ACTIVE)
codes, digests = recovery_codes()
UserMFA.objects.create(user=user, secret=encrypt_value(new_secret()), enabled_at=timezone.now(), recovery_digests=digests)
print("E2E-CODES=" + json.dumps(codes))
`], { E2E_NAME: username, E2E_PASSWORD: password });
  const codes = JSON.parse(out.match(/E2E-CODES=(.*)/)?.[1] ?? "[]") as string[];
  expect(codes.length, "recovery codes of the new superadmin").toBeGreaterThan(1);
  return { username, password, codes };
}

/** A person with no space, so their details are masked for every superadmin until a window is opened. */
export function newMaskedPerson(): { id: number; username: string; email: string } {
  const username = `e2e_masked_${randomBytes(6).toString("hex")}`;
  const email = `private-${randomBytes(6).toString("hex")}@e2e.local`;
  const out = manage(["shell", "-c", `
import os
from apps.accounts.models import User
user = User.objects.create_user(username=os.environ["E2E_NAME"], email=os.environ["E2E_EMAIL"], password=None,
                                access_status=User.AccessStatus.ACTIVE)
print("E2E-ID=" + str(user.pk))
`], { E2E_NAME: username, E2E_EMAIL: email });
  const id = Number(out.match(/E2E-ID=(\d+)/)?.[1]);
  expect(id, "id of the masked person").toBeGreaterThan(0);
  return { id, username, email };
}

/** Accounts are never deleted (the audit log names them); this one stops being usable. */
export function disableAccounts(...usernames: string[]) {
  manage(["shell", "-c",
    `import os; from apps.accounts.models import User; User.objects.filter(username__in=os.environ["E2E_NAMES"].split(",")).update(is_active=False)`],
  { E2E_NAMES: usernames.join(",") });
}

/** Both steps of the /control/ sign-in, spending one recovery code. */
export async function controlSignIn(page: Page, account: OwnSuperadmin, code: string) {
  const origin = new URL(API_URL).origin;
  await page.goto(`${origin}/control/`);
  await expect(page).toHaveURL(/\/control\/login\//);
  await page.locator('input[name="username"]').fill(account.username);
  await page.locator('input[name="password"]').fill(account.password);
  await page.locator('form button[type="submit"], form input[type="submit"]').first().click();
  await expect(page).toHaveURL(/\/mfa\/control\//);
  await page.getByLabel("Authenticator or recovery code").fill(code);
  await page.getByRole("button", { name: "Verify", exact: true }).click();
  await expect(page).toHaveURL(`${origin}/control/`);
  await expect(page.getByTestId("control-home")).toBeVisible();
}
